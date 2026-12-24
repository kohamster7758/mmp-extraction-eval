"""run.py has to write down what came back, and not improve it.

    python -m pytest tests -q

No test here reaches the network. The API path is driven with a stand-in client
that returns replies chosen by the test, which is the only way to check what the
run does with a reply that is fenced, empty, truncated or malformed.
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import run as runner  # noqa: E402


def read(path: pathlib.Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


# ------------------------------------------------------------------ parsing

def test_a_bare_array_is_read():
    rows, error = runner.parse_reply('[{"case_id": "C01"}]')
    assert error is None
    assert rows == [{"case_id": "C01"}]


def test_a_fenced_array_is_read():
    rows, error = runner.parse_reply('```json\n[{"case_id": "C01"}]\n```')
    assert error is None
    assert rows == [{"case_id": "C01"}]


def test_an_empty_array_is_an_answer_not_an_error():
    rows, error = runner.parse_reply("[]")
    assert error is None
    assert rows == []


def test_prose_around_the_array_is_not_rescued():
    rows, error = runner.parse_reply('Here are the pairs:\n[{"case_id": "C01"}]')
    assert rows == []
    assert error is not None


def test_a_truncated_reply_is_an_error_not_a_partial_answer():
    rows, error = runner.parse_reply('[{"case_id": "C01", "target": "Kinase')
    assert rows == []
    assert "not JSON" in error


def test_an_object_is_not_taken_as_one_pair():
    rows, error = runner.parse_reply('{"case_id": "C01"}')
    assert rows == []
    assert "not an array" in error


def test_an_empty_reply_is_an_error():
    rows, error = runner.parse_reply("   ")
    assert rows == []
    assert error == "empty reply"


# ------------------------------------------------------------- offline path

def test_scoring_a_saved_answer_writes_the_records(tmp_path):
    code = runner.run(["--pred", str(ROOT / "data" / "fixtures" / "perfect.jsonl"),
                       "--run-id", "offline", "--results", str(tmp_path)])
    assert code == 0
    out = tmp_path / "offline"
    for name in ("run.json", "pred.jsonl", "score.json", "score.txt"):
        assert (out / name).exists(), name
    manifest = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert manifest["source"] == "pred-file"
    assert manifest["model"] is None
    assert manifest["headline"]["f1"] == 1.0
    assert len(manifest["digests"]) == len(runner.VERSIONED_FILES)
    assert "missing" not in manifest["digests"].values()
    assert len(read(out / "pred.jsonl")) == 24


def test_a_second_run_does_not_overwrite_the_first(tmp_path):
    argv = ["--pred", str(ROOT / "data" / "fixtures" / "perfect.jsonl"),
            "--run-id", "twice", "--results", str(tmp_path)]
    assert runner.run(argv) == 0
    with pytest.raises(SystemExit):
        runner.run(argv)


def test_model_and_pred_together_are_refused(tmp_path):
    with pytest.raises(SystemExit):
        runner.run(["--model", "x", "--pred", "y", "--results", str(tmp_path)])


# ----------------------------------------------------------------- API path

class FakeBlock:
    type = "text"

    def __init__(self, text: str) -> None:
        self.text = text


class FakeUsage:
    input_tokens = 1200
    output_tokens = 340


class FakeMessage:
    stop_reason = "end_turn"
    usage = FakeUsage()

    def __init__(self, text: str) -> None:
        self.content = [FakeBlock(text)]


@pytest.fixture
def fake_model(monkeypatch):
    """Answer every case with the gold pairs of that case, as a fenced array."""
    gold = read(ROOT / "data" / "gold.jsonl")
    sent: list[str] = []

    def ask(client, model, prompt, max_tokens, effort):
        case_id = prompt.rsplit("case_id: ", 1)[1].split("\n", 1)[0].strip()
        sent.append(case_id)
        rows = [{k: v for k, v in row.items() if k not in ("pair_id", "traps")}
                for row in gold if row["case_id"] == case_id]
        return FakeMessage("```json\n" + json.dumps(rows) + "\n```")

    monkeypatch.setattr(runner, "build_client", lambda: (object(), "0.0.0-fake"))
    monkeypatch.setattr(runner, "ask_model", ask)
    return sent


def test_the_api_path_keeps_the_reply_and_scores_it(tmp_path, fake_model):
    code = runner.run(["--model", "fake-model", "--run-id", "api",
                      "--results", str(tmp_path)])
    assert code == 0
    out = tmp_path / "api"
    assert fake_model == ["C%02d" % n for n in range(1, 13)]
    # the reply is on disk exactly as it arrived, fence and all
    raw = (out / "raw" / "C01.txt").read_text(encoding="utf-8")
    assert raw.startswith("```json")
    manifest = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert manifest["model"] == "fake-model"
    assert manifest["anthropic_sdk"] == "0.0.0-fake"
    assert manifest["settings"]["effort"] is None
    assert all(c["status"] == "ok" for c in manifest["cases"])
    assert sum(c["rows"] for c in manifest["cases"]) == 24
    assert manifest["cases"][0]["output_tokens"] == 340
    assert manifest["headline"]["f1"] == 1.0


def test_an_unreadable_reply_costs_recall_and_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "build_client", lambda: (object(), "0.0.0-fake"))
    monkeypatch.setattr(runner, "ask_model",
                        lambda *a, **k: FakeMessage("I could not find any pairs."))
    assert runner.run(["--model", "fake-model", "--run-id", "broken",
                       "--results", str(tmp_path)]) == 0
    out = tmp_path / "broken"
    manifest = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert all(c["status"] == "unreadable reply" for c in manifest["cases"])
    assert manifest["headline"]["recall"] == 0.0
    assert read(out / "pred.jsonl") == []


def test_a_failed_call_does_not_stop_the_run(tmp_path, monkeypatch):
    calls = {"n": 0}

    def ask(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("overloaded")
        return FakeMessage("[]")

    monkeypatch.setattr(runner, "build_client", lambda: (object(), "0.0.0-fake"))
    monkeypatch.setattr(runner, "ask_model", ask)
    assert runner.run(["--model", "fake-model", "--run-id", "flaky",
                       "--results", str(tmp_path)]) == 0
    manifest = json.loads((tmp_path / "flaky" / "run.json").read_text(encoding="utf-8"))
    assert manifest["cases"][0]["status"] == "call failed"
    assert "overloaded" in manifest["cases"][0]["error"]
    assert len(manifest["cases"]) == 12
    assert not (tmp_path / "flaky" / "raw" / "C01.txt").exists()


def test_no_client_means_no_run_folder(tmp_path, monkeypatch):
    def refuse():
        raise SystemExit("no key")

    monkeypatch.setattr(runner, "build_client", refuse)
    with pytest.raises(SystemExit):
        runner.run(["--model", "fake-model", "--run-id", "keyless",
                    "--results", str(tmp_path)])
    assert not (tmp_path / "keyless").exists()


def test_limit_sends_fewer_cases_and_the_score_still_counts_all_gold(
        tmp_path, fake_model):
    assert runner.run(["--model", "fake-model", "--run-id", "part",
                       "--results", str(tmp_path), "--limit", "3"]) == 0
    manifest = json.loads((tmp_path / "part" / "run.json").read_text(encoding="utf-8"))
    assert manifest["cases_sent"] == ["C01", "C02", "C03"]
    assert manifest["headline"]["gold_pairs"] == 24
    assert manifest["headline"]["exact"] == 6
    assert manifest["headline"]["precision"] == 1.0
    assert manifest["headline"]["recall"] == 0.25


def test_the_request_carries_effort_and_no_sampling_parameter(tmp_path, monkeypatch):
    """Sampling parameters are gone from the Messages API and a request that
    sends one is refused. This test fails if temperature comes back."""
    seen: dict = {}

    class Recorder:
        class messages:
            @staticmethod
            def create(**kwargs):
                seen.update(kwargs)
                return FakeMessage("[]")

    monkeypatch.setattr(runner, "build_client", lambda: (Recorder(), "0.0.0-fake"))
    assert runner.run(["--model", "fake-model", "--run-id", "effort",
                       "--results", str(tmp_path), "--limit", "1",
                       "--effort", "high"]) == 0
    assert seen["output_config"] == {"effort": "high"}
    assert "temperature" not in seen and "top_p" not in seen and "top_k" not in seen
    assert seen["model"] == "fake-model"
    assert seen["messages"][0]["role"] == "user"
