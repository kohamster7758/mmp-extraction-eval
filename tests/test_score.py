"""The scorer has to notice each kind of damage. These tests say so.

    python -m pytest tests -q

Each test takes one of the stand-in answers in data/fixtures and asserts what the
scorer should see in it. They are regression tests for the scorer, not results.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import score as scorer  # noqa: E402


def read(path: pathlib.Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


@pytest.fixture(scope="module")
def gold() -> list[dict]:
    return read(ROOT / "data" / "gold.jsonl")


def fixture(name: str) -> list[dict]:
    return read(ROOT / "data" / "fixtures" / name)


def test_gold_has_twentyfour_pairs(gold):
    assert len(gold) == 24
    assert len({row["pair_id"] for row in gold}) == 24


def test_perfect_scores_one(gold):
    result = scorer.score(gold, fixture("perfect.jsonl"))
    assert result["exact"] == 24
    assert result["f1"] == 1.0
    assert result["missed"] == []
    assert result["spurious"] == 0


def test_swapped_values_are_caught(gold):
    result = scorer.score(gold, fixture("values_swapped.jsonl"))
    assert result["exact"] == 22
    assert set(result["field_errors"]) == {"parent_value", "analogue_value"}


def test_dropped_unit_is_caught(gold):
    result = scorer.score(gold, fixture("unit_dropped.jsonl"))
    assert result["exact"] == 21
    assert len(result["field_errors"]["analogue_unit"]) == 3


def test_lost_inequality_is_caught(gold):
    result = scorer.score(gold, fixture("inequality_lost.jsonl"))
    assert result["exact"] == 21
    assert len(result["field_errors"]["analogue_op"]) == 3


def test_missing_pairs_cost_recall_not_precision(gold):
    """A run that stays silent must not buy precision with it."""
    result = scorer.score(gold, fixture("missing_pairs.jsonl"))
    assert result["precision"] == 1.0
    assert result["recall"] < 1.0
    assert len(result["missed"]) == 3


def test_flipped_stereocentre_breaks_the_pair(gold):
    """A different structure is a different pair, not a wrong field."""
    result = scorer.score(gold, fixture("stereo_flipped.jsonl"))
    assert len(result["missed"]) == 2
    assert result["spurious"] == 2
    assert result["exact"] == 22


def test_value_from_the_other_assay_is_caught(gold):
    result = scorer.score(gold, fixture("assay_crossed.jsonl"))
    assert result["exact"] == 20
    assert len(result["field_errors"]["analogue_value"]) == 4


def test_units_are_not_converted(gold):
    """2.4 µM and 2400 nM are different answers here, on purpose."""
    rows = fixture("perfect.jsonl")
    for row in rows:
        if row["analogue_unit"] == "µM":
            row["analogue_unit"] = "nM"
            row["analogue_value"] = row["analogue_value"] * 1000
    # Three analogues are printed in µM: both pairs of C07, whose table is in µM,
    # and C08-P1, the one row that leaves its column's unit behind.
    result = scorer.score(gold, rows)
    assert result["exact"] == 21
    assert len(result["field_errors"]["analogue_unit"]) == 3


def test_trailing_zeros_do_not_count_as_errors(gold):
    rows = fixture("perfect.jsonl")
    for row in rows:
        row["analogue_value"] = "%0.2f" % float(row["analogue_value"])
    result = scorer.score(gold, rows)
    assert result["exact"] == 24


def test_micro_sign_and_greek_mu_are_the_same_unit(gold):
    rows = fixture("perfect.jsonl")
    for row in rows:
        row["analogue_unit"] = row["analogue_unit"].replace("µ", "μ")
    result = scorer.score(gold, rows)
    assert result["exact"] == 24


def test_a_repeated_pair_is_not_counted_twice(gold):
    rows = fixture("perfect.jsonl")
    rows = rows + rows[:2]
    result = scorer.score(gold, rows)
    assert result["duplicate_predictions"] == 2
    assert result["exact"] == 24


def test_unparsable_structure_costs_precision(gold):
    rows = fixture("perfect.jsonl")
    rows[0]["analogue_smiles"] = "not_a_smiles"
    result = scorer.score(gold, rows)
    assert result["unparsable"] == 1
    assert result["precision"] < 1.0
    assert "C01-P1" in result["missed"]
