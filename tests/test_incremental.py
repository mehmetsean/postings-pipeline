import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from postings_pipeline import cli, generate, pipeline
from postings_pipeline.cache import Cache
from postings_pipeline.export import write_export
from postings_pipeline.extract import Extractor
from postings_pipeline.report import write_report
from replies import GOOD

REPLIES = Path(__file__).resolve().parents[1] / "data" / "replies.jsonl"
MODEL = "llama3.2:3b"
NAMES = ["NOTICE.txt", "bulk.ndjson", "postings.json", "report.json"]


class Same:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls = 0

    def complete(self, prompt: str) -> str:
        self.calls += 1
        return self.reply


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("data")
    generate.write_dataset(folder, generate.EVAL_SEED, generate.EVAL_SIZE)
    return folder


def run(source: Path, out: Path, *extra: str) -> int:
    return cli.main(["run", "--in", str(source), "--out", str(out), *extra])


def model_run(source: Path, out: Path, *extra: str) -> int:
    return run(source, out, "--extract", MODEL, "--replies", str(REPLIES), *extra)


def counters(text: str) -> dict[str, str]:
    found = {}
    for line in text.splitlines():
        key, _, value = line.partition(": ")
        found[key] = value
    return found


def read_files(out: Path) -> dict[str, bytes]:
    return {name: (out / name).read_bytes() for name in NAMES}


def test_regex_run_exports_and_lists_the_failures(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(data_dir, tmp_path, "--extract", "regex") == 0
    shown = counters(capsys.readouterr().out)
    assert shown["extractor"] == "regex"
    assert shown["model calls"] == "0"
    assert shown["cache hits"] == "0"
    assert shown["new since last run"] == "435"
    assert int(shown["exported"]) + int(shown["failed"]) == 435
    assert int(shown["exported"]) > 0
    assert int(shown["failed"]) > 0
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert len(report["failed"]) == int(shown["failed"])
    start = "remote_policy: None is not one of"
    assert all(row["reason"].startswith(start) for row in report["failed"])
    assert all(len(row["reason"]) <= 200 for row in report["failed"])
    rows = json.loads((tmp_path / "postings.json").read_text(encoding="utf-8"))
    assert len(rows) == int(shown["exported"])
    assert not (tmp_path / "cache.sqlite").exists()


def test_cold_then_warm_model_run_is_idempotent(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert model_run(data_dir, out) == 0
    cold = counters(capsys.readouterr().out)
    first = read_files(out)
    assert int(cold["model calls"]) >= 435
    assert cold["cache hits"] == "0"
    assert cold["new since last run"] == "435"
    assert model_run(data_dir, out) == 0
    warm = counters(capsys.readouterr().out)
    assert warm["model calls"] == "0"
    assert warm["cache hits"] == "435"
    assert warm["new since last run"] == "0"
    assert warm["unchanged since last run"] == "435"
    assert read_files(out) == first
    other = tmp_path / "other"
    assert model_run(data_dir, other, "--cache", str(out / "cache.sqlite")) == 0
    assert read_files(other) == first
    report = json.loads(first["report.json"])
    assert sorted(report) == ["counts", "failed"]
    assert b"model calls" not in first["report.json"]


def test_state_holds_the_sha256_of_each_exported_description(
    tmp_path: Path, data_dir: Path
) -> None:
    assert model_run(data_dir, tmp_path) == 0
    rows = json.loads((tmp_path / "postings.json").read_text(encoding="utf-8"))
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert state["version"] == 1
    want = {
        r["id"]: hashlib.sha256(r["description"].encode("utf-8")).hexdigest()
        for r in rows
    }
    assert len(want) == 435
    assert state["hashes"] == want


def test_a_changed_text_is_counted_and_asks_for_only_that_posting(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = json.loads((data_dir / "plan.json").read_text(encoding="utf-8"))
    copied = {e["original"] for e in plan["postings"] if e["original"]}
    ids = [
        e["id"]
        for e in plan["postings"]
        if e["case"] == "background" and e["id"] not in copied
    ]
    target, donor = ids[0], ids[1]
    lines = (data_dir / "postings.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    by_id = {r["id"]: r for r in rows}
    changed = tmp_path / "changed"
    changed.mkdir()
    for name in ["labels.jsonl", "plan.json"]:
        (changed / name).write_bytes((data_dir / name).read_bytes())
    by_id[target]["description"] = by_id[donor]["description"]
    text = "".join(json.dumps(r) + "\n" for r in rows)
    (changed / "postings.jsonl").write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    assert model_run(data_dir, out, "--state", str(tmp_path / "s.json")) == 0
    capsys.readouterr()
    assert model_run(changed, out, "--state", str(tmp_path / "s.json")) == 0
    shown = counters(capsys.readouterr().out)
    assert shown["changed since last run"] == "1"
    assert shown["unchanged since last run"] == "434"
    assert shown["model calls"] == "0"
    assert not (out / "state.json").exists()


def test_a_text_with_no_saved_reply_is_a_clean_error(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [
        json.loads(line)
        for line in (data_dir / "postings.jsonl").read_text("utf-8").splitlines()
    ]
    rows[0]["description"] = "Brand new text that no saved reply covers."
    changed = tmp_path / "changed"
    changed.mkdir()
    for name in ["labels.jsonl", "plan.json"]:
        (changed / name).write_bytes((data_dir / name).read_bytes())
    text = "".join(json.dumps(r) + "\n" for r in rows)
    (changed / "postings.jsonl").write_text(text, encoding="utf-8")
    assert model_run(changed, tmp_path / "out") == 1
    err = capsys.readouterr().err
    assert err.startswith(f"error: no saved reply for model {MODEL}, prompt ")
    assert not (tmp_path / "out" / "report.json").exists()
    assert not (tmp_path / "out" / "state.json").exists()


def test_a_corrupt_state_file_stops_the_run(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "state.json").write_text("{oops", encoding="utf-8")
    assert run(data_dir, out, "--extract", "regex") == 1
    assert capsys.readouterr().err == "error: state.json: not valid JSON\n"
    assert not (out / "report.json").exists()
    assert (out / "state.json").read_text(encoding="utf-8") == "{oops"


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--extract", MODEL], f"error: --extract {MODEL} needs --replies FILE\n"),
        (
            ["--extract", "nope", "--replies", str(REPLIES)],
            "error: replies.jsonl: no saved replies for model nope\n",
        ),
        (["--state", "x.json"], "error: --replies, --cache and --state need"),
    ],
)
def test_bad_options_are_clean_errors(
    tmp_path: Path,
    data_dir: Path,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
    message: str,
) -> None:
    assert run(data_dir, tmp_path / "out", *extra) == 1
    assert capsys.readouterr().err.startswith(message)


def kept(data: Any) -> tuple[list[dict[str, object]], date]:
    postings, _, plan = data
    return list(postings), date.fromisoformat(plan["as_of"])


def test_a_bad_reply_lands_in_the_report_with_its_reason(
    tmp_path: Path, eval_set: Any
) -> None:
    postings, day = kept(eval_set)
    broken = Extractor(Same("not json " + "x" * 400), "m", Cache(tmp_path / "c.db"))
    result = pipeline.run(postings, {}, day, extract=broken.extract)
    failed = result.report["failed"]
    assert isinstance(failed, list)
    assert len(failed) == 435
    assert result.records == []
    assert all(len(row["reason"]) <= 200 for row in failed)
    assert all(row["reason"].startswith("failed after 3 attempts") for row in failed)
    assert broken.model_calls == 3 * 435
    write_report(tmp_path, result.report)
    write_export(tmp_path, result.records)
    text = (tmp_path / "report.json").read_text(encoding="utf-8")
    assert text.count('"reason"') == 435


def test_a_failed_posting_is_not_asked_again(tmp_path: Path, eval_set: Any) -> None:
    postings, day = kept(eval_set)
    provider = Same("nope")
    one = Extractor(provider, "m", Cache(tmp_path / "c.db"))
    pipeline.run(postings, {}, day, extract=one.extract)
    assert provider.calls == one.model_calls == 3 * 435
    before = provider.calls
    two = Extractor(provider, "m", Cache(tmp_path / "c.db"))
    pipeline.run(postings, {}, day, extract=two.extract)
    assert provider.calls == before
    assert two.model_calls == 0
    assert two.cache_hits == 435


NEW = st.text("abcdefgh ", min_size=5, max_size=30)


@settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(st.sets(st.integers(0, 29), max_size=6), NEW)
def test_calls_equal_the_new_clean_texts(
    tmp_path_factory: pytest.TempPathFactory,
    eval_set: Any,
    picks: set[int],
    salt: str,
) -> None:
    postings, day = kept(eval_set)
    plan = eval_set[2]["postings"]
    copied = {e["original"] for e in plan if e["original"] is not None}
    free = [
        e["id"] for e in plan if e["case"] == "background" and e["id"] not in copied
    ]
    assert len(free) >= 30
    path = tmp_path_factory.mktemp("c") / "c.db"
    reply = json.dumps(GOOD)
    cold = Extractor(Same(reply), "m", Cache(path))
    first = pipeline.run(postings, {}, day, extract=cold.extract)
    changed = {free[i]: f"{salt} number {i}" for i in picks}
    edited = [
        {**p, "description": changed.get(str(p["id"]), p["description"])}
        for p in postings
    ]
    again = Extractor(Same(reply), "m", Cache(path))
    second = pipeline.run(edited, {}, day, extract=again.extract)
    old = {str(r["description"]) for r in first.records}
    new = {str(r["description"]) for r in second.records}
    assert again.model_calls == len(new - old) == len(picks)
    assert len(second.records) == len(first.records)
