"""Score a model's extracted pairs against the gold answers.

    python score.py --pred data/fixtures/perfect.jsonl
    python score.py --pred runs/my_run.jsonl --json results/my_run/score.json

The score is taken against every gold pair, before anything is filtered out.
A run that drops rows loses recall; it cannot buy precision by staying silent. The
checks in checks.py are reported beside the score and never decide it.

Matching. A predicted pair is lined up with a gold pair by the canonical SMILES of
both of its structures, inside the same case. That pairing is the only thing the
structures are used for. Everything else -- labels, target, assay, readout, the
operator, the number, the unit -- is then compared field by field, and the pair
counts as a hit only when all of them agree.

Numbers. 1.0 and 1.00 are the same number. Units are compared as printed: µM is
not converted to nM, because the question is whether the unit survived, not
whether the extractor can do arithmetic. `<` and `<=` are different operators.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import unicodedata

import checks

FIELDS = [
    "parent_label", "parent_op", "parent_value", "parent_unit",
    "analogue_label", "analogue_op", "analogue_value", "analogue_unit",
    "target", "assay", "readout",
]

OPERATORS = {"≤": "<=", "≥": ">=", "≃": "~", "≈": "~", "": "="}


def read_jsonl(path: pathlib.Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as fh:
        for n, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit("%s line %d is not JSON: %s" % (path, n, exc))
    return rows


def norm_text(value) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split()).casefold()


def norm_unit(value) -> str:
    """Unicode normalisation only. The magnitude is never touched."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).strip()
    # MICRO SIGN and GREEK SMALL LETTER MU are the same unit, written twice.
    return text.replace("μ", "µ")


def norm_op(value) -> str:
    if value is None:
        return "="
    text = unicodedata.normalize("NFKC", str(value)).strip()
    return OPERATORS.get(text, text)


def norm_value(value):
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return str(value).strip()


def norm_field(name: str, value):
    if name.endswith("_unit"):
        return norm_unit(value)
    if name.endswith("_op"):
        return norm_op(value)
    if name.endswith("_value"):
        return norm_value(value)
    if name.endswith("_label"):
        return str(value).strip() if value is not None else ""
    return norm_text(value)


def pair_key(row: dict) -> tuple | None:
    parent = checks.canonical(row.get("parent_smiles"))
    analogue = checks.canonical(row.get("analogue_smiles"))
    if parent is None or analogue is None:
        return None
    return (str(row.get("case_id", "")).strip(), parent, analogue)


def score(gold: list[dict], pred: list[dict]) -> dict:
    gold_by_key: dict[tuple, dict] = {}
    for row in gold:
        key = pair_key(row)
        if key is None:
            raise SystemExit("a gold row has an unparsable structure: %s"
                             % row.get("pair_id"))
        gold_by_key[key] = row

    hits: list[str] = []
    field_errors: dict[str, list[str]] = {name: [] for name in FIELDS}
    aligned_but_wrong: list[dict] = []
    spurious: list[dict] = []
    unparsable_pred: list[dict] = []
    seen_keys: set[tuple] = set()
    duplicate_predictions = 0

    for row in pred:
        key = pair_key(row)
        if key is None:
            unparsable_pred.append(row)
            continue
        if key in seen_keys:
            duplicate_predictions += 1
            continue
        seen_keys.add(key)
        gold_row = gold_by_key.get(key)
        if gold_row is None:
            spurious.append(row)
            continue
        wrong = []
        for name in FIELDS:
            if norm_field(name, gold_row.get(name)) != norm_field(name, row.get(name)):
                wrong.append(name)
        if wrong:
            for name in wrong:
                field_errors[name].append(gold_row["pair_id"])
            aligned_but_wrong.append(dict(
                pair_id=gold_row["pair_id"],
                wrong_fields=wrong,
                gold={n: gold_row.get(n) for n in wrong},
                predicted={n: row.get(n) for n in wrong},
            ))
        else:
            hits.append(gold_row["pair_id"])

    missed = sorted(gold_row["pair_id"] for key, gold_row in gold_by_key.items()
                    if key not in seen_keys)

    n_pred_pairs = len(seen_keys) + len(unparsable_pred)
    precision = len(hits) / n_pred_pairs if n_pred_pairs else 0.0
    recall = len(hits) / len(gold_by_key) if gold_by_key else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    traps_hit: dict[str, list[str]] = {}
    for item in aligned_but_wrong:
        gold_row = next(g for g in gold if g["pair_id"] == item["pair_id"])
        for trap in gold_row.get("traps", []):
            traps_hit.setdefault(trap, []).append(item["pair_id"])
    for pair_id in missed:
        gold_row = next(g for g in gold if g["pair_id"] == pair_id)
        for trap in gold_row.get("traps", []):
            traps_hit.setdefault(trap, []).append(pair_id)

    return dict(
        gold_pairs=len(gold_by_key),
        predicted_pairs=n_pred_pairs,
        exact=len(hits),
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        missed=missed,
        spurious=len(spurious),
        unparsable=len(unparsable_pred),
        duplicate_predictions=duplicate_predictions,
        field_errors={name: sorted(ids) for name, ids in field_errors.items() if ids},
        aligned_but_wrong=aligned_but_wrong,
        traps_on_failed_pairs={k: sorted(set(v)) for k, v in sorted(traps_hit.items())},
    )


def report(result: dict, check_lines: dict[str, list[str]]) -> str:
    out = []
    out.append("gold pairs %d, predicted pairs %d, exact %d"
               % (result["gold_pairs"], result["predicted_pairs"], result["exact"]))
    out.append("precision %.3f  recall %.3f  F1 %.3f"
               % (result["precision"], result["recall"], result["f1"]))
    out.append("missed %d, spurious %d, unparsable %d, duplicate %d"
               % (len(result["missed"]), result["spurious"],
                  result["unparsable"], result["duplicate_predictions"]))
    if result["field_errors"]:
        out.append("")
        out.append("where it went wrong, by field:")
        for name, ids in sorted(result["field_errors"].items(),
                                key=lambda kv: (-len(kv[1]), kv[0])):
            out.append("  %-16s %2d  %s" % (name, len(ids), " ".join(ids)))
    if result["missed"]:
        out.append("")
        out.append("gold pairs with no prediction: " + " ".join(result["missed"]))
    if result["traps_on_failed_pairs"]:
        out.append("")
        out.append("traps carried by the pairs that failed:")
        for trap, ids in result["traps_on_failed_pairs"].items():
            out.append("  %-20s %s" % (trap, " ".join(ids)))
    out.append("")
    out.append("checks (reported, not scored):")
    for name, lines in check_lines.items():
        out.append("  %-6s %s" % (name, "clean" if not lines else "%d" % len(lines)))
        for line in lines:
            out.append("    " + line)
    return "\n".join(out)


def main() -> int:
    here = pathlib.Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True, help="JSONL of extracted pairs")
    ap.add_argument("--gold", default=str(here / "data" / "gold.jsonl"))
    ap.add_argument("--cases", default=str(here / "data" / "cases.jsonl"))
    ap.add_argument("--json", dest="json_out", default=None,
                    help="also write the full result as JSON here")
    args = ap.parse_args()

    gold = read_jsonl(pathlib.Path(args.gold))
    pred = read_jsonl(pathlib.Path(args.pred))
    expected_cases = [c["case_id"] for c in read_jsonl(pathlib.Path(args.cases))]

    result = score(gold, pred)
    check_lines = checks.run_all(pred, expected_cases)
    text = report(result, check_lines)
    print(text)

    if args.json_out:
        out_path = pathlib.Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(result)
        payload["checks"] = check_lines
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                            encoding="utf-8")
        print("\nwrote " + str(out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
