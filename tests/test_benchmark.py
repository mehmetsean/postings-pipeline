import importlib.util
import os
import re
import shutil
import subprocess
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
    options = ["--job", "regex", "--folder", str(bench.ROOT.parent)]
    assert bench.main([*options, "--cache", str(tmp_path / "c.db")]) == 1
    want = "error: --cache must be outside the repo and the temp folder\n"
    assert capsys.readouterr().err == want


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


def test_model_child_needs_a_model_and_a_cache(
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = str(bench.ROOT.parent)
    base = ["--job", "model", "--folder", folder]
    assert bench.main(base + ["--cache", folder + "/c.db"]) == 1
    assert capsys.readouterr().err == "error: --model NAME is needed\n"
    assert bench.main(base + ["--model", "qwen3:8b"]) == 1
    assert capsys.readouterr().err == "error: --cache FILE is needed\n"


def test_model_child_checks_the_model_and_the_sample(
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = str(bench.ROOT.parent)
    base = ["--job", "model", "--folder", folder, "--cache", folder + "/c.db"]
    assert bench.main(base + ["--model", "other"]) == 1
    want = "error: --model must be one of qwen3:8b, llama3.2:3b\n"
    assert capsys.readouterr().err == want
    good = base + ["--model", "qwen3:8b", "--sample"]
    for value in ("0", "501"):
        assert bench.main(good + [value]) == 1
        assert capsys.readouterr().err == "error: --sample must be from 1 to 500\n"


@pytest.mark.parametrize(
    ("option", "value", "message"),
    [
        ("--n", "19", "--n must be from 20 to 1,000,000"),
        ("--n", "1000001", "--n must be from 20 to 1,000,000"),
        ("--sample", "19", "--sample must be from 20 to 50,000"),
        ("--sample", "50001", "--sample must be from 20 to 50,000"),
        ("--model-sample", "0", "--model-sample must be from 1 to 500"),
        ("--model-sample", "501", "--model-sample must be from 1 to 500"),
    ],
)
def test_counts_out_of_range_are_clean_errors(
    option: str,
    value: str,
    message: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def never(*args: object) -> str:
        raise AssertionError("run_all must not start")

    monkeypatch.setattr(bench, "run_all", never)
    folder = str(bench.ROOT.parent / "unused")
    assert bench.main(["--scratch", folder, option, value]) == 1
    assert capsys.readouterr().err == f"error: {message}\n"


def test_counts_at_the_bounds_reach_the_run(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[int, int, int]] = []

    def record(base: Path, n: int, sample: int, model_sample: int) -> str:
        seen.append((n, sample, model_sample))
        return "ran"

    monkeypatch.setattr(bench, "run_all", record)
    folder = str(bench.ROOT.parent / "unused")
    low = ["--n", "21", "--sample", "20", "--model-sample", "1"]
    high = ["--n", "1000000", "--sample", "50000", "--model-sample", "500"]
    assert bench.main(["--scratch", folder, *low]) == 0
    assert bench.main(["--scratch", folder, *high]) == 0
    below = ["--n", "21", "--sample", "20"]
    assert bench.main(["--scratch", folder, *below]) == 0
    assert bench.main(["--scratch", folder, "--n", "5001"]) == 0
    assert seen == [
        (21, 20, 1),
        (1_000_000, 50_000, 500),
        (21, 20, 200),
        (5001, 5000, 200),
    ]
    assert capsys.readouterr().out == "ran\nran\nran\nran\n"


@pytest.mark.parametrize(
    "error",
    [
        bench.GenerationError("n=30 is too small"),
        bench.LoadError("postings.jsonl: cannot read file"),
        bench.ProviderError("no saved reply"),
    ],
)
def test_library_errors_are_clean_errors(
    error: Exception,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*args: object) -> str:
        raise error

    monkeypatch.setattr(bench, "run_all", fail)
    folder = str(bench.ROOT.parent / "unused")
    assert bench.main(["--scratch", folder]) == 1
    assert capsys.readouterr().err == f"error: {error}\n"


def test_sample_must_be_smaller_than_n(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*args: object) -> str:
        raise AssertionError("run_all must not start")

    monkeypatch.setattr(bench, "run_all", never)
    folder = str(bench.ROOT.parent / "unused")
    for n in ("400", "399"):
        assert bench.main(["--scratch", folder, "--n", n, "--sample", "400"]) == 1
        assert capsys.readouterr().err == "error: --sample must be smaller than --n\n"
    assert bench.main(["--scratch", folder, "--n", "5000"]) == 1
    assert capsys.readouterr().err == "error: --sample must be smaller than --n\n"


def test_model_child_without_a_sample_uses_its_own_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[int] = []

    def record(folder: Path, model: str, cache: Path, sample: int) -> dict[str, Any]:
        seen.append(sample)
        return {"n": sample}

    monkeypatch.setattr(bench, "model_job", record)
    folder = str(bench.ROOT.parent)
    options = ["--job", "model", "--folder", folder, "--cache", folder + "/c.db"]
    assert bench.main([*options, "--model", "qwen3:8b"]) == 0
    assert seen == [200]


def test_os_errors_name_no_path(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object) -> str:
        raise FileNotFoundError(2, "No such file or directory", "/secret/path")

    monkeypatch.setattr(bench, "run_all", fail)
    folder = str(bench.ROOT.parent / "unused")
    assert bench.main(["--scratch", folder]) == 1
    err = capsys.readouterr().err
    assert err == "error: cannot write the output: No such file or directory\n"

    def bare(*args: object) -> str:
        raise OSError("/secret/path")

    monkeypatch.setattr(bench, "run_all", bare)
    assert bench.main(["--scratch", folder]) == 1
    assert capsys.readouterr().err == "error: cannot write the output: unknown error\n"


def test_child_mode_escapes_the_cache_name_outside_its_folder(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def allow(path: Path, label: str = "--scratch") -> Path:
        return path

    def postings(folder: Path) -> list[dict[str, object]]:
        return [{"description": "synthetic text"}]

    monkeypatch.setattr(bench, "check_scratch", allow)
    monkeypatch.setattr(bench, "load_postings", postings)
    other = tmp_path / "other"
    other.mkdir()
    (other / "x.db").write_bytes(b"")
    link = tmp_path / "a\x1b[31m.db"
    link.symlink_to(other / "x.db")
    options = ["--job", "model", "--folder", str(tmp_path), "--model", "qwen3:8b"]
    assert bench.main([*options, "--cache", str(link)]) == 1
    want = "error: a\\x1b[31m.db: cache file is outside its folder\n"
    assert capsys.readouterr().err == want


def test_an_unknown_job_name_is_escaped(capsys: pytest.CaptureFixture[str]) -> None:
    folder = str(bench.ROOT.parent / "unused")
    assert bench.main(["--job", "a\x1bb", "--folder", folder]) == 1
    assert capsys.readouterr().err == "error: unknown job a\\x1bb\n"


def test_a_failed_child_shows_its_error_on_one_line(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(["python"], 1, stdout="", stderr="a\nb\n")

    def run_all(*args: object) -> str:
        bench.launch("regex", Path("unused"))
        return "never"

    monkeypatch.setattr(bench.subprocess, "run", fake_run)
    monkeypatch.setattr(bench, "run_all", run_all)
    folder = str(bench.ROOT.parent / "unused")
    assert bench.main(["--scratch", folder]) == 1
    assert capsys.readouterr().err == "error: job regex failed: a\\nb\n"


def test_cpu_name_falls_back_when_sysctl_cannot_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(bench.subprocess, "run", fake_run)
    monkeypatch.setattr(bench.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(bench.platform, "processor", lambda: "arm")
    monkeypatch.setattr(bench, "Path", lambda text: Path("/no/such/cpuinfo"))
    assert bench.cpu_name() == "arm"


def test_a_child_that_cannot_start_is_not_a_write_error(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise OSError(8, "Exec format error")

    def run_all(*args: object) -> str:
        bench.launch("regex", Path("unused"))
        return "never"

    monkeypatch.setattr(bench.subprocess, "run", fake_run)
    monkeypatch.setattr(bench, "run_all", run_all)
    folder = str(bench.ROOT.parent / "unused")
    assert bench.main(["--scratch", folder]) == 1
    assert (
        capsys.readouterr().err == "error: job regex cannot start: Exec format error\n"
    )


def test_a_long_child_error_keeps_its_last_whole_escapes(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    stderr = "\x1b" + "y" * 298 + "\n"

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(["python"], 1, stdout="", stderr=stderr)

    def run_all(*args: object) -> str:
        bench.launch("regex", Path("unused"))
        return "never"

    monkeypatch.setattr(bench.subprocess, "run", fake_run)
    monkeypatch.setattr(bench, "run_all", run_all)
    folder = str(bench.ROOT.parent / "unused")
    assert bench.main(["--scratch", folder]) == 1
    want = "error: job regex failed: " + "y" * 298 + "\n"
    assert capsys.readouterr().err == want


@pytest.mark.parametrize("stdout", ["", "not json\n", "{bad\n", "[1]\n"])
def test_a_child_without_a_json_result_is_one_error_line(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    stdout: str,
) -> None:
    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(["python"], 0, stdout=stdout, stderr="")

    def run_all(*args: object) -> str:
        bench.launch("regex", Path("unused"))
        return "never"

    monkeypatch.setattr(bench.subprocess, "run", fake_run)
    monkeypatch.setattr(bench, "run_all", run_all)
    folder = str(bench.ROOT.parent / "unused")
    assert bench.main(["--scratch", folder]) == 1
    assert capsys.readouterr().err == "error: job regex printed no JSON result\n"
