"""Read-only Kalmyk concordance. The index is built offline by tools/build_context.py."""
import logging
import os
import re
import sqlite3
import unicodedata
from collections import deque
from contextlib import closing, contextmanager
from functools import lru_cache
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
    before: str = ""
    after: str = ""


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


@contextmanager
def open_index(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='shards'").fetchone():
            for i, (name,) in enumerate(db.execute("SELECT name FROM shards ORDER BY name"), 1):
                if not re.fullmatch(r"context-[0-9]+[.]db", name):
                    raise ValueError("Некорректное имя части индекса")
                uri = (path.parent / name).as_uri() + "?mode=ro&immutable=1"
                db.execute(f"ATTACH DATABASE ? AS part{i}", (uri,))
        yield db


def _matches(db, query):
    """Merge all shards before rotating works and slicing pages."""
    query = list(query)
    bases = [_base(db, w) for w in query]
    exact = " " + " ".join(query) + " "
    groups = {(press, variant): [] for press in (0, 1) for variant in (False, True)}
    for _, schema, _ in db.execute("PRAGMA database_list").fetchall():
        if schema == "temp":
            continue
        for column, target in (("surface", query), ("roots", bases)):
            variant = column == "roots"
            match = column + ':"' + " ".join(target) + '"'
            rows = db.execute(f"""
                SELECT rowid, title, surface, roots, press, quality FROM {schema}.quotes
                WHERE quotes MATCH ?
            """, (match,))
            for rowid, title, surface, roots, press, quality in rows:
                if variant and exact in " " + surface + " ":
                    continue
                original = surface.split()
                tokens = roots.split() if variant else original
                for i in range(len(tokens) - len(target) + 1):
                    if tokens[i:i+len(target)] != target:
                        continue
                    if variant and len(query) > 1 and not any(
                            a == b for a, b in zip(original[i:], query)):
                        continue
                    groups[int(press), variant].append((quality, schema, rowid, title, i))
                    break
    result = []
    titles = set()
    for (_, variant), hits in groups.items():
        buckets = {}
        hits.sort()
        for _, schema, rowid, title, i in hits:
            buckets.setdefault(title, deque()).append((schema, rowid, i, variant))
        titles.update(buckets)
        active = deque(buckets.values())
        while active:
            bucket = active.popleft()
            result.append(bucket.popleft())
            if bucket:
                active.append(bucket)
    return result, len(titles)


@lru_cache(maxsize=12)
def _ranked(path, version, query):
    # Reuse row references for page turns. Never cache open connections or bodies.
    with open_index(path) as db:
        return _matches(db, query)


def _render_examples(db, refs, width):
    examples = []
    linked = db.execute("SELECT 1 FROM sqlite_master WHERE name='links'").fetchone()
    for schema, rowid, i, variant in refs:
        body, title, location = db.execute(
            f"SELECT body, title, location FROM {schema}.quotes WHERE rowid=?", (rowid,)
        ).fetchone()
        before = after = ""
        if linked:
            pair = db.execute(f"""
                SELECT prev.body, next.body FROM {schema}.links AS l
                LEFT JOIN {schema}.quotes AS prev ON prev.rowid=l.before_id
                LEFT JOIN {schema}.quotes AS next ON next.rowid=l.after_id
                WHERE l.id=?
            """, (rowid,)).fetchone()
            if pair:
                before, after = pair[0] or "", pair[1] or ""
        positions = list(WORD.finditer(body))
        source = " · ".join(filter(None, (title, location)))
        examples.append(Example(body, source, positions[i].start(),
                                positions[i+width-1].end(), variant, before, after))
    return examples


def _examples(db, query, limit=None):
    refs, _ = _matches(db, query)
    return _render_examples(db, refs[:limit], len(query))


def _query(text, correct):
    text = fix_letters.normalize_lookalikes(text)
    query = words(text)
    if not 1 <= len(query) <= MAX_WORDS or len(text) > 120 or re.search(
            r"[^а-яёәөүһҗң\s.,!?…«»“”\"'—–-]", text, re.I):
        raise ValueError("Введите от 1 до 6 слов калмыцкой кириллицей, например «сән күн».")
    if not correct:
        return query
    # Correct the whole phrase once, so both lookups use the same spelling.
    # Let the automatic detector decide whether to change anything.
    try:
        query = words(fix_letters.fix_text(text).text)
    except OSError:
        log.exception("Словарь исправлений недоступен, ищем исходный текст")
    return query


@dataclass(frozen=True)
class Page:
    query: str
    meanings: list[Meaning]
    examples: list[Example]
    total: int
    sources: int
    number: int
    pages: int


PAGE_SIZE = 5


def search_page(text, number=0, *, path=None, correct=True):
    query = _query(text, correct)
    path = Path(path or os.environ.get("CONTEXT_INDEX") or INDEX).expanduser().resolve()
    refs, sources = _ranked(path, path.stat().st_mtime_ns, tuple(query))
    with open_index(path) as db:
        pages = max(1, (len(refs) + PAGE_SIZE - 1) // PAGE_SIZE)
        number = min(max(0, number), pages - 1)
        offset = number * PAGE_SIZE
        examples = _render_examples(db, refs[offset:offset+PAGE_SIZE], len(query))
        return Page(" ".join(query), _translate(db, query), examples,
                    len(refs), sources, number, pages)


def search(text, path=None):
    """Return all matches for offline callers. Telegram uses search_page."""
    query = _query(text, True)
    path = Path(path or os.environ.get("CONTEXT_INDEX") or INDEX).expanduser().resolve()
    with open_index(path) as db:
        return _translate(db, query), _examples(db, query)
