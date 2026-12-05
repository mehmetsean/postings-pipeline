import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from postings_pipeline import reproduce
from postings_pipeline.load import LoadError

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
BENCHMARK = ROOT / "docs" / "benchmark.md"
DEFAULT_REPLIES = ROOT / "data" / "replies.jsonl"


@pytest.fixture(scope="module")
def block() -> str:
    return reproduce.build_block(ROOT / "data" / "replies.jsonl", BENCHMARK, None)


def with_block(block: str) -> str:
    return f"intro\n{block}\noutro\n"


def test_block_has_every_extractor_and_family(block: str) -> None:
    for name in ("regex", "qwen3:8b", "llama3.2:3b"):
        for family in ("A", "H"):
            assert f"| {name} | {family} |" in block
    assert "dedup precision" in block


def test_block_matches_hand_checked_values(block: str) -> None:
    assert "| regex | A | 1.000 | 1.000 | 1.000 |" in block
    assert "| regex | H | 0.000 | n/a | 0.000 |" in block
    assert "| qwen3:8b | H | 1.000 | 1.000 | 1.000 |" in block


def test_block_is_the_same_twice(block: str, tmp_path: Path) -> None:
    again = reproduce.build_block(ROOT / "data" / "replies.jsonl", BENCHMARK, tmp_path)
    assert again == block
    assert list(tmp_path.iterdir()) == []


def test_readme_block_is_current(block: str) -> None:
    assert reproduce.read_block(README.read_text(encoding="utf-8")) == block


def test_compare_equal_and_different(block: str) -> None:
    assert reproduce.compare(with_block(block), block) == []
    changed = reproduce.change_one_number(block)
    assert changed != block
    problems = reproduce.compare(with_block(changed), block)
    assert len(problems) == 1
    assert "line" in problems[0]


def test_change_one_number_changes_exactly_one_digit(block: str) -> None:
    changed = reproduce.change_one_number(block)
    diff = [(a, b) for a, b in zip(block, changed, strict=True) if a != b]
    assert len(diff) == 1
    assert diff[0][0].isdigit() and diff[0][1].isdigit()


def test_change_one_number_needs_a_number() -> None:
    with pytest.raises(reproduce.ReproduceError, match=re.escape("no number")):
        reproduce.change_one_number("no digits here")


@pytest.mark.parametrize(
    "text, message",
    [
        ("nothing", "README has no numbers block"),
        (f"{reproduce.END}\n{reproduce.START}", "README has no numbers block"),
        (
            f"{reproduce.START}\na\n{reproduce.END}\n{reproduce.START}\nb\n"
            f"{reproduce.END}",
            "README has more than one numbers block",
        ),
    ],
)
def test_bad_markers(text: str, message: str) -> None:
    with pytest.raises(reproduce.ReproduceError, match=re.escape(message)):
        reproduce.read_block(text)


def test_benchmark_format_passes_on_the_real_file() -> None:
    text = BENCHMARK.read_text(encoding="utf-8")
    assert reproduce.check_benchmark(text) == []


def test_benchmark_missing_row_and_bad_numbers() -> None:
    text = BENCHMARK.read_text(encoding="utf-8")
    no_row = "\n".join(
        line for line in text.splitlines() if "extraction, regex baseline" not in line
    )
    assert reproduce.check_benchmark(no_row) == [
        "docs/benchmark.md: no row for extraction, regex baseline"
    ]
    bad = text.replace("| 100000 | 0.526 |", "| 100000 | fast |")
    assert reproduce.check_benchmark(bad) == [
        "docs/benchmark.md: bad row for extraction, regex baseline"
    ]
    no_machine = text.replace("\nMachine: ", "\nBox: ")
    assert reproduce.check_benchmark(no_machine) == [
        "docs/benchmark.md: no machine line"
    ]
    no_row = text.replace("| Machine |", "| Box |")
    assert reproduce.check_benchmark(no_row) == ["docs/benchmark.md: no machine row"]


def test_machine_patterns_match_exactly_one_real_line_each() -> None:
    text = BENCHMARK.read_text(encoding="utf-8")
    line = re.findall(reproduce.MACHINE_LINE, text, re.MULTILINE)
    row = re.findall(reproduce.MACHINE_ROW, text, re.MULTILINE)
    assert line == ["Machine: macOS 27.2.1, Apple M4, 16 GB RAM, Python 3.12.13"]
    assert row == ["| Machine | Apple M4, 16 GB RAM, macOS 27.2.1 |"]


def test_check_passes_and_runs_the_negative_case(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert reproduce.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "negative case: check failed as expected" in out
    assert "OK" in out


def test_check_fails_on_a_changed_readme(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = README.read_text(encoding="utf-8")
    block = reproduce.read_block(text)
    copy = tmp_path / "README.md"
    copy.write_text(
        text.replace(block, reproduce.change_one_number(block)), encoding="utf-8"
    )
    assert reproduce.main(["--check", "--readme", str(copy)]) == 1
    assert "differs" in capsys.readouterr().err


def test_check_fails_on_a_missing_readme(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert reproduce.main(["--check", "--readme", str(tmp_path / "none.md")]) == 1
    assert "error:" in capsys.readouterr().err


def missing_message(path: Path) -> str:
    return f"error: {path} not found, run from a repo checkout or pass the path\n"


def test_a_missing_path_is_escaped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    readme = tmp_path / "a\x1b[31mb.md"
    assert reproduce.main(["--check", "--readme", str(readme)]) == 1
    shown = f"{tmp_path}/a\\x1b[31mb.md"
    assert capsys.readouterr().err == (
        f"error: {shown} not found, run from a repo checkout or pass the path\n"
    )


def test_missing_default_readme_gives_a_clear_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(reproduce, "ROOT", tmp_path)
    assert reproduce.main(["--check"]) == 1
    assert capsys.readouterr().err == missing_message(tmp_path / "README.md")


def test_missing_default_replies_gives_a_clear_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(reproduce, "ROOT", tmp_path)
    (tmp_path / "README.md").write_text("x", encoding="utf-8")
    assert reproduce.main(["--check"]) == 1
    assert capsys.readouterr().err == missing_message(
        tmp_path / "data" / "replies.jsonl"
    )
    assert reproduce.main([]) == 1
    assert capsys.readouterr().err == missing_message(
        tmp_path / "data" / "replies.jsonl"
    )


def test_missing_default_benchmark_gives_a_clear_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(reproduce, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "replies.jsonl").write_text("", encoding="utf-8")
    assert reproduce.main([]) == 1
    assert capsys.readouterr().err == missing_message(
        tmp_path / "docs" / "benchmark.md"
    )


def test_print_mode_writes_the_block(capsys: pytest.CaptureFixture[str]) -> None:
    assert reproduce.main([]) == 0
    out = capsys.readouterr().out
    assert out.startswith(reproduce.START)
    assert out.rstrip().endswith(reproduce.END)


def test_script_runs_as_a_command() -> None:
    script = ROOT / "scripts" / "reproduce_readme.py"
    done = subprocess.run(
        [sys.executable, str(script), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr


def test_default_scratch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("TZ_SCRATCH", raising=False)
    assert reproduce.default_scratch() is None
    monkeypatch.setenv("TZ_SCRATCH", str(tmp_path))
    assert reproduce.default_scratch() is None
    (tmp_path / "tmp").mkdir()
    assert reproduce.default_scratch() == tmp_path / "tmp"


def test_missing_line_is_reported(block: str) -> None:
    short = "\n".join(block.splitlines()[:-2] + [reproduce.END])
    problems = reproduce.compare(with_block(short), block)
    assert len(problems) == 1
    assert "(missing)" in problems[0] or "differs" in problems[0]


def test_check_reports_a_bad_benchmark(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = BENCHMARK.read_text(encoding="utf-8")
    copy = tmp_path / "benchmark.md"
    copy.write_text(text.replace("\nMachine: ", "\nBox: "), encoding="utf-8")
    assert reproduce.main(["--check", "--benchmark", str(copy)]) == 1
    assert "no machine line" in capsys.readouterr().err


def test_check_fails_when_compare_misses_a_change(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(reproduce, "compare", lambda readme, expected: [])
    assert reproduce.main(["--check"]) == 1
    assert "was not caught" in capsys.readouterr().err


def readme_text() -> str:
    return README.read_text(encoding="utf-8")


def test_claims_pass_on_the_real_readme() -> None:
    assert reproduce.check_claims(readme_text()) == []


def test_phrases_are_the_hand_read_values() -> None:
    assert reproduce.expected_phrases(ROOT) == [
        "seed 1 run of 500 postings",
        "--seed 1 --n 500",
        "coverage floor of 90 percent",
        "Only Python 3.12",
        "at 1366 and 390 pixel widths",
        "no 100,000 posting run",
        "5,000 postings or more",
        "at most one request per second",
    ]


@pytest.mark.parametrize(
    "old, new",
    [
        ("seed 1 run of 500 postings", "seed 1 run of 501 postings"),
        ("--seed 1 --n 500", "--seed 1 --n 400"),
        ("coverage floor of 90 percent", "coverage floor of 80 percent"),
        ("Only Python 3.12", "Only Python 3.13"),
        ("at 1366 and 390 pixel widths", "at 1280 and 390 pixel widths"),
        ("at 1366 and 390 pixel widths", "at 1366 and 400 pixel widths"),
        ("no 100,000 posting run", "no 10,000 posting run"),
        ("5,000 postings or more", "4,000 postings or more"),
        ("at most one request per second", "at most two requests per second"),
    ],
)
def test_changed_readme_number_is_caught(old: str, new: str) -> None:
    text = readme_text()
    assert old in text
    problems = reproduce.check_claims(text.replace(old, new))
    assert problems == [f"README does not contain {old!r}"]


def test_check_fails_on_a_changed_claim(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = tmp_path / "README.md"
    copy.write_text(
        readme_text().replace("coverage floor of 90", "coverage floor of 95"),
        encoding="utf-8",
    )
    assert reproduce.main(["--check", "--readme", str(copy)]) == 1
    assert "coverage floor of 90 percent" in capsys.readouterr().err


def test_readme_has_no_minutes_claim() -> None:
    assert "minutes" not in readme_text()


def test_png_width_reads_the_header(tmp_path: Path) -> None:
    good = tmp_path / "a.png"
    good.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">I", 77)
        + b"\x00" * 4
    )
    assert reproduce.png_width(good) == 77
    bad = tmp_path / "b.png"
    bad.write_bytes(b"not a png at all, just text")
    with pytest.raises(
        reproduce.ReproduceError, match=re.escape("b.png: no PNG header")
    ):
        reproduce.png_width(bad)
    short = tmp_path / "c.png"
    short.write_bytes(b"\x89PNG")
    with pytest.raises(
        reproduce.ReproduceError, match=re.escape("c.png: no PNG header")
    ):
        reproduce.png_width(short)


def test_one_value_missing() -> None:
    assert reproduce.one_value("a = 4", r"a = (\d)", "x") == "4"
    with pytest.raises(reproduce.ReproduceError, match=re.escape("x: value not found")):
        reproduce.one_value("b = 4", r"a = (\d)", "x")


def test_check_fails_when_saved_replies_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = (ROOT / "data" / "replies.jsonl").read_text(encoding="utf-8")
    changed = text.replace('\\"salary_min\\": 74000', '\\"salary_min\\": 74001', 1)
    assert changed != text
    copy = tmp_path / "replies.jsonl"
    copy.write_text(changed, encoding="utf-8")
    assert reproduce.main(["--check", "--replies", str(copy)]) == 1
    assert "numbers block differs" in capsys.readouterr().err


def test_a_different_request_gap_needs_a_reworded_readme(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(reproduce.config, "MIN_REQUEST_GAP", 2.0)
    with pytest.raises(reproduce.ReproduceError, match=re.escape("request gap is not")):
        reproduce.expected_phrases(ROOT)


def test_an_incomplete_replies_file_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = DEFAULT_REPLIES.read_text(encoding="utf-8").splitlines(keepends=True)
    short = tmp_path / "short.jsonl"
    short.write_text("".join(lines[:5]), encoding="utf-8")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    assert reproduce.main(["--replies", str(short), "--scratch", str(scratch)]) == 1
    captured = capsys.readouterr()
    message = (
        "error: no saved reply for model llama3.2:3b, prompt 6a2b3b5205a5, "
        "call 1 (saved: 0)\n"
    )
    assert re.fullmatch(re.escape(message), captured.err)
    assert captured.out == ""


def test_a_read_error_names_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert reproduce.main(["--check", "--readme", str(tmp_path)]) == 1
    want = f"error: {tmp_path.name}: cannot read file\n"
    assert capsys.readouterr().err == want


def test_a_write_error_says_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    assert reproduce.main(["--scratch", str(blocker)]) == 1
    want = "error: cannot write the scratch folder: Not a directory\n"
    assert capsys.readouterr().err == want


def test_png_width_on_a_folder_says_read(tmp_path: Path) -> None:
    folder = tmp_path / "d.png"
    folder.mkdir()
    with pytest.raises(LoadError, match=re.escape("d.png: cannot read file") + "$"):
        reproduce.png_width(folder)
