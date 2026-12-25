"""Add short, attributed excerpts from a local corpus to a v1 search index.

Only fields explicitly listed here may be included in the public index.
Neither original scans nor the local corpus database belong in git.
"""
import argparse
from collections import Counter
from itertools import groupby
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from core.context_search import words


def eligible(text):
    return (20 <= len(text) <= 145 and text.endswith((".", "!", "?", "!»", "?»", ".»"))
            and not re.search(r"\s[.,!?]|\b(?:болен\w*|гиен|йовен|өген|авен|үлден|чаден|тогтен|үзгден|меден|оден|келгден|күүнден)\b|\.{2}|[<>@/\\_\d]|[a-z]", text, re.I)
            and not re.search(r"\b[А-ЯЁӘӨҮҺҖҢ]{3,}\b|[а-яәөүһҗң]- [А-ЯӘӨҮҺҖҢ]", text)
            and not re.search(r"\b[а-яәөүһҗң]{1,2}\s[а-яәөүһҗң]\s[а-яәөүһҗң]\b", text)
            and text.count("«") == text.count("»") and text.count("(") == text.count(")"))


def excerpts(corpus, full=False):
    """Sample across each work. Keep clean pages with high vocabulary coverage."""
    sources = corpus.execute("""
        SELECT id,collection,author,title,path FROM sources
        WHERE collection IN ('kit','pdf','flipbooks')
        ORDER BY CASE collection WHEN 'pdf' THEN 0 WHEN 'kit' THEN 1 ELSE 2 END, id
    """)
    for src, kind, author, title, path in sources:
        secondary = kind == "kit" and "дегтрмүд | books" not in path and "Бембин Тимофе" not in path
        if secondary and not author and not full and not re.search("[әөүһҗң]", title, re.I):
            continue
        name = " — ".join(filter(None, (author, title.split(" = ")[0])))
        if not title or len(name) > 160 or re.search(r'[/\\@<>]|https?:', name):
            continue
        press = int(bool(re.search("хальмг [уү]нн", name, re.I)))
        rows = corpus.execute("""
            SELECT p.page,p.location,p.body,p.quality,g.method,g.confidence,p.ordinal
            FROM passages p JOIN pages g USING(source,page)
            LEFT JOIN excluded e USING(source,page)
            WHERE p.source=? AND e.reason IS NULL
              AND ((p.coverage>=0.94 AND p.quality<=5) OR
                 (? AND p.coverage=1 AND p.edits='[]' AND g.method='layer'
                  AND length(p.body) BETWEEN 38 AND 120))
            ORDER BY p.page,p.ordinal
        """, (src, secondary))
        candidates = []
        for page, loc, text, cost, method, confidence, ordinal in rows:
            if secondary:
                if not re.fullmatch(r'[«—– ]*[А-ЯЁӘӨҮҺҖҢ][а-яёәөүһҗң ,.—–«»?!-]+', text):
                    continue
                if not re.search('[әөүһҗң]', text, re.I) or text.count(",") > 3:
                    continue
                cost = 6
            if kind == "pdf" and page <= 2:
                continue
            if method == "tesseract" and confidence < 83:
                continue
            text = re.sub(r"^--\s*", "— ", text)
            if not eligible(text):
                continue
            tokens = words(text)
            if not 4 <= len(tokens) <= 18 or len(set(tokens)) < 4:
                continue
            if re.search(r"[а-яәөүһҗң][,.!:;?][а-яәөүһҗң]|--|\s[;:]", text, re.I):
                continue
            if kind == "flipbooks" and (
                len(tokens) < 6 or ":" in text or text.count(",")*3 >= len(tokens)
                or re.search(r"\b(?:бичтн|умштн|олнтн|үлгүрнь|зура|тәвтн|заавр|даалһвр)\b", text, re.I)
            ):
                continue
            if not loc:
                loc = "Фрагмент " + str(ordinal + 1)
            if method in ("tesseract", "prior_ocr"):
                loc += " · OCR"
            score = cost + abs(len(tokens)-9) + (kind == "flipbooks") * 3
            candidates.append((score, tokens, text, name, loc, press))
        if not candidates:
            continue
        if full:
            yield from candidates
            continue
        total = corpus.execute("SELECT sum(fragments) FROM pages WHERE source=?", (src,)).fetchone()[0]
        n = min(len(candidates), total // 10, 450 if kind == "kit" and not secondary else 100)
        # Keep the original distributed sample, then favour less common vocabulary.
        chosen = set()
        for i in range(n):
            lo = len(candidates) * i // n
            hi = len(candidates) * (i+1) // n
            chosen.add(min(range(lo, hi), key=lambda j: candidates[j][0]))
        budget = min(len(candidates), total // 5, 1200)
        freq = Counter(w for _, tokens, *_ in candidates for w in set(tokens))

        def priority(j):
            score, tokens, *_ = candidates[j]
            return score - sum(1 / freq[w] for w in dict.fromkeys(tokens))

        extra = sorted((j for j in range(len(candidates)) if j not in chosen), key=priority)
        chosen.update(extra[:budget-len(chosen)])
        for j in sorted(chosen):
            yield candidates[j]

    # The base index already samples fairy tales, proverbs, prose and the newspaper.
    rows = corpus.execute("""
        SELECT c.source,c.body,c.title,c.author,c.location,c.collection,c.press,s.path,c.coverage
        FROM concordance c JOIN sources s ON s.id=c.source
        WHERE c.method IS NULL AND c.collection IN (
            'Oyrad Corpus','Хальмг үнн','Архив web-corpora.net','Корпус книг Todorxoi',
            'Җаңһр','Пословицы','Очра Номт · OCR')
        ORDER BY c.press,c.source,c.rowid
    """)
    for _, group in groupby(rows, key=lambda row: row[0]):
        items = list(group)
        _, _, title, author, _, kind, press, path, _ = items[0]
        if kind == "Oyrad Corpus":
            if "/fairy_tales/" in path and re.search("[А-Яа-я]", title):
                if not full:
                    continue
                title = "Сказка «" + title.removesuffix(" xal") + "»"
            elif "/Jangar/" in path:
                title = "Җаңһр · Oyrad Corpus · " + title
            else:
                title = "Oyrad Corpus · " + title.replace("_", " ")
        elif not full and not (kind == "Архив web-corpora.net" and press):
            continue
        elif kind == "Хальмг үнн":
            title = "Хальмг үнн · " + title
        name = " — ".join(filter(None, (author, title)))
        if not title or len(name)>160 or re.search(r'[/\\@<>]|https?:', name):
            continue
        candidates = []
        for _, body, _, _, loc, _, _, _, coverage in items:
            if coverage < 0.94 or len(loc)>110 or not eligible(body):
                continue
            tokens = words(body)
            if 4 <= len(tokens) <= 20 and body.lstrip("«—–- ")[:1].isupper():
                candidates.append((abs(len(tokens)-9)+2, tokens, body, name, loc, int(press)))
        if full:
            yield from candidates
        else:
            yield from sorted(candidates, key=lambda x: x[0])[:min(len(items)//5, 8 if press else 450)]


def expand(db, corpus, full=False):
    roots = dict(db.execute("SELECT term, lemma FROM forms"))
    seen = set()
    rows = []
    for key, body, title, location, press, cost in db.execute(
            "SELECT surface,body,title,location,press,quality FROM quotes ORDER BY rowid"):
        if eligible(body) and key not in seen:
            seen.add(key)
            rows.append((key, body, title, location, press, cost))
    count = len(rows)
    for cost, tokens, body, title, loc, press in excerpts(corpus, full):
        key = " ".join(tokens)
        if key in seen:
            continue
        seen.add(key)
        rows.append((key, body, title, loc, press, cost))
    if len(rows) <= count:
        raise ValueError("No new excerpts found")
    db.execute("DELETE FROM quotes")
    for key, body, title, loc, press, score in rows:
        bases = " ".join(roots.get(w,w) for w in key.split())
        db.execute("INSERT INTO quotes VALUES (?,?,?,?,?,?,?)",
                   (key, bases, body, title, loc, press, score))
    db.execute("INSERT INTO quotes(quotes) VALUES ('optimize')")
    db.execute("INSERT INTO quotes(quotes) VALUES ('integrity-check')")
    db.commit()
    db.execute("VACUUM")
    print(f"Retained {count}, added {len(rows)-count}, total {len(rows)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--full", action="store_true", help="Local only: all eligible book excerpts")
    args = parser.parse_args()
    output = args.output.resolve()
    if args.full and output.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Store the full index outside the repository")
    if output in (args.corpus.resolve(),args.base.resolve()):
        parser.error("Use a separate output file")
    temp = output.with_suffix(".building")
    with closing(sqlite3.connect(temp)) as db:
        with closing(sqlite3.connect(args.base.resolve().as_uri()+"?mode=ro", uri=True)) as base:
            base.backup(db)
        with closing(sqlite3.connect(args.corpus.resolve().as_uri()+"?mode=ro", uri=True)) as corpus:
            expand(db,corpus,args.full)
    temp.replace(output)


if __name__ == "__main__":
    main()
