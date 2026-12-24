"""Put the cases to a model, keep what comes back, and score it.

    python run.py --model claude-sonnet-5-5
    python run.py --pred runs/answers.jsonl --run-id reused-answers

The first form needs ANTHROPIC_API_KEY and the `anthropic` package. It sends one
case per request, writes the untouched reply of each to disk, parses the replies
into pairs, and scores them. The second form skips the model: it scores a JSONL
you already have and writes the same folder of records around it.

Both forms write results/<run-id>/ holding

    run.json      the model id, the settings, the digests, what each case did
    pred.jsonl    the pairs, as they were read out of the replies
    score.json    the full scoring result
    score.txt     the report as it was printed
    raw/<case>.txt   the reply, as it arrived, before any parsing (API form)

What the model returns is written down as it is. A missing case_id is not
filled in, a label is not tidied, a unit is not converted. The run records the
answer; score.py judges it. Anything repaired here would be a failure this kit
could no longer see.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import platform
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import checks  # noqa: E402
import score as scorer  # noqa: E402

VERSIONED_FILES = ["prompt.txt", "schema.json", "checks.py", "score.py", "run.py",
                   "data/cases.jsonl", "data/gold.jsonl"]

FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


# ---------------------------------------------------------------- bookkeeping

def digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def digests(root: pathlib.Path) -> dict[str, str]:
    out = {}
    for name in VERSIONED_FILES:
        path = root / name
        out[name] = digest(path) if path.exists() else "missing"
    return out


def read_jsonl(path: pathlib.Path) -> list[dict]:
    return scorer.read_jsonl(path)


def default_run_id(model: str) -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^A-Za-z0-9.-]+", "-", model).strip("-") or "run"
    return "%s_%s" % (stamp, slug)


# ------------------------------------------------------------------- parsing

def parse_reply(text: str) -> tuple[list[dict], str | None]:
    """Read a reply into a list of pair objects.

    Returns (rows, error). A fenced block is unwrapped, because a fence is a
    formatting habit rather than a wrong answer. Nothing else is repaired: a
    reply that is not a JSON array of objects comes back as an error, and the
    run records the case as having produced no rows.
    """
    stripped = text.strip()
    match = FENCE.match(stripped)
    if match:
        stripped = match.group(1).strip()
    if not stripped:
        return [], "empty reply"
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError as exc:
        return [], "reply is not JSON: %s" % exc
    if isinstance(data, dict):
        return [], "reply is a JSON object, not an array"
    if not isinstance(data, list):
        return [], "reply is JSON but not an array"
    for item in data:
        if not isinstance(item, dict):
            return [], "the array holds something that is not an object"
    return data, None


# -------------------------------------------------------------- the API path

def build_client():
    try:
        import anthropic
    except ImportError:
        raise SystemExit(
            "run.py --model needs the anthropic package:\n"
            "    python -m pip install -r requirements.lock")
    try:
        client = anthropic.Anthropic()
    except Exception as exc:                              # noqa: BLE001
        raise SystemExit(
            "the client could not be built, so no case was sent: %r\n"
            "ANTHROPIC_API_KEY is the usual reason." % exc)
    return client, getattr(anthropic, "__version__", "unknown")


def reply_text(message) -> str:
    """The text of a reply, with the blocks joined in the order they arrived."""
    parts = []
    for block in getattr(message, "content", []) or []:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    return "".join(parts)


def ask_model(client, model: str, prompt: str, max_tokens: int,
              effort: str | None):
    """One case, one request.

    There is no temperature here. Sampling parameters were taken out of the
    Messages API, and a request that sends one is refused, so a run cannot be
    pinned by setting temperature to zero. What is left is the effort level,
    which is recorded in run.json and left at the model's own default unless
    --effort says otherwise.
    """
    kwargs = dict(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    if effort:
        kwargs["output_config"] = {"effort": effort}
    return client.messages.create(**kwargs)


# ------------------------------------------------------------------ the run

def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", help="model id to send the cases to")
    ap.add_argument("--pred", help="score this JSONL instead of calling a model")
    ap.add_argument("--run-id", dest="run_id", default=None)
    ap.add_argument("--results", default=str(HERE / "results"))
    ap.add_argument("--cases", default=str(HERE / "data" / "cases.jsonl"))
    ap.add_argument("--gold", default=str(HERE / "data" / "gold.jsonl"))
    ap.add_argument("--prompt", default=str(HERE / "prompt.txt"))
    ap.add_argument("--max-tokens", dest="max_tokens", type=int, default=8000)
    ap.add_argument("--effort", default=None,
                    choices=["low", "medium", "high", "xhigh", "max"],
                    help="thinking effort. Left out, the model's own default")
    ap.add_argument("--limit", type=int, default=None,
                    help="send only the first N cases. The score is then over "
                         "all gold pairs anyway, so it will read as low recall")
    args = ap.parse_args(argv)

    if bool(args.model) == bool(args.pred):
        ap.error("give either --model or --pred, not both and not neither")

    cases = read_jsonl(pathlib.Path(args.cases))
    gold = read_jsonl(pathlib.Path(args.gold))
    if args.limit is not None:
        cases = cases[:args.limit]

    # The client is built before anything is written, so a missing key leaves no
    # half-made run folder behind.
    client, sdk_version = build_client() if args.model else (None, None)

    run_id = args.run_id or default_run_id(args.model or "offline")
    out_dir = pathlib.Path(args.results) / run_id
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SystemExit("%s already holds a run. Pass a different --run-id."
                         % out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = dict(
        run_id=run_id,
        started=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        source="model" if args.model else "pred-file",
        model=args.model,
        settings=dict(max_tokens=args.max_tokens, effort=args.effort,
                      limit=args.limit) if args.model else None,
        pred_file=args.pred,
        # what was put to the model. Nothing is sent on the --pred path, so the
        # field is empty there rather than filled with a list that did not travel.
        cases_sent=[c["case_id"] for c in cases] if args.model else None,
        python=platform.python_version(),
        platform=platform.platform(),
        digests=digests(HERE),
        cases=[],
    )

    if args.model:
        template = pathlib.Path(args.prompt).read_text(encoding="utf-8")
        manifest["anthropic_sdk"] = sdk_version
        raw_dir = out_dir / "raw"
        raw_dir.mkdir(exist_ok=True)
        pred: list[dict] = []
        for case in cases:
            case_id = case["case_id"]
            prompt = template.replace("{case_id}", case_id).replace("{text}", case["text"])
            record = dict(case_id=case_id)
            try:
                message = ask_model(client, args.model, prompt,
                                    args.max_tokens, args.effort)
            except Exception as exc:                      # noqa: BLE001
                record.update(status="call failed", error=repr(exc), rows=0)
                manifest["cases"].append(record)
                print("%s  call failed: %r" % (case_id, exc))
                continue
            text = reply_text(message)
            (raw_dir / ("%s.txt" % case_id)).write_text(text, encoding="utf-8")
            rows, error = parse_reply(text)
            usage = getattr(message, "usage", None)
            record.update(
                status="ok" if error is None else "unreadable reply",
                error=error,
                rows=len(rows),
                stop_reason=getattr(message, "stop_reason", None),
                input_tokens=getattr(usage, "input_tokens", None),
                output_tokens=getattr(usage, "output_tokens", None),
            )
            manifest["cases"].append(record)
            pred.extend(rows)
            print("%s  %s, %d rows" % (case_id, record["status"], len(rows)))
    else:
        pred = read_jsonl(pathlib.Path(args.pred))
        by_case: dict[str, int] = {}
        for row in pred:
            by_case[str(row.get("case_id", ""))] = by_case.get(
                str(row.get("case_id", "")), 0) + 1
        manifest["cases"] = [dict(case_id=c["case_id"], status="from file",
                                 rows=by_case.get(c["case_id"], 0))
                             for c in cases]

    pred_path = out_dir / "pred.jsonl"
    with pred_path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in pred:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    result = scorer.score(gold, pred)
    check_lines = checks.run_all(pred, [c["case_id"] for c in read_jsonl(
        pathlib.Path(args.cases))])
    text = scorer.report(result, check_lines)
    print("")
    print(text)

    (out_dir / "score.txt").write_text(text + "\n", encoding="utf-8")
    payload = dict(result)
    payload["checks"] = check_lines
    (out_dir / "score.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    manifest["finished"] = datetime.datetime.now().astimezone().isoformat(
        timespec="seconds")
    manifest["headline"] = dict(gold_pairs=result["gold_pairs"],
                                predicted_pairs=result["predicted_pairs"],
                                exact=result["exact"],
                                precision=result["precision"],
                                recall=result["recall"],
                                f1=result["f1"])
    (out_dir / "run.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\nwrote " + str(out_dir))
    return 0


if __name__ == "__main__":
    sys.exit(run())
