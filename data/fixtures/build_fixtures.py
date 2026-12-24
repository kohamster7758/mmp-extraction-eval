"""Build the stand-in model answers used to test the scorer.

These files are not a model's work and are never reported as one. They exist so
that the scorer can be checked without an API key, and so that a change to the
scorer that stops noticing a failure shows up as a failing test.

    python data/fixtures/build_fixtures.py

A score taken on these files says nothing about any model. The tests assert
that the scorer sees the damage, not that anything extracted anything.
"""

from __future__ import annotations

import copy
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
GOLD = HERE.parent / "gold.jsonl"

PRED_FIELDS = [
    "case_id", "target", "assay", "readout",
    "parent_label", "parent_smiles", "parent_op", "parent_value", "parent_unit",
    "analogue_label", "analogue_smiles", "analogue_op", "analogue_value",
    "analogue_unit",
]


def load_gold() -> list[dict]:
    with GOLD.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def as_prediction(row: dict) -> dict:
    return {name: row[name] for name in PRED_FIELDS}


def write(name: str, rows: list[dict]) -> None:
    path = HERE / name
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("%-24s %d rows" % (name, len(rows)))


def main() -> None:
    gold = load_gold()
    perfect = [as_prediction(r) for r in gold]
    write("perfect.jsonl", perfect)

    # The two sides of a pair keep their structures and trade their numbers.
    rows = copy.deepcopy(perfect)
    for row in rows[:2]:
        row["parent_value"], row["analogue_value"] = (
            row["analogue_value"], row["parent_value"])
    write("values_swapped.jsonl", rows)

    # The unit falls off three analogues.
    rows = copy.deepcopy(perfect)
    for row in rows[:3]:
        row["analogue_unit"] = ""
    write("unit_dropped.jsonl", rows)

    # Every inequality is read as an equality.
    rows = copy.deepcopy(perfect)
    for row in rows:
        for side in ("parent", "analogue"):
            if row[side + "_op"] != "=":
                row[side + "_op"] = "="
    write("inequality_lost.jsonl", rows)

    # Three pairs never come back.
    rows = copy.deepcopy(perfect)
    write("missing_pairs.jsonl", rows[:-3])

    # The analogue is reported as its epimer: a structure the case does print,
    # but not the one the pair is about.
    rows = copy.deepcopy(perfect)
    for row in rows[:2]:
        row["analogue_smiles"] = row["analogue_smiles"].replace(
            "[C@@H]", "[C@H]", 1)
    write("stereo_flipped.jsonl", rows)

    # The value from the second table is used for the first table's readout.
    rows = copy.deepcopy(perfect)
    touched = 0
    for row in rows:
        if row["case_id"] in ("C06", "C11") and isinstance(row["analogue_value"], float):
            row["analogue_value"] = row["analogue_value"] * 7
            touched += 1
    rows_note = "assay_crossed.jsonl"
    write(rows_note, rows)
    print("  (%d rows carried the other table's number)" % touched)


if __name__ == "__main__":
    main()
