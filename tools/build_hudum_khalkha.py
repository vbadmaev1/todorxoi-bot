"""Build the lookup from the CC0 Eck and Mazaalai dictionaries."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

from core.hudum_reading import _CYRILLIC_LETTER, _HUDUM_LETTER, _lookup_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--forward-json", type=Path)
    args = parser.parse_args()
    pairs = defaultdict(Counter)
    forward = Counter()

    def add(rows):
        normalized = {
            (hudum.strip(), " ".join(cyrillic.lower().split()))
            for cyrillic, hudum in rows if _CYRILLIC_LETTER.search(cyrillic)
            and _HUDUM_LETTER.search(hudum) and not _CYRILLIC_LETTER.search(hudum)
        }
        # Each edition counts as one vote for each normalized pair.
        for hudum, cyrillic in {(_lookup_key(h), c) for h, c in normalized}:
            pairs[hudum][cyrillic] += 1
        if args.forward_json:
            forward.update(
                (cyrillic, hudum) for hudum, cyrillic in normalized
                if _CYRILLIC_LETTER.fullmatch(cyrillic[0]) and cyrillic.isalpha()
                and all(_HUDUM_LETTER.fullmatch(ch) or ch in "\u180b\u180c\u180d\u180e\u180f\u202f"
                        for ch in hudum)
            )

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
    if args.forward_json:
        entries = [(c, h, count) for (c, h), count in sorted(forward.items())]
        args.forward_json.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
