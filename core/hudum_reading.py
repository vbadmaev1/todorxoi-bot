"""Латиница худума и чтение в современной кириллице."""

import gzip
import json
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .hudum import get_converter
from .to_cyrillic import to_cyrillic
from .translit_todo import todo_to_translit

_ROOT = Path(__file__).resolve().parents[1]
_KHALKHA_WORDS = _ROOT / "model" / "hudum_khalkha.tsv.gz"
_KHALKHA_ENCODER = _ROOT / "tools" / "khalkha" / "convert.mjs"

_HUDUM_LETTER = re.compile(r"[\u1820-\u1842]")
_TODO_LETTER = re.compile(r"[\u1843-\u185c\u1898\u1899]")
_CYRILLIC_LETTER = re.compile(r"[А-Яа-яЁёӨөҮү]")
_WORD = re.compile(r"[\u1820-\u1842][\u1820-\u1842\u180b-\u180f\u200c\u200d]*")
_IGNORABLE = str.maketrans("", "", "\u180b\u180c\u180d\u180f\u200c\u200d")
_LOOKUP_IGNORABLE = {**_IGNORABLE, ord("\u180e"): None}
_BACK_VOWELS = frozenset("ᠠᠣᠤ")
_FRONT_VOWELS = frozenset("ᠡᠥᠦ")
_ALPHABET = "ᠠᠡᠢᠣᠤᠥᠦᠧᠨᠩᠪᠫᠬᠭᠮᠯᠰᠱᠲᠳᠴᠵᠶᠷᠸᠹᠺᠻᠼᠽᠾᠿᡀᡁᡂ"
_ROMAN = dict(zip(_ALPHABET, (
    "a", "e", "i", "o", "u", "ö", "ü", "ê", "n", "ng", "b", "p",
    "k", "g", "m", "l", "s", "š", "t", "d", "č", "ǰ", "y", "r",
    "w", "f", "k", "kh", "c", "z", "h", "ž", "lh", "zh", "ch",
), strict=True))
_PUNCTUATION = str.maketrans({"᠂": ",", "᠃": ".", "᠄": ":", "᠅": ".", "᠆": "-",
                             **{chr(0x1810 + digit): str(digit) for digit in range(10)}})


@dataclass
class Reading:
    text: str
    unresolved: int = 0
    ambiguous: int = 0


def require_hudum(text: str) -> None:
    if not _HUDUM_LETTER.search(text) or _TODO_LETTER.search(text):
        raise ValueError("Ожидается текст на худум бичик.")


def hudum_to_latin(text: str) -> str:
    """Читаем классическое написание, сохраняя различия гласных из Unicode."""
    def romanize(match):
        word = match[0].translate(_IGNORABLE)
        first_harmonic = next(
            (ch for ch in word if ch in _BACK_VOWELS or ch in _FRONT_VOWELS), ""
        )
        alphabet = _ROMAN
        if first_harmonic in _BACK_VOWELS:
            alphabet = {**_ROMAN, "ᠬ": "q", "ᠭ": "γ"}
        return "".join(alphabet.get(ch, "-" if ch == "\u180e" else ch) for ch in word)

    text = unicodedata.normalize("NFC", text)
    # Узкий пробел между основой и суффиксом показываем как дефис.
    text = re.sub(r"(?<=[\u1820-\u1842\u180b-\u180f])\u202f(?=[\u1820-\u1842])", "-", text)
    return _WORD.sub(romanize, text).translate(_PUNCTUATION)


def _lookup_key(word: str) -> str:
    word = unicodedata.normalize("NFC", word).translate(_LOOKUP_IGNORABLE)
    return " ".join(word.split())


@lru_cache(maxsize=1)
def _khalkha_words() -> dict:
    entries = {}
    with gzip.open(_KHALKHA_WORDS, "rt", encoding="utf-8") as handle:
        for line in handle:
            key, *forms = line.rstrip("\n").split("\t")
            entries[key] = forms
    return entries


def hudum_to_khalkha(text: str) -> Reading:
    """Словарное чтение. Неизвестные формы остаются видимыми в худуме."""
    require_hudum(text)
    entries = _khalkha_words()
    result = Reading("")
    words = list(_WORD.finditer(text))
    parts = []
    end = 0
    index = 0
    while index < len(words):
        word = words[index]
        parts.append(text[end:word.start()])
        stop = index + 1
        forms = entries.get(_lookup_key(word[0]))
        # В словарях есть многословные формы. Обычный и узкий пробел
        # допускают поиск фразы, перевод строки и пунктуация сохраняются.
        for following in range(index + 1, min(index + 4, len(words))):
            gap = text[words[following - 1].end():words[following].start()]
            if not gap or gap.strip(" \u202f\u00a0"):
                break
            known = entries.get(_lookup_key(text[word.start():words[following].end()]))
            if known:
                forms = known
                stop = following + 1
        end = words[stop - 1].end()
        if forms:
            parts.append(forms[0])
            result.ambiguous += len(forms) > 1
        else:
            parts.append(word[0])
            result.unresolved += 1
        index = stop
    parts.append(text[end:])
    result.text = "".join(parts).translate(_PUNCTUATION)
    return result


_MONGOLIAN_RUN = re.compile(r"[\u1800-\u1819\u1820-\u185c\u200c\u200d\u202f]+"
                           r"(?:[ \t]+[\u1800-\u1819\u1820-\u185c\u200c\u200d\u202f]+)*")
_MONGOLIAN_WORD = re.compile(r"[\u1820-\u185c\u180b-\u180f\u200c\u200d]+")
# Общий набор включает буквы, которыми пользуется конвертер тодо.
_HUDUM_ONLY = re.compile(r"(?![ᠠᠨᠯᠰᠱᠴᠷᠸᠼᡀ])[\u1820-\u1842]")


def _read_todo_chunk(text: str) -> str:
    core = text.strip()
    if not core:
        return text
    start = len(text) - len(text.lstrip())
    end = len(text.rstrip())
    return text[:start] + to_cyrillic(todo_to_translit(core)) + text[end:]


def hudum_to_kalmyk(text: str) -> Reading:
    require_hudum(text)
    converter = get_converter()
    count = 0

    def read_run(match):
        nonlocal count
        source = match[0]
        if not _HUDUM_LETTER.search(source):
            return source.translate(_PUNCTUATION)
        todo = converter.convert(source, "todo")
        parts = []
        offset = 0
        for word in _MONGOLIAN_WORD.finditer(todo):
            if _HUDUM_ONLY.search(word[0]) and not _TODO_LETTER.search(word[0]):
                parts.extend((_read_todo_chunk(todo[offset:word.start()]), word[0]))
                offset = word.end()
                count += 1
        parts.append(_read_todo_chunk(todo[offset:]))
        return "".join(parts)

    return Reading(_MONGOLIAN_RUN.sub(read_run, text), unresolved=count)


def khalkha_to_hudum(text: str) -> Reading:
    if not _CYRILLIC_LETTER.search(text) or _HUDUM_LETTER.search(text) or _TODO_LETTER.search(text):
        raise ValueError("Ожидается текст на монгольской кириллице.")
    try:
        process = subprocess.run(
            ["node", str(_KHALKHA_ENCODER)], input=text, capture_output=True,
            encoding="utf-8", timeout=15, check=True,
        )
        return Reading(**json.loads(process.stdout))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Конвертер монгольской кириллицы недоступен.") from exc
