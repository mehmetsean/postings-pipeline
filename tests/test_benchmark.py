import importlib.util
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from postings_pipeline.dedup import link_groups
from postings_pipeline.normalize import normalize

PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "run.py"
spec = importlib.util.spec_from_file_location("bench_run", PATH)
assert spec is not None and spec.loader is not None
bench = importlib.util.module_from_spec(spec)
sys.modules["bench_run"] = bench
spec.loader.exec_module(bench)


@pytest.fixture
def scratch() -> Iterator[Path]:
    base = os.environ.get("BENCH_SCRATCH") or os.environ.get("TZ_SCRATCH")
    if not base:
        pytest.skip(
            "set BENCH_SCRATCH or TZ_SCRATCH to a folder outside the temp folder"
        )
    Path(base).mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="bench-test-", dir=base))
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def test_peak_memory_is_converted_per_platform() -> None:
    assert bench.peak_mb(3 * 1024 * 1024, "Darwin") == 3.0
    assert bench.peak_mb(3 * 1024, "Linux") == 3.0
    with pytest.raises(
        bench.BenchError, match=re.escape("ru_maxrss unit is not known for Windows")
    ):
        bench.peak_mb(1, "Windows")


def test_scratch_inside_the_repo_or_temp_is_refused(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    temp = tmp_path / "temp"
    other = tmp_path / "other"
    for folder in (repo, temp, other):
        folder.mkdir()
    assert bench.refused(repo, repo, [temp])
    assert bench.refused(repo / "a" / "b", repo, [temp])
    assert bench.refused(temp / "x", repo, [temp])
    assert not bench.refused(other / "x", repo, [temp])
    link = other / "link"
    link.symlink_to(repo)
    assert bench.refused(link / "x", repo, [temp])


def test_real_repo_and_temp_folders_are_refused(tmp_path: Path) -> None:
    for bad in (bench.ROOT / "scratch", Path("/tmp/x"), tmp_path):
        with pytest.raises(
            bench.BenchError,
            match=re.escape("--scratch must be outside the repo and the temp folder"),
        ):
            bench.check_scratch(bad)


def test_every_system_temp_folder_is_refused() -> None:
    for bad in ("/var/tmp/x", "/private/var/tmp/x", "/var/folders/x"):
        with pytest.raises(
            bench.BenchError,
            match=re.escape("--scratch must be outside the repo and the temp folder"),
        ):
            bench.check_scratch(Path(bad))


def test_child_mode_refuses_a_folder_or_cache_in_the_temp_folder(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert bench.main(["--job", "regex", "--folder", str(tmp_path)]) == 1
    want = "error: --folder must be outside the repo and the temp folder\n"
    assert capsys.readouterr().err == want
    options = ["--job", "model", "--folder", str(bench.ROOT.parent)]
    options += ["--model", "m", "--cache", str(tmp_path / "c.db")]
    assert bench.main(options) == 1
    want = "error: --cache must be outside the repo and the temp folder\n"
    assert capsys.readouterr().err == want
    assert bench.main(["--job", "regex"]) == 1
    assert capsys.readouterr().err == "error: --folder DIR is needed\n"


def test_baseline_and_pipeline_loops_group_by_hand() -> None:
    base = {"title": "Analyst", "company": "Acme", "description": "Do work"}
    rows: list[dict[str, object]] = [
        {"id": "a-1", "posted_date": "2026-01-01", "location": "x", **base},
        {"id": "a-2", "posted_date": "2026-01-02", "location": "x", **base},
        {
            "id": "a-3",
            "posted_date": "2026-01-03",
            "location": "x",
            **{**base, "description": "  DO   work "},
        },
        {
            "id": "a-4",
            "posted_date": "2026-01-03",
            "location": "x",
            **{**base, "title": "Other"},
        },
    ]
    for loop in (bench.baseline_loop, bench.pipeline_loop):
        found = sorted(sorted(ids) for ids in loop(rows).values())
        assert found == [["a-1", "a-2", "a-3"], ["a-4"]]
    sha, count = bench.groups_sha({"k": ["a-2", "a-1"], "m": ["a-4"]})
    assert count == 2
    assert sha == bench.sha_of([["a-1", "a-2"]])


def test_all_pairs_matches_blocking_on_exact_pairs_and_shows_the_gap(
    eval_set: Any,
) -> None:
    postings, _, plan = eval_set
    cleaned = [normalize(p) for p in postings]
    blocked = link_groups(cleaned)
    pairs = bench.all_pairs(cleaned)
    assert bench.exact_pairs(blocked) == bench.exact_pairs(pairs)
    assert len(bench.exact_pairs(pairs)) > 0
    where_blocked = {p.id: i for i, g in enumerate(blocked) for p in g}
    where_pairs = {p.id: i for i, g in enumerate(pairs) for p in g}
    missed = [e for e in plan["postings"] if e["expected_miss"]]
    assert len(missed) > 0
    for entry in missed:
        first, second = entry["id"], entry["original"]
        assert where_blocked[first] != where_blocked[second]
        assert where_pairs[first] == where_pairs[second]
    assert len(blocked) - len(pairs) >= len(missed)


def test_a_different_exact_set_stops_before_any_timing() -> None:
    one = {"exact_sha": "a", "exact_pairs": 3}
    two = {"exact_sha": "b", "exact_pairs": 4}
    bench.check_exact(one, dict(one), "x")
    with pytest.raises(
        bench.BenchError,
        match=re.escape(
            "exact duplicate sets differ for x (3 against 4): no timing is printed"
        ),
    ):
        bench.check_exact(one, two, "x")


def test_machine_line_names_macos_on_darwin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bench.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(bench.platform, "mac_ver", lambda: ("27.2.1", ("", "", ""), ""))
    monkeypatch.setattr(bench, "cpu_name", lambda: "Apple M4")
    assert bench.machine_line().startswith("Machine: macOS 27.2.1, Apple M4, ")


def test_machine_line_uses_the_release_elsewhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bench.platform, "system", lambda: "Linux")
    monkeypatch.setattr(bench.platform, "release", lambda: "6.8.0")
    monkeypatch.setattr(bench, "cpu_name", lambda: "x")
    assert bench.machine_line().startswith("Machine: Linux 6.8.0, x, ")


def test_a_small_run_prints_every_row(scratch: Path) -> None:
    text = bench.run_all(scratch, 1200, 400, 10)
    lines = text.splitlines()
    assert lines[0].startswith("Machine: ")
    assert "Exact duplicate check: passed." in text
    assert re.search(r"Block size b at 1200 postings: largest \d+, average", text)
    assert "the baseline loop does less work than the pipeline" in text
    rows = [line for line in lines if line.startswith("| ") and "---" not in line]
    assert len(rows) == 2 + 6 + 4
    for line in rows[1:]:
        assert re.search(r"\| \d+ \| \d+\.\d{3} \| [\d,]+ \| \d+ \|$", line) or (
            "Postings" in line
        )
    assert "cold 10 model calls, 0 cache hits, 0 failed; warm 0 model calls" in text
    assert "warm 0 model calls, 10 cache hits" in text


def test_the_program_refuses_a_scratch_in_the_repo(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert bench.main(["--scratch", str(bench.ROOT / "scratch")]) == 1
    assert "--scratch must be outside" in capsys.readouterr().err
    assert bench.main([]) == 1
    assert capsys.readouterr().err == "error: --scratch DIR is needed\n"
