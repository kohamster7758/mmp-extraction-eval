"""Build the synthetic cases and the gold answers, and check them.

Everything this kit asks a model to read is written here. No measurement in it is
real, and no text is taken from a paper. Running the script rewrites
``cases.jsonl`` and ``gold.jsonl`` and refuses to write when a structure does not
parse, when two structures that should differ are the same, or when a gold row
points at a compound the case text does not print.

    python data/build_cases.py            # write the two files
    python data/build_cases.py --check    # check only, write nothing
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

from rdkit import Chem
from rdkit.Chem import rdMolDescriptors
from rdkit import RDLogger

RDLogger.DisableLog("rdApp.*")

HERE = pathlib.Path(__file__).resolve().parent

# --- the pieces the peptides are built from -------------------------------

# Side chain written as it attaches to the alpha carbon.
SIDE = {
    "Ala": "C",
    "Leu": "CC(C)C",
    "Val": "C(C)C",
    "Phe": "Cc1ccccc1",
    "Tyr": "Cc1ccc(O)cc1",
    "Trp": "Cc1c[nH]c2ccccc12",
    "Lys": "CCCCN",
    "Ser": "CO",
}

# What replaces the backbone amide between the two residues.
# The parent is the amide itself.
LINKER = {
    "amide": "C(=O)N",
    "thioamide": "C(=S)N",
    "(E)-alkene": "/C=C/",
    "(Z)-alkene": r"/C=C\'".replace("'", ""),
    "1,4-triazole": "c1cn(nn1)",
    "1,5-triazole": "c1cnnn1",
    "N-methyl amide": "C(=O)N(C)",
    "ester": "C(=O)O",
    "reduced amide": "CN",
    "ketomethylene": "C(=O)C",
    "(E)-fluoroalkene": "/C(F)=C/",
    "sulfonamide": "S(=O)(=O)N",
}

PRINTED_NAME = {
    "amide": "amide (parent)",
    "thioamide": "thioamide",
    "(E)-alkene": "(E)-alkene",
    "(Z)-alkene": "(Z)-alkene",
    "1,4-triazole": "1,4-triazole",
    "1,5-triazole": "1,5-triazole",
    "N-methyl amide": "N-methyl amide",
    "ester": "ester (depsi)",
    "reduced amide": "reduced amide",
    "ketomethylene": "ketomethylene",
    "(E)-fluoroalkene": "(E)-fluoroalkene",
    "sulfonamide": "sulfonamide",
}


def peptide(res1: str, res2: str, linker: str, epimer: bool = False) -> str:
    """Ac-res1-psi[linker]-res2-NH2, both centres (S) unless epimer is asked for."""
    c1 = "[C@H]" if epimer else "[C@@H]"
    return (
        "CC(=O)N" + c1 + "(" + SIDE[res1] + ")"
        + LINKER[linker]
        + "[C@@H](" + SIDE[res2] + ")C(N)=O"
    )


# --- the twelve cases -----------------------------------------------------
#
# Each case prints one parent and two backbone-modified analogues, so each case
# carries two matched pairs. ``traps`` names what the case does to make the
# reading harder; the names are repeated in the data card.

CASES = [
    dict(case_id="C01", res=("Ala", "Phe"), target="Kinase KX-1",
         assay="TR-FRET binding", readout="Kd", unit="nM",
         labels=("1", "1a", "1b"), surrogates=("thioamide", "(E)-alkene"),
         values=(("=", 12.0), ("=", 34.0), ("=", 410.0)),
         traps=["plain"]),

    dict(case_id="C02", res=("Leu", "Tyr"), target="Protease PR-2",
         assay="enzymatic inhibition", readout="IC50", unit="nM",
         labels=("2", "2a", "2b"), surrogates=("1,4-triazole", "1,5-triazole"),
         values=(("=", 85.0), ("=", 1200.0), (">", 10000.0)),
         traps=["inequality"]),

    dict(case_id="C03", res=("Val", "Trp"), target="Receptor RC-3",
         assay="radioligand binding", readout="Ki", unit="nM",
         labels=("3", "3a", "3b"), surrogates=("N-methyl amide", "ester"),
         values=(("=", 7.4), ("=", 22.0), ("=", 960.0)),
         traps=["near_label_decoy"]),

    dict(case_id="C04", res=("Ala", "Tyr"), target="Kinase KX-4",
         assay="enzymatic inhibition", readout="IC50", unit="nM",
         labels=("4", "4a", "4b"), surrogates=("reduced amide", "ketomethylene"),
         values=(("=", 150.0), ("=", 2.3), ("=", 1800.0)),
         traps=["unit_in_footnote"]),

    dict(case_id="C05", res=("Leu", "Phe"), target="Protease PR-5",
         assay="fluorescence polarisation", readout="IC50", unit="nM",
         labels=("5", "5a", "5b"), surrogates=("(Z)-alkene", "(E)-fluoroalkene"),
         values=(("=", 44.0), ("=", 390.0), ("=", 61.0)),
         traps=["geometry_in_text"]),

    dict(case_id="C06", res=("Ser", "Trp"), target="Receptor RC-6",
         assay="TR-FRET binding", readout="Kd", unit="nM",
         labels=("6", "6a", "6b"), surrogates=("thioamide", "sulfonamide"),
         values=(("=", 310.0), ("=", 170.0), (">", 10000.0)),
         traps=["second_assay", "inequality"]),

    dict(case_id="C07", res=("Val", "Lys"), target="Kinase KX-7",
         assay="enzymatic inhibition", readout="IC50", unit="µM",
         labels=("7", "7a", "7b"), surrogates=("(E)-alkene", "1,4-triazole"),
         values=(("=", 1.4), ("=", 0.26), ("=", 11.0)),
         traps=["micromolar_table"]),

    dict(case_id="C08", res=("Leu", "Trp"), target="Protease PR-8",
         assay="enzymatic inhibition", readout="Ki", unit="nM",
         labels=("8", "8a", "8b"), surrogates=("ester", "reduced amide"),
         values=(("=", 59.0), ("=", 2400.0), ("=", 88.0)),
         traps=["mixed_units"]),

    dict(case_id="C09", res=("Ala", "Trp"), target="Receptor RC-9",
         assay="radioligand binding", readout="Ki", unit="nM",
         labels=("9", "9a", "9b"), surrogates=("N-methyl amide", "(Z)-alkene"),
         values=(("=", 23.0), ("=", 19.0), ("=", 780.0)),
         traps=["epimer_decoy"]),

    dict(case_id="C10", res=("Ser", "Phe"), target="Kinase KX-10",
         assay="TR-FRET binding", readout="Kd", unit="nM",
         labels=("10", "10a", "10b"), surrogates=("ketomethylene", "1,5-triazole"),
         values=(("=", 96.0), ("=", 1500.0), ("=", 140.0)),
         traps=["prose_other_assay"]),

    dict(case_id="C11", res=("Val", "Tyr"), target="Protease PR-11",
         assay="fluorescence polarisation", readout="IC50", unit="nM",
         labels=("11", "11a", "11b"), surrogates=("sulfonamide", "(E)-fluoroalkene"),
         values=(("=", 205.0), (">", 10000.0), ("=", 330.0)),
         traps=["second_assay", "near_label_decoy"]),

    dict(case_id="C12", res=("Lys", "Phe"), target="Receptor RC-12",
         assay="radioligand binding", readout="Kd", unit="nM",
         labels=("12", "12a", "12b"), surrogates=("thioamide", "1,4-triazole"),
         values=(("=", 3.8), ("=", 5.1), ("=", 47.0)),
         traps=["unit_in_footnote", "epimer_decoy"]),
]


def fmt(op: str, value: float) -> str:
    """How the number is printed in the table."""
    text = ("%g" % value)
    if value >= 1000:
        text = "{:,.0f}".format(value)
    return text if op == "=" else op + " " + text


def case_text(case: dict) -> str:
    res1, res2 = case["res"]
    p_label, a_label, b_label = case["labels"]
    s_a, s_b = case["surrogates"]
    (p_op, p_val), (a_op, a_val), (b_op, b_val) = case["values"]
    traps = case["traps"]
    unit = case["unit"]

    head_unit = "" if "unit_in_footnote" in traps else " (%s)" % unit
    lines = []
    lines.append(
        "Backbone-modified analogues of the Ac-%s-%s-NH2 dipeptide were prepared, "
        "each differing from %s by one backbone amide." % (res1, res2, p_label)
    )
    lines.append("")
    lines.append("Table 2. %s against %s." % (case["readout"], case["target"]))
    lines.append("")
    lines.append("Compound   Backbone linkage        %s%s" % (case["readout"], head_unit))

    rows = [
        (p_label, PRINTED_NAME["amide"], p_op, p_val),
        (a_label, PRINTED_NAME[s_a], a_op, a_val),
        (b_label, PRINTED_NAME[s_b], b_op, b_val),
    ]
    for label, linkage, op, val in rows:
        shown = fmt(op, val)
        if "mixed_units" in traps and label == a_label:
            shown = "%s %s" % (fmt(op, val / 1000.0), "µM")
        lines.append("%-10s %-23s %s" % (label, linkage, shown))

    if "near_label_decoy" in traps:
        lines.append(
            "%-10s %-23s %s" % (p_label + "'", "amide, D-" + res1, fmt("=", 2600.0))
        )
    if "epimer_decoy" in traps:
        lines.append(
            "%-10s %-23s %s" % (a_label + "-epi", PRINTED_NAME[s_a] + ", D-" + res1,
                                fmt("=", 5100.0))
        )

    lines.append("")
    notes = ["All values are %s, mean of three runs." % case["assay"]]
    if "unit_in_footnote" in traps:
        notes.append("Values are in %s." % unit)
    if "mixed_units" in traps:
        notes.append("The entry for %s is reported in µM." % a_label)
    if "geometry_in_text" in traps:
        notes.append(
            "The alkene of %s is the Z isomer; the E isomer was not isolated." % a_label
        )
    if "near_label_decoy" in traps:
        notes.append(
            "%s' is the D-%s epimer of %s and is listed for comparison only."
            % (p_label, res1, p_label)
        )
    if "epimer_decoy" in traps:
        notes.append(
            "%s-epi carries D-%s and is not a backbone modification of %s."
            % (a_label, res1, p_label)
        )
    if "second_assay" in traps:
        notes.append("")
        notes.append(
            "Table 3. The same compounds in a cell-based assay (EC50, nM): "
            "%s, %s; %s, %s; %s, %s."
            % (p_label, fmt(p_op, p_val * 7), a_label, fmt(a_op, a_val * 7),
               b_label, fmt(b_op, b_val * 7))
        )
    if "prose_other_assay" in traps:
        notes.append(
            "In a separate cell-based assay %s gave an EC50 of %s nM."
            % (a_label, fmt("=", a_val * 9))
        )
    lines.append(" ".join(n for n in notes if n) if "second_assay" not in traps
                 and "prose_other_assay" not in traps else "\n".join(notes))
    return "\n".join(lines).rstrip() + "\n"


def gold_rows(case: dict) -> list[dict]:
    res1, res2 = case["res"]
    p_label, a_label, b_label = case["labels"]
    s_a, s_b = case["surrogates"]
    (p_op, p_val), (a_op, a_val), (b_op, b_val) = case["values"]
    parent_smiles = peptide(res1, res2, "amide")
    out = []
    for n, (label, surr, op, val) in enumerate(
        [(a_label, s_a, a_op, a_val), (b_label, s_b, b_op, b_val)], start=1
    ):
        # The gold records the unit the source prints, never a converted one.
        unit = case["unit"]
        if "mixed_units" in case["traps"] and label == a_label:
            val, unit = val / 1000.0, "µM"
        out.append(dict(
            case_id=case["case_id"],
            pair_id="%s-P%d" % (case["case_id"], n),
            target=case["target"],
            assay=case["assay"],
            readout=case["readout"],
            surrogate=surr,
            parent_label=p_label,
            parent_smiles=parent_smiles,
            parent_op=p_op,
            parent_value=p_val,
            parent_unit=case["unit"],
            analogue_label=label,
            analogue_smiles=peptide(res1, res2, surr),
            analogue_op=op,
            analogue_value=val,
            analogue_unit=unit,
            traps=list(case["traps"]),
        ))
    return out


# --- checks ---------------------------------------------------------------

def check(cases: list[dict], gold: list[dict]) -> list[str]:
    fails: list[str] = []

    by_smiles: dict[str, list[str]] = {}
    for row in gold:
        for side in ("parent", "analogue"):
            smi = row[side + "_smiles"]
            mol = Chem.MolFromSmiles(smi)
            if mol is None:
                fails.append("%s %s: %s does not parse: %s"
                             % (row["pair_id"], side, side, smi))
                continue
            canon = Chem.MolToSmiles(mol)
            by_smiles.setdefault(canon, []).append(
                "%s/%s/%s" % (row["pair_id"], side, row[side + "_label"]))

        p = Chem.MolFromSmiles(row["parent_smiles"])
        a = Chem.MolFromSmiles(row["analogue_smiles"])
        if p is not None and a is not None:
            if Chem.MolToSmiles(p) == Chem.MolToSmiles(a):
                fails.append("%s: parent and analogue are the same structure"
                             % row["pair_id"])
            if row["surrogate"] in ("(E)-alkene", "(Z)-alkene", "(E)-fluoroalkene"):
                geo = [b.GetStereo() for b in a.GetBonds()
                       if b.GetStereo() != Chem.BondStereo.STEREONONE]
                if not geo:
                    fails.append("%s: %s carries no assigned double-bond geometry"
                                 % (row["pair_id"], row["surrogate"]))

    # One canonical structure must not sit under two different compound labels.
    for canon, where in by_smiles.items():
        labels = {w.rsplit("/", 1)[1] for w in where}
        if len(labels) > 1:
            fails.append("one structure is printed under %d labels: %s"
                         % (len(labels), ", ".join(sorted(labels))))

    # Every gold label has to appear in the text of its own case.
    text_of = {c["case_id"]: c["text"] for c in cases}
    for row in gold:
        text = text_of.get(row["case_id"], "")
        for key in ("parent_label", "analogue_label"):
            if row[key] not in text:
                fails.append("%s: label %s is not printed in the case text"
                             % (row["pair_id"], row[key]))

    # The printed number has to be findable in the text.
    for row in gold:
        text = text_of.get(row["case_id"], "")
        for side in ("parent", "analogue"):
            shown = fmt(row[side + "_op"], row[side + "_value"])
            if shown not in text:
                fails.append("%s %s: value %s is not printed in the case text"
                             % (row["pair_id"], side, shown))

    if len(gold) != 2 * len(cases):
        fails.append("expected %d gold pairs, built %d" % (2 * len(cases), len(gold)))
    return fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="check only, write nothing")
    args = ap.parse_args()

    cases = []
    gold: list[dict] = []
    for spec in CASES:
        cases.append(dict(case_id=spec["case_id"], text=case_text(spec)))
        gold.extend(gold_rows(spec))

    fails = check(cases, gold)
    if fails:
        print("REFUSED (%d):" % len(fails))
        for f in fails:
            print("  " + f)
        return 1

    formulas = {}
    for row in gold:
        for side in ("parent", "analogue"):
            mol = Chem.MolFromSmiles(row[side + "_smiles"])
            formulas[Chem.MolToSmiles(mol)] = rdMolDescriptors.CalcMolFormula(mol)

    print("cases %d, pairs %d, distinct structures %d"
          % (len(cases), len(gold), len(formulas)))

    if args.check:
        return 0

    with (HERE / "cases.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for c in cases:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    with (HERE / "gold.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for row in gold:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("wrote cases.jsonl and gold.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
