"""Read-only Kalmyk concordance. The index is built offline by tools/build_context.py."""
import logging
import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from . import fix_letters

log = logging.getLogger(__name__)
INDEX = Path(__file__).resolve().parents[1] / "assets/context.db"
WORD = re.compile(r"[а-яёәөүһҗң]+", re.I)
MAX_WORDS = 6


def words(text):
    return WORD.findall(unicodedata.normalize("NFC", text).lower())


@dataclass(frozen=True)
class Meaning:
    word: str
    base: str
    translation: str
    source: str


@dataclass(frozen=True)
class Example:
    text: str
    source: str
    start: int
    end: int
    variant: bool


def _meaning(db, key):
    row = db.execute("SELECT translation, source FROM glossary WHERE term=?", (key,)).fetchone()
    return Meaning(key, "", *row) if row else None


def _base(db, term):
    row = db.execute("SELECT lemma FROM forms WHERE term=?", (term,)).fetchone()
    return row[0] if row else term


def _translate(db, query):
    exact = _meaning(db, " ".join(query))
    if exact:
        return [exact]
    result = []
    for term in dict.fromkeys(query):
        direct = _meaning(db, term)
        if direct:
            result.append(direct)
            continue
        rows = db.execute("SELECT lemma, gloss FROM analyses WHERE term=? ORDER BY lemma LIMIT 2", (term,))
        candidates = [Meaning(term, lemma if lemma != term else "", gloss, "web-corpora.net") for lemma, gloss in rows]
        result.extend(candidates or [Meaning(term, "", "", "")])
    return result


def _examples(db, query, limit):
    # Both FTS phrases have exactly one token per original word. Keep positions
    # aligned to highlight the actual inflected form, even for multi-word queries.
    bases = [_base(db, w) for w in query]
    match = 'surface:"' + " ".join(query) + '" OR roots:"' + " ".join(bases) + '"'
    rows = db.execute("""
        SELECT surface, roots, body, title, location, press FROM quotes
        WHERE quotes MATCH ? ORDER BY press, quality, rowid
    """, (match,))
    groups = {}
    for surface, roots, body, title, location, press in rows:
        positions = list(WORD.finditer(body))
        original = surface.split()
        for variant, (tokens, target) in enumerate(((original, query), (roots.split(), bases))):
            i = next((i for i in range(len(tokens) - len(target) + 1)
                      if tokens[i:i+len(target)] == target
                      and (len(query) == 1 or any(a == b for a, b in zip(original[i:], query)))), None)
            if i is not None:
                start, end = positions[i].start(), positions[i+len(target)-1].end()
                source = " · ".join(filter(None, (title, location)))
                example = Example(body, source, start, end, bool(variant))
                groups.setdefault((press, variant), {}).setdefault(title, []).append(example)
                break
    # Exhaust non-press sources first. Within a tier, rotate works before repeats.
    result = []
    for key in sorted(groups):
        buckets = list(groups[key].values())
        for depth in range(limit):
            for bucket in buckets:
                if depth < len(bucket):
                    result.append(bucket[depth])
                    if len(result) == limit:
                        return result
    return result


def search(text, path=INDEX):
    text = fix_letters.normalize_lookalikes(text)
    query = words(text)
    if not 1 <= len(query) <= MAX_WORDS or len(text) > 120 or re.search(
            r"[^а-яёәөүһҗң\s.,!?…«»“”\"'—–-]", text, re.I):
        raise ValueError("Введите от 1 до 6 слов калмыцкой кириллицей, например «сән күн».")
    # Correct the whole phrase once, so both lookups use the same spelling.
    # Let the automatic detector decide whether to change anything.
    try:
        query = words(fix_letters.fix_text(text).text)
    except OSError:
        log.exception("Словарь исправлений недоступен, ищем исходный текст")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        return _translate(db, query), _examples(db, query, 3)
