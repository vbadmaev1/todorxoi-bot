"""Build the portable search index from local exports. Run as python -m tools.build_context."""
import argparse
import csv
import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from core.context_search import INDEX, words

SCHEMA = """
CREATE TABLE glossary(term TEXT PRIMARY KEY, translation TEXT, source TEXT) WITHOUT ROWID;
CREATE TABLE analyses(term TEXT, lemma TEXT, gloss TEXT, PRIMARY KEY(term,lemma)) WITHOUT ROWID;
CREATE TABLE forms(term TEXT PRIMARY KEY, lemma TEXT) WITHOUT ROWID;
CREATE VIRTUAL TABLE quotes USING fts5(surface, roots, body UNINDEXED, title UNINDEXED,
    location UNINDEXED, press UNINDEXED, quality UNINDEXED);
"""


def dictionary(path):
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["RUS"].strip():
                gloss = row["RUS"].strip().replace("хорошое", "хорошее")
                yield " ".join(words(row["XAL"])), ", ".join(dict.fromkeys(gloss.split(", "))), "halmg.ru"
    data = json.loads((INDEX.parents[1] / "webapp/jangar/data/todaeva.json").read_text())
    for entry in data["entries"]:
        for _, _, examples in entry["s"]:
            for xal, _, ru, *_ in examples or []:
                tokens = words(xal)
                if (ru and 2 <= len(tokens) <= 6 and len(ru.split()) <= 2 * len(tokens) + 1
                        and not re.search(r"[()\d…]|\.\.\.", xal + ru)):
                    yield " ".join(tokens), ru, f"Б. Х. Тодаева, с. {entry['p']}"


def morphology(folder):
    analyses = defaultdict(dict)
    for path in sorted(folder.glob("document-*.json")):
        for document in json.loads(path.read_text())["results"]:
            for token in document["tokens"]:
                term = token["text"].lower()
                for a in token["analyses"]:
                    lemma, gloss = a["lemma"], a["translation_ru"]
                    if not lemma or not gloss or words(lemma) != [lemma.lower()]:
                        continue
                    lemma = lemma.lower()
                    analyses[term].setdefault(lemma, gloss)
                    analyses[lemma].setdefault(lemma, gloss)
    if not analyses:
        raise ValueError("Нет морфологических разборов")
    return analyses


def passages(path):
    # Read the desktop concordance as data, never evaluate its JavaScript.
    data, meta = path.read_text().split("], sources: ")
    docs = json.loads(meta.strip().removesuffix("};"))
    for line in data.splitlines()[1:]:
        idx, loc, text = json.loads(line.rstrip(","))
        doc = docs[idx]
        kind, title = doc["collection"], doc["title"]
        if kind == "Oyrad Corpus" and "/fairy_tales/" in doc["path"]:
            if not re.search("[А-Яа-я]", title) or "үнн" in title.lower():
                continue
            title = "Сказка «" + title.removesuffix(" xal") + "»"
        elif kind == "Корпус книг Todorxoi":
            loc = loc.split(" · ")[0] if loc.startswith("Стр.") else ""
        elif kind == "Архив web-corpora.net":
            if re.search(r"хальмг [уү]нн", title, re.I):
                continue
        elif kind == "Хальмг үнн":
            if loc.split(" · ")[-1] in ("Строка 1", "Строка 2"):
                continue
            title = f"Хальмг үнн · {title}"
        elif kind not in ("Җаңһр", "Пословицы"):
            continue
        if not title or len(title) > 125 or len(loc) > 110:
            continue
        for sentence in re.split(r'(?<=[.!?…])\s+', text):
            sentence = unicodedata.normalize("NFC", sentence.strip())
            if not 20 <= len(sentence) <= 145 or not sentence.endswith((".", "!", "?", "…")):
                continue
            if re.search(r"[A-Za-z@_<>/\d]|\.{3}|\ufffd", sentence):
                continue
            tokens = words(sentence)
            if 4 <= len(tokens) <= 18:
                yield kind, title, loc, sentence, tokens


def select_quotes(path):
    # Spread short excerpts across each work. Never ship a complete document.
    by_work = defaultdict(list)
    for kind, title, loc, text, tokens in passages(path):
        by_work[kind, title].append((loc, text, tokens))
    seen = set()
    for (kind, title), items in sorted(by_work.items(), key=lambda pair: pair[0][0] == "Хальмг үнн"):
        press = int(kind == "Хальмг үнн")
        count = min(2 if press else 450, len(items) // 5)
        for i in range(count):
            loc, text, tokens = items[(i * len(items) + len(items)//2) // count]
            key = " ".join(tokens)
            if key not in seen:
                seen.add(key)
                yield key, text, title, loc, press, abs(len(tokens)-9)


def build(db, dictionary_path, documents, corpus):
    db.executescript(SCHEMA)
    db.executemany("INSERT OR IGNORE INTO glossary VALUES(?,?,?)", dictionary(dictionary_path))
    analyses = morphology(documents)
    db.executemany("INSERT INTO analyses VALUES(?,?,?)",
                   ((w, l, g) for w, choices in analyses.items() for l, g in choices.items()))
    roots = {w: next(iter(a)) for w, a in analyses.items() if len(a) == 1 and w not in a and len(w) > 2}
    db.executemany("INSERT INTO forms VALUES(?,?)", roots.items())
    for surface, *fields in select_quotes(corpus):
        normalized = " ".join(roots.get(w, w) for w in surface.split())
        db.execute("INSERT INTO quotes VALUES(?,?,?,?,?,?,?)", (surface, normalized, *fields))
    db.execute("INSERT INTO quotes(quotes) VALUES('optimize')")
    db.commit()
    db.execute("VACUUM")
    for table in ("glossary", "analyses", "forms", "quotes"):
        print(table, db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dictionary", "documents", "corpus"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    temp = INDEX.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    with closing(sqlite3.connect(temp)) as db:
        build(db, args.dictionary, args.documents, args.corpus)
    temp.replace(INDEX)
