# mmp-extraction-eval

A model reads a results table and writes down what it says. This measures whether
the numbers it writes down are still attached to the right compound, the right
assay, the right unit and the right inequality sign.

It is built around one failure. A structure can be rebuilt perfectly and still
carry someone else's IC50, and nothing in the pipeline will raise an error. The
checks that catch broken structures do not catch that, and say so: the README of
extraction-gate, which this kit borrows its structure checks from, puts it as
`A correct structure carrying the wrong IC50 passes`. So this kit does not check
the answer against itself. It checks it against a gold answer.

## What it measures, and what it does not

**Measures:** whether a language model, given a short results section, returns the
matched pairs it contains with the compound, the target, the assay, the readout,
the operator, the number and the unit intact.

**Does not measure:** anything about co-folding or structure prediction, and
anything about whether a modified peptide is actually more potent. No measurement
in the cases is real. See `DATA_CARD.md`.

## Run it

```bash
python -m pip install -r requirements.lock

# score an answer without calling anything. No API key, about a minute.
python score.py --pred data/fixtures/perfect.jsonl

# put the 12 cases to a model and score what comes back. Needs ANTHROPIC_API_KEY.
python run.py --model <model-id>
python run.py --model <model-id> --effort high

# score an answer you already have. No API key needed.
python run.py --pred my_answers.jsonl --run-id my-answers

# the regression tests
python -m pytest tests -q
```

One command covers the whole path: the cases go out, the replies come back, the
pairs are scored. There is no data to apply for and no gold answer to write. The
answers you bring to `--pred` are read in the format `schema.json` sets out.

**No model has been put to these cases yet.** The `--model` path is covered by
the tests with a stand-in client, so what it does with a fenced, truncated or
unreadable reply is pinned down, but it has not made a real request. Whether a
current model falls into any of the traps in `DATA_CARD.md` is not known, and
nothing here claims it does. When runs are made, the replies as they arrived go
into `results/recorded/<run-id>/raw/`, and the score beside them can then be
checked with `--pred` by anyone, with no API key.

## What a run leaves behind

Every run writes `results/<run-id>/`, and refuses to start on top of one that is
already there.

| | |
|---|---|
| `run.json` | the model id, the settings, which cases went out, what each reply did, and a digest of every file the score depended on |
| `raw/<case>.txt` | the reply, as it arrived. The fence and the prose are kept |
| `pred.jsonl` | the pairs read out of those replies |
| `score.json` / `score.txt` | the full result, and the report as printed |

Two things are reproducible and one is not. Scoring a saved answer is exact:
anyone can take the replies a run left behind and get the same numbers from
`--pred`, with no API key. Putting the cases to a model again is not: with
`anthropic` 2.24.0 the request carries no sampling parameter, so there is no
temperature to pin to zero, and two runs of the same model on the same cases can
differ. `run.json` carries the effort level and the SDK version, so what differed
is at least visible. Quote a score with the run id beside it.

Twenty-four pairs is a small number. A run here can show that a field was
dropped, and hand you the reply that dropped it. It cannot rank two models or
put an interval on a score. See `DATA_CARD.md`.

**A reply is written down as it is.** A missing `case_id` is not filled in, a
label is not tidied, a unit is not converted. A reply that is not a JSON array is
recorded as unreadable and the case contributes no rows, which costs recall. A
call that fails is recorded and the run carries on to the next case. Repairing any
of this here would hide the failure the kit exists to find.

## What comes out

This is the report for `data/fixtures/assay_crossed.jsonl`, one of the stand-in
answers the tests are built on, not a model's score. It stands here to show what
the breakdown looks like when something has gone wrong in one field only.

```
gold pairs 24, predicted pairs 24, exact 20
precision 0.833  recall 0.833  F1 0.833
missed 0, spurious 0, unparsable 0, duplicate 0

where it went wrong, by field:
  analogue_value    4  C06-P1 C06-P2 C11-P1 C11-P2

traps carried by the pairs that failed:
  second_assay         C06-P1 C06-P2 C11-P1 C11-P2
```

The headline is F1 over pairs that are right in every field. Under it is the
breakdown that says what actually went wrong, which is the part worth reading.

## How a pair is matched

A predicted pair is lined up with a gold pair by the canonical SMILES of both of
its structures, inside the same case. That is all the structures are used for.
Every other field is then compared one by one, and the pair counts only when all
of them agree.

So a flipped stereocentre is not a wrong field. It is a different molecule, and
the pair it belonged to goes down as missed while the new one goes down as
spurious. That is the honest reading: the model did not get that pair slightly
wrong, it reported a different pair.

## Two rules that are deliberate

**The score is taken against every gold pair, before anything is filtered.** A run
that drops the rows it was unsure of loses recall and cannot buy precision with
silence. The structure checks in `checks.py` are printed beside the score and
never decide it.

**Units are compared as printed.** 2.4 µM and 2400 nM are different answers here.
The question is whether the unit survived the extraction, not whether the
extractor can divide by a thousand. For the same reason `<` and `<=` are
different operators, while `1.0` and `1.00` are the same number, and the micro
sign and a Greek mu are the same unit.

## Files

| | |
|---|---|
| `data/build_cases.py` | writes the cases and the gold answers, and refuses when they do not check out |
| `data/cases.jsonl` | 12 synthetic report excerpts |
| `data/gold.jsonl` | 24 gold pairs. The scorer reads this; the model never sees it |
| `data/fixtures/` | stand-in answers, each damaged in one way, for testing the scorer |
| `run.py` | sends the cases, keeps the replies, scores them, writes the run records |
| `prompt.txt` | the instruction given to every model |
| `schema.json` | the shape of one extracted pair |
| `checks.py` | structure checks, frozen from extraction-gate. See `THIRD_PARTY_NOTICES.md` |
| `score.py` | matching, F1, the field breakdown |
| `tests/` | the scorer has to notice each kind of damage |
| `DATA_CARD.md` | where the cases came from, the traps, and the limits |

## Rebuilding the data

```bash
python data/build_cases.py --check    # check only
python data/build_cases.py            # rewrite cases.jsonl and gold.jsonl
python data/fixtures/build_fixtures.py
```

## Licence

MIT. `checks.py` is a frozen copy of part of extraction-gate, also MIT; the
commit it was taken from and the changes made to it are in
`THIRD_PARTY_NOTICES.md`.
