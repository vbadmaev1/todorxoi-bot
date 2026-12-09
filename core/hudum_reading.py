"""Латиница худума и запись монгольской кириллицы худумом."""

import json
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[1]
_KHALKHA_ENCODER = _ROOT / "tools" / "khalkha" / "convert.mjs"

_HUDUM_LETTER = re.compile(r"[\u1820-\u1842]")
_TODO_LETTER = re.compile(r"[\u1843-\u185c\u1898\u1899]")
_CYRILLIC_LETTER = re.compile(r"[А-Яа-яЁёӨөҮү]")
_WORD = re.compile(r"[\u1820-\u1842][\u1820-\u1842\u180b-\u180f\u200c\u200d]*")
_IGNORABLE = str.maketrans("", "", "\u180b\u180c\u180d\u180f\u200c\u200d")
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
