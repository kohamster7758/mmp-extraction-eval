# Data card

## What this is

Twelve short excerpts written to look like the results section of a medicinal
chemistry report, and the answers to them. Each excerpt prints one parent
dipeptide and two analogues in which one backbone amide has been replaced, so
each carries two matched pairs: 24 pairs in all, over 36 distinct structures.

## Where it came from

**It was written for this kit.** No sentence, table or number in it was taken
from a paper. `data/build_cases.py` generates every case and every gold answer
from the lists at the top of that file, and refuses to write when a structure
does not parse, when two structures that should differ are the same, when a
double bond that should carry a geometry does not, or when a gold label or
number is not printed in its own case text.

## None of the measurements are real

The targets (`Kinase KX-1`, `Protease PR-2`, `Receptor RC-3` and the rest) do not
exist. The affinities are invented. Nothing here says anything about any
compound, and no result from this kit is evidence about chemistry.

## What a score here does not tell you

A score on these cases is a score on these cases. Real papers are longer, are
laid out worse, come as PDF, and carry conventions this kit does not reproduce.
**Whether a score here predicts anything about real literature has not been
measured.** Nor has the reverse: a model that drops a unit here might still hold
one on a real table, and nothing in this kit would show it. What a run shows is
that the unit was dropped on these twelve cases, with the reply on disk to read.

Twenty-four pairs is a small number. It is enough to show that a particular
extraction dropped a particular field, and the reply that dropped it is kept.
It is not enough to rank two models, to put a confidence interval on a score, or
to say that one trap is harder than another. A score here is a diagnostic for one
extraction path, not a leaderboard entry.

## The traps, and what each one is for

| trap | what the case does | what it is testing |
|---|---|---|
| `plain` | nothing extra | the baseline reading |
| `inequality` | one value printed as `> 10,000` | whether the operator survives |
| `near_label_decoy` | a row labelled `1'`, the D-epimer of the parent | whether a near-identical label is pulled in as a pair |
| `unit_in_footnote` | the column heading has no unit; a footnote gives it | whether the unit is found at all |
| `micromolar_table` | the whole table is in µM | whether the unit is read rather than assumed |
| `mixed_units` | one row in µM while the column says nM | whether the row's own unit beats the column's |
| `geometry_in_text` | the table says "alkene", the text says it is the Z isomer | whether the geometry is read out of prose |
| `second_assay` | the same compounds appear again in a second assay | whether both values come from one assay |
| `prose_other_assay` | prose quotes one compound's value from another assay | the same, in running text |
| `epimer_decoy` | a D-configured epimer listed for comparison | whether a non-pair is left out |

Each gold row carries the traps of its case in a `traps` field. The scorer reports
which traps were on the pairs that failed. That is not the same as saying the
trap caused the failure, and the report does not claim it is.

## Licence

MIT, the same as the code. The cases and the gold answers are original text.
