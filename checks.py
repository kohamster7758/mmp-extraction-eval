"""Structure checks, taken from extraction-gate and frozen here.

extraction-gate sits between an extraction and the file it writes and refuses the
write. This kit does not refuse anything: it scores. So the checks are copied in
rather than imported, and they are copied as they were at the commit named in
THIRD_PARTY_NOTICES.md. The kit's score never changes because that project moved.

What is taken, and from which check there:

    C5  duplicate structures   one structure must not sit under two labels
    C8  double bond geometry   a drawn double bond must be assigned E or Z
    C10 exact duplicates       the same measurement must not be stored twice
    C11 label identity         a label must not be two different molecules
    C12 completeness           nothing that should be there has gone missing

What is NOT taken, and why: C1 (destination) and C3/C7 (snapshot drift) belong to
a tool that writes files; C2 and C4 compare against a formula and CIP labels typed
from the source, which a model is not asked for here; C9 reaches the network.

These checks say nothing about whether a value is the right value. That is what
the gold comparison in score.py is for. A row can pass every check here and still
carry the wrong IC50 -- which is the failure extraction-gate's own README records.
"""

from __future__ import annotations

from rdkit import Chem
from rdkit import RDLogger

RDLogger.DisableLog("rdApp.*")

GEOMETRY_WORDS = ("alkene", "olefin", "ene")


def canonical(smiles: str | None) -> str | None:
    """Canonical SMILES with stereochemistry, or None when it does not parse."""
    if not smiles or not isinstance(smiles, str):
        return None
    mol = Chem.MolFromSmiles(smiles.strip())
    if mol is None:
        return None
    return Chem.MolToSmiles(mol)


def c5_duplicate_structures(rows: list[dict]) -> list[str]:
    """One canonical structure must not appear under two compound labels."""
    seen: dict[str, set[str]] = {}
    for row in rows:
        for side in ("parent", "analogue"):
            canon = canonical(row.get(side + "_smiles"))
            if canon is None:
                continue
            label = str(row.get(side + "_label", "")).strip()
            seen.setdefault(canon, set()).add(label)
    out = []
    for canon, labels in sorted(seen.items()):
        if len(labels) > 1:
            out.append("C5 one structure is reported under %d labels: %s"
                       % (len(labels), ", ".join(sorted(labels))))
    return out


def c8_double_bond_geometry(rows: list[dict]) -> list[str]:
    """A structure called an alkene must carry an assigned double-bond geometry."""
    out = []
    for row in rows:
        name = str(row.get("surrogate", "")).lower()
        if not any(word in name for word in GEOMETRY_WORDS):
            continue
        smiles = row.get("analogue_smiles")
        mol = Chem.MolFromSmiles(smiles.strip()) if isinstance(smiles, str) else None
        if mol is None:
            continue
        assigned = [b for b in mol.GetBonds()
                    if b.GetStereo() != Chem.BondStereo.STEREONONE]
        if not assigned:
            out.append("C8 %s: %s has no assigned double-bond geometry"
                       % (row.get("analogue_label", "?"), row.get("surrogate", "?")))
    return out


def _measurement_key(row: dict) -> tuple:
    return (
        str(row.get("case_id", "")),
        canonical(row.get("parent_smiles")),
        canonical(row.get("analogue_smiles")),
        str(row.get("target", "")),
        str(row.get("assay", "")),
        str(row.get("readout", "")),
        str(row.get("analogue_op", "")),
        row.get("analogue_value"),
        str(row.get("analogue_unit", "")),
    )


def c10_exact_duplicates(rows: list[dict]) -> list[str]:
    """The same measurement must not be stored more than once."""
    counts: dict[tuple, int] = {}
    for row in rows:
        key = _measurement_key(row)
        counts[key] = counts.get(key, 0) + 1
    return ["C10 the same measurement is stored %d times: case %s, analogue %s"
            % (n, key[0], key[2])
            for key, n in sorted(counts.items(), key=lambda kv: str(kv[0]))
            if n > 1]


def c11_label_identity(rows: list[dict]) -> list[str]:
    """A printed label must not be two different molecules inside one case."""
    seen: dict[tuple, set[str]] = {}
    for row in rows:
        for side in ("parent", "analogue"):
            canon = canonical(row.get(side + "_smiles"))
            if canon is None:
                continue
            key = (str(row.get("case_id", "")), str(row.get(side + "_label", "")).strip())
            seen.setdefault(key, set()).add(canon)
    out = []
    for (case_id, label), structures in sorted(seen.items()):
        if len(structures) > 1:
            out.append("C11 %s: label %s is %d different molecules"
                       % (case_id, label, len(structures)))
    return out


def c12_completeness(rows: list[dict], expected_cases: list[str]) -> list[str]:
    """Every case that was put in front of the model must come back."""
    present = {str(row.get("case_id", "")) for row in rows}
    return ["C12 case %s produced no row" % case_id
            for case_id in expected_cases if case_id not in present]


def unparsable(rows: list[dict]) -> list[str]:
    """SMILES that do not parse. extraction-gate refuses these; here they count."""
    out = []
    for n, row in enumerate(rows):
        for side in ("parent", "analogue"):
            smiles = row.get(side + "_smiles")
            if canonical(smiles) is None:
                out.append("row %d: %s_smiles does not parse: %r" % (n, side, smiles))
    return out


def run_all(rows: list[dict], expected_cases: list[str]) -> dict[str, list[str]]:
    """Every check, as a dict of check id to the lines it produced."""
    return {
        "parse": unparsable(rows),
        "C5": c5_duplicate_structures(rows),
        "C8": c8_double_bond_geometry(rows),
        "C10": c10_exact_duplicates(rows),
        "C11": c11_label_identity(rows),
        "C12": c12_completeness(rows, expected_cases),
    }
