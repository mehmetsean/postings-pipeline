import ast
import json
import subprocess
import sys
from importlib.metadata import entry_points
from pathlib import Path

import pytest

from postings_pipeline import cli, generate
from postings_pipeline.schema import validate_record

SRC = Path(__file__).resolve().parents[1] / "src" / "postings_pipeline"


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("data")
    generate.write_dataset(folder, generate.EVAL_SEED, generate.EVAL_SIZE)
    return folder


def run(source: Path, out: Path, *extra: str) -> int:
    return cli.main(["run", "--in", str(source), "--out", str(out), *extra])


def test_run_writes_the_export_and_the_report(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(data_dir, tmp_path / "out") == 0
    assert capsys.readouterr().out == "postings read: 500\nexported: 435\nfailed: 0\n"
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert names == ["NOTICE.txt", "bulk.ndjson", "postings.json", "report.json"]
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert report["counts"] == {
        "kept": 435,
        "exact_duplicate": 25,
        "near_duplicate": 20,
        "repost": 20,
        "stale_among_kept": 20,
    }
    rows = json.loads((tmp_path / "out" / "postings.json").read_text(encoding="utf-8"))
    assert len(rows) == 435
    assert all(validate_record(r) == [] for r in rows)
    bulk = (tmp_path / "out" / "bulk.ndjson").read_text(encoding="utf-8")
    assert len(bulk.split("\n")) == 871


def test_rerun_gives_byte_equal_files(tmp_path: Path, data_dir: Path) -> None:
    assert run(data_dir, tmp_path / "one") == 0
    assert run(data_dir, tmp_path / "two") == 0
    for name in ["bulk.ndjson", "postings.json", "report.json", "NOTICE.txt"]:
        assert (tmp_path / "one" / name).read_bytes() == (
            tmp_path / "two" / name
        ).read_bytes()


def test_as_of_option_changes_the_stale_count(tmp_path: Path, data_dir: Path) -> None:
    assert run(data_dir, tmp_path / "late", "--as-of", "2026-12-31") == 0
    text = (tmp_path / "late" / "report.json").read_text(encoding="utf-8")
    assert json.loads(text)["counts"]["stale_among_kept"] > 20


def test_missing_plan_without_as_of_is_an_error(
    tmp_path: Path, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in"
    source.mkdir()
    for name in ["postings.jsonl", "labels.jsonl"]:
        (source / name).write_bytes((data_dir / name).read_bytes())
    assert run(source, tmp_path / "out") == 1
    assert capsys.readouterr().err == "error: plan.json: cannot read file\n"
    assert run(source, tmp_path / "out", "--as-of", "2026-06-30") == 0


def write_one_posting(source: Path, posted: str, ident: str = "hand-000001") -> None:
    source.mkdir()
    row = {
        "id": ident,
        "title": "Billing Analyst",
        "company": "Alder Works",
        "location": "Austin, TX",
        "posted_date": posted,
        "source": "hand",
        "url": "https://example.com/1",
        "description": "Plain text.",
    }
    (source / "postings.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")


def test_posting_after_the_as_of_date_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_one_posting(tmp_path / "in", "2026-06-10")
    args = ["--extract", "regex"]
    assert run(tmp_path / "in", tmp_path / "out", "--as-of", "2026-06-09", *args) == 1
    assert capsys.readouterr().err == (
        "error: posting hand-000001 has posted_date 2026-06-10 after the as-of date "
        "2026-06-09\n"
    )
    assert not (tmp_path / "out").exists()
    assert run(tmp_path / "in", tmp_path / "out", "--as-of", "2026-06-10", *args) == 0


def test_a_late_posting_id_is_escaped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_one_posting(tmp_path / "in", "2026-06-10", "a\x1b[31mb")
    args = ["--as-of", "2026-06-09", "--extract", "regex"]
    assert run(tmp_path / "in", tmp_path / "out", *args) == 1
    assert capsys.readouterr().err == (
        "error: posting a\\x1b[31mb has posted_date 2026-06-10 after the as-of date "
        "2026-06-09\n"
    )


def test_bad_input_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in"
    source.mkdir()
    (source / "postings.jsonl").write_text("{oops\n", encoding="utf-8")
    assert run(source, tmp_path / "out") == 1
    err = capsys.readouterr().err
    assert err == "error: postings.jsonl: line 1: not valid JSON\n"
    assert not (tmp_path / "out").exists()


def test_empty_postings_file_warns_and_exits_zero(
    data_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "in"
    source.mkdir()
    for item in data_dir.iterdir():
        (source / item.name).write_bytes(item.read_bytes())
    (source / "postings.jsonl").write_text("", encoding="utf-8")
    assert run(source, tmp_path / "out") == 0
    captured = capsys.readouterr()
    assert captured.err == "warning: postings.jsonl has no postings\n"
    assert "postings read: 0\n" in captured.out


def test_same_folder_for_in_and_out_is_refused(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(data_dir, data_dir) == 1
    assert "--out must be a different folder than --in" in capsys.readouterr().err


def test_module_runs_as_a_program(tmp_path: Path, data_dir: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "postings_pipeline.cli", "run"]
        + ["--in", str(data_dir), "--out", str(tmp_path / "out")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0
    assert "exported: 435" in done.stdout


def test_console_script_is_registered() -> None:
    found = [
        e
        for e in entry_points(group="console_scripts")
        if e.name == "postings-pipeline"
    ]
    assert [e.value for e in found] == ["postings_pipeline.cli:main"]


def test_no_other_module_imports_the_cli() -> None:
    checked = 0
    for path in sorted(SRC.glob("*.py")):
        if path.name == "cli.py":
            continue
        checked += 1
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [
                    f"{node.module}.{a.name}" for a in node.names
                ]
            assert "postings_pipeline.cli" not in names
    assert checked >= 10


def test_counters_escape_the_extractor_name(
    capsys: pytest.CaptureFixture[str],
) -> None:
    changes = {"new": 1, "changed": 0, "unchanged": 0, "removed": 0}
    cli.print_counters("a\x1bb", None, changes, 0.0)
    assert capsys.readouterr().out.startswith("extractor: a\\x1bb\nmodel calls: 0\n")
