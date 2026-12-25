"""Pack the cleaned concordance and retained curated excerpts into read-only SQLite shards."""
import argparse
from contextlib import ExitStack, closing
from pathlib import Path
import re
import sqlite3

from core.context_search import words
from tools.build_context import SCHEMA
from tools.expand_context import eligible

PARTS = 8
QUOTE_SCHEMA = SCHEMA[SCHEMA.index("CREATE VIRTUAL TABLE quotes"):]


def attribution(kind, title, author, loc, method, ordinal, jangar):
    if kind == "Хальмг үнн":
        title = kind + " · " + title
    elif kind == "Oyrad Corpus":
        if jangar:
            title = "Җаңһр · Oyrad Corpus · " + title
        elif not title.startswith("Сказка «"):
            title = kind + " · " + title
        title = title.replace("_", " ")
    elif kind.startswith(("INEL", "Keleni")):
        title = kind + " · " + title
    name = " — ".join(filter(None, (author, title))) or kind
    loc = loc or f"Фрагмент {ordinal+1}"
    if (method or "").startswith(("prior_ocr", "tesseract")) or kind.endswith("OCR"):
        loc += " · OCR"
    if re.search(r"/Users/|https?://|@", name + loc):
        raise ValueError("Unexpected private or external metadata")
    return name, loc


def adjacent(previous, current):
    if not previous:
        return False
    source, page, ordinal, kind, loc = current
    prev_source, prev_page, prev_ordinal, _, prev_loc = previous
    if source != prev_source or kind == "Пословицы":
        return False
    if page == prev_page:
        return ordinal == prev_ordinal + 1
    # In archival sources page is a global line ID. Only follow consecutive
    # numbered lines, never a page boundary or a missing line.
    if page != prev_page + 1 or ordinal or prev_ordinal:
        return False
    a = re.fullmatch(r"(.*Строка )(\d+)", prev_loc)
    b = re.fullmatch(r"(.*Строка )(\d+)", loc)
    return bool(a and b and a[1] == b[1] and int(b[2]) == int(a[2]) + 1)


def pack(base, corpus, folder):
    folder.mkdir(exist_ok=True)
    names = ["context.db"] + [f"context-{i}.db" for i in range(1, PARTS)]
    with ExitStack() as stack:
        def connect(path, readonly=False):
            url = path.resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rwc")
            return stack.enter_context(closing(sqlite3.connect(url, uri=True)))

        old, data = connect(base, True), connect(corpus, True)
        if any((folder / name).exists() for name in names):
            raise ValueError("Build into an empty directory")
        dbs = [connect(folder / name) for name in names]
        old.backup(dbs[0])
        dbs[0].executescript("""
            DELETE FROM quotes;
            CREATE TABLE shards(name TEXT PRIMARY KEY) WITHOUT ROWID;
        """)
        dbs[0].executemany("INSERT INTO shards VALUES (?)", [(n,) for n in names[1:]])
        for i, db in enumerate(dbs):
            if i:
                db.executescript(QUOTE_SCHEMA)
            db.execute("CREATE TABLE links(id INTEGER PRIMARY KEY, before_id INTEGER, after_id INTEGER)")
        roots = dict(old.execute("SELECT term,lemma FROM forms"))
        curated = {r[0]: r[1:] for r in old.execute(
            "SELECT surface,body,title,location,press,quality FROM quotes")}
        loads = [30000] + [0]*(PARTS-1)
        source_part = {}
        for src, size in data.execute(
                "SELECT source,count(*) FROM concordance GROUP BY source ORDER BY 2 DESC,1"):
            part = min(range(PARTS), key=loads.__getitem__)
            loads[part] += size
            source_part[src] = part

        def insert(part, key, body, title, loc, press, cost):
            bases = " ".join(roots.get(w, w) for w in key.split())
            return dbs[part].execute("INSERT INTO quotes VALUES (?,?,?,?,?,?,?)",
                (key, bases, body, title, loc, press, cost)).lastrowid

        previous = None
        rows = data.execute("""
            SELECT c.source,c.page,c.ordinal,c.collection,c.location,c.title,c.author,
                   c.method,c.body,c.coverage,c.press,instr(s.path,'/Jangar/')>0
            FROM concordance c JOIN sources s ON s.id=c.source
            ORDER BY c.source,c.page,c.ordinal
        """)
        for src, page, ordinal, kind, loc, title, author, method, body, coverage, press, jangar in rows:
            part = source_part[src]
            name, label = attribution(kind, title, author, loc, method, ordinal, jangar)
            press = int(press or bool(re.search("хальмг [уү]нн", name, re.I)))
            tokens = words(body)
            key = " ".join(tokens)
            retained = curated.pop(key, None)
            if retained and int(retained[3]) == int(press):
                cost = retained[4]
            else:
                cost = (20 + round(50*(1-coverage)) + abs(len(tokens)-9)
                        + 12 * (not eligible(body)) + 6 * label.endswith("OCR"))
            rowid = insert(part, key, body, name, label, int(press), cost)
            current = (src, page, ordinal, kind, loc)
            if adjacent(previous, current):
                db = dbs[part]
                db.execute("INSERT INTO links VALUES (?,NULL,?) ON CONFLICT(id) DO UPDATE SET after_id=excluded.after_id",
                           (rowid-1, rowid))
                db.execute("INSERT INTO links VALUES (?,?,NULL)", (rowid, rowid-1))
            previous = current
        print("Additional curated excerpts", len(curated), flush=True)
        for key, row in curated.items():
            insert(0, key, *row)
        for name, db in zip(names, dbs):
            db.execute("INSERT INTO quotes(quotes) VALUES ('optimize')")
            db.execute("INSERT INTO quotes(quotes) VALUES ('integrity-check')")
            db.commit()
            db.execute("VACUUM")
            print(name, db.execute("SELECT count(*) FROM quotes").fetchone()[0],
                  (folder/name).stat().st_size, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "corpus", "folder"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    pack(args.base, args.corpus, args.folder)
