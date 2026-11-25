import hashlib
import json
import re
import sqlite3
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
from postings_pipeline.load import LoadError
from postings_pipeline.outcome import done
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
    assert shown["new since last run"] == shown["exported"]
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
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert sorted(state["hashes"]) == sorted(r["id"] for r in rows)


def test_a_failed_posting_is_not_counted_as_unchanged(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(data_dir, tmp_path, "--extract", "regex") == 0
    first = counters(capsys.readouterr().out)
    assert run(data_dir, tmp_path, "--extract", "regex") == 0
    second = counters(capsys.readouterr().out)
    assert second["unchanged since last run"] == first["exported"]
    assert second["new since last run"] == "0"
    assert int(second["unchanged since last run"]) + int(first["failed"]) == 435
    assert second["changed since last run"] == "0"
    assert second["removed since last run"] == "0"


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
        (
            ["--extract", "regex", "--replies", str(REPLIES)],
            "error: --replies and --cache need a model name\n",
        ),
        (
            ["--extract", "regex", "--cache", "c.sqlite"],
            "error: --replies and --cache need a model name\n",
        ),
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


def drop_posting(data_dir: Path, folder: Path, ident: str) -> None:
    folder.mkdir()
    for name in ["labels.jsonl", "plan.json"]:
        (folder / name).write_bytes((data_dir / name).read_bytes())
    lines = (data_dir / "postings.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    text = "".join(json.dumps(r) + "\n" for r in rows if r["id"] != ident)
    (folder / "postings.jsonl").write_text(text, encoding="utf-8")


def test_a_removed_posting_is_counted_once(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = json.loads((data_dir / "plan.json").read_text(encoding="utf-8"))
    copied = {e["original"] for e in plan["postings"] if e["original"]}
    ids = [
        e["id"]
        for e in plan["postings"]
        if e["case"] == "background" and e["id"] not in copied
    ]
    smaller = tmp_path / "smaller"
    drop_posting(data_dir, smaller, ids[0])
    out = tmp_path / "out"
    assert model_run(data_dir, out) == 0
    capsys.readouterr()
    assert model_run(smaller, out) == 0
    shown = counters(capsys.readouterr().out)
    assert shown["removed since last run"] == "1"
    assert shown["new since last run"] == "0"
    assert shown["changed since last run"] == "0"
    assert shown["unchanged since last run"] == "434"
    assert shown["model calls"] == "0"
    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    assert ids[0] not in state["hashes"]
    assert len(state["hashes"]) == 434


def test_a_corrupt_cache_file_is_a_clean_error(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    cache = tmp_path / "bad.sqlite"
    cache.write_bytes(b"this is not a database " * 50)
    assert model_run(data_dir, out, "--cache", str(cache)) == 1
    assert capsys.readouterr().err == "error: bad.sqlite: not a usable cache file\n"
    assert not (out / "report.json").exists()
    assert not (out / "state.json").exists()


def test_a_cache_that_is_a_folder_is_a_clean_error(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    folder = tmp_path / "folder"
    folder.mkdir()
    assert model_run(data_dir, out, "--cache", str(folder)) == 1
    assert capsys.readouterr().err == "error: --cache must be a file path\n"
    assert not (out / "report.json").exists()


def test_a_cache_with_a_bad_table_is_a_clean_error(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = tmp_path / "odd.sqlite"
    db = sqlite3.connect(str(cache))
    db.execute("CREATE TABLE outcomes (other TEXT)")
    db.commit()
    db.close()
    assert model_run(data_dir, tmp_path / "out", "--cache", str(cache)) == 1
    assert capsys.readouterr().err == "error: odd.sqlite: not a usable cache file\n"


def test_a_cache_object_on_a_folder_path_is_a_clean_error(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    with pytest.raises(LoadError, match=re.escape("folder: not a usable cache file")):
        Cache(folder).put("k", done(GOOD))
    with pytest.raises(LoadError, match=re.escape("folder: not a usable cache file")):
        Cache(folder).get("k")


def test_a_failed_run_leaves_no_cache_file(tmp_path: Path, data_dir: Path) -> None:
    rows = [
        json.loads(line)
        for line in (data_dir / "postings.jsonl").read_text("utf-8").splitlines()
    ]
    for number, row in enumerate(rows):
        row["description"] = f"Brand new text {number} with no saved reply."
    changed = tmp_path / "changed"
    changed.mkdir()
    for name in ["labels.jsonl", "plan.json"]:
        (changed / name).write_bytes((data_dir / name).read_bytes())
    text = "".join(json.dumps(r) + "\n" for r in rows)
    (changed / "postings.jsonl").write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    assert model_run(changed, out) == 1
    assert not (out / "cache.sqlite").exists()
    assert not out.exists()


def test_a_state_that_is_a_folder_leaves_no_half_run(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    folder = tmp_path / "state-folder"
    folder.mkdir()
    assert model_run(data_dir, out, "--state", str(folder)) == 1
    assert capsys.readouterr().err == "error: --state must be a file path\n"
    assert not out.exists()


def test_a_write_error_is_a_clean_error(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "bulk.ndjson").mkdir()
    assert run(data_dir, out, "--extract", "regex") == 1
    err = capsys.readouterr().err
    assert err.startswith("error: cannot write the output: ")
    assert err.count("\n") == 1


def test_a_state_path_that_cannot_be_made_is_a_clean_error(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    state = blocker / "state.json"
    assert (
        run(data_dir, tmp_path / "out", "--extract", "regex", "--state", str(state))
        == 1
    )
    assert capsys.readouterr().err == "error: --state must be a file path\n"


def test_state_and_cache_must_be_different_files(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    both = str(tmp_path / "same.json")
    assert model_run(data_dir, tmp_path / "out", "--state", both, "--cache", both) == 1
    err = capsys.readouterr().err
    assert err == "error: --state and --cache must be different files\n"
    link = tmp_path / "link.json"
    link.symlink_to(tmp_path / "same.json")
    assert (
        model_run(data_dir, tmp_path / "out", "--state", both, "--cache", str(link))
        == 1
    )
    assert capsys.readouterr().err == err


@pytest.mark.parametrize("flag", ["--state", "--cache"])
def test_state_and_cache_must_be_outside_the_input(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    inside = source / "deep" / "x.bin"
    assert model_run(source, tmp_path / "out", flag, str(inside)) == 1
    assert capsys.readouterr().err == f"error: {flag} must be outside --in\n"
    assert not inside.exists()
    assert not inside.parent.exists()


@pytest.mark.parametrize("flag", ["--state", "--cache"])
@pytest.mark.parametrize("name", NAMES[1:] + ["NOTICE.txt"])
def test_state_and_cache_must_not_overwrite_an_export_file(
    tmp_path: Path,
    data_dir: Path,
    capsys: pytest.CaptureFixture[str],
    flag: str,
    name: str,
) -> None:
    out = tmp_path / "out"
    assert model_run(data_dir, out, flag, str(out / name)) == 1
    want = f"error: {flag} must not be an export or report file of --out\n"
    assert capsys.readouterr().err == want
    assert not out.exists()
