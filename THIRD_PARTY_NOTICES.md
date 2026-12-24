# Third party notices

## extraction-gate

`checks.py` in this repository is a frozen copy of part of extraction-gate. It is a copy, not a dependency: a change in that project cannot move a score
taken here.

- Project: extraction-gate
- Source: https://github.com/kohamster7758/extraction-gate
- Commit copied from: `56cc37b6d421ed6f27ea0d097b043515b73a1ea9` (2026-10-28)
- Licence: MIT, Copyright (c) 2026 Takuya Kobayakawa

### What was taken

The checks named C5, C8, C10, C11 and C12 in that project's `gate.py`, and its
use of RDKit canonical SMILES as the identity of a structure.

### What was changed

- The checks return lines and refuse nothing. This kit scores; it does not stand
  between an extraction and a file.
- They read the pair-shaped records of this kit, `parent_*` and `analogue_*`, in
  place of that project's flat rows.
- C12 compares against the list of cases put in front of the model. The snapshot
  of a previous run is gone.
- C8 decides which rows need a geometry from the `surrogate` field. There is no
  `geometry_reported` column here.

### What was not taken

C1 and C3 and C7 belong to a tool that writes files and keeps a snapshot. C2 and
C4 compare a structure against a formula and CIP labels typed from the source,
which is not what a model is asked for here. C9 reaches the network.

## RDKit

Used as a dependency, not copied. BSD 3-clause licence.
https://www.rdkit.org/
