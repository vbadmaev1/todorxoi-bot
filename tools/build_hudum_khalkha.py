"""Build the lookup from the CC0 Eck and Mazaalai dictionaries."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from core.hudum_reading import _CYRILLIC_LETTER, _HUDUM_LETTER


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    forward = Counter()

    def add(rows):
        normalized = {
            (hudum.strip(), " ".join(cyrillic.lower().split()))
            for cyrillic, hudum in rows if _CYRILLIC_LETTER.search(cyrillic)
            and _HUDUM_LETTER.search(hudum) and not _CYRILLIC_LETTER.search(hudum)
        }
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

    entries = [(c, h, count) for (c, h), count in sorted(forward.items())]
    args.output.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
