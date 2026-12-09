"""Build the lookup from the CC0 Eck and Mazaalai dictionaries."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
from pathlib import Path

from core.hudum_reading import _CYRILLIC_LETTER, _HUDUM_LETTER, _lookup_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    pairs = defaultdict(Counter)

    def add(rows):
        normalized = {
            (_lookup_key(hudum), " ".join(cyrillic.lower().split()))
            for cyrillic, hudum in rows if _CYRILLIC_LETTER.search(cyrillic)
            and _HUDUM_LETTER.search(hudum) and not _CYRILLIC_LETTER.search(hudum)
        }
        for hudum, cyrillic in normalized:
            pairs[hudum][cyrillic] += 1

    eck = (args.source / "eck" / "cyrillic_mongol.csv").read_text(encoding="utf-8-sig")
    add((fields[1], fields[2]) for line in eck.splitlines()[1:]
        if len(fields := line.split("\t")) >= 3)
    with (args.source / "mazaalai" / "dataset.csv").open(newline="", encoding="utf-8-sig") as handle:
        add((row["cyrillic"] or "", row["unicode"] or "") for row in csv.DictReader(handle))

    table = []
    for hudum, forms in sorted(pairs.items()):
        ranked = sorted(forms, key=lambda form: (-forms[form], len(form), form))
        table.append("\t".join((hudum, *ranked)))
    args.output.write_bytes(gzip.compress(("\n".join(table) + "\n").encode("utf-8"), mtime=0))


if __name__ == "__main__":
    main()
