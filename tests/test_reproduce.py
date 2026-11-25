import re
import subprocess
import sys
from pathlib import Path

import pytest

from postings_pipeline import reproduce

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
BENCHMARK = ROOT / "docs" / "benchmark.md"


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
    no_machine = text.replace("Machine: ", "Box: ")
    assert reproduce.check_benchmark(no_machine) == [
        "docs/benchmark.md: no machine line"
    ]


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
    copy.write_text(text.replace("Machine: ", "Box: "), encoding="utf-8")
    assert reproduce.main(["--check", "--benchmark", str(copy)]) == 1
    assert "no machine line" in capsys.readouterr().err


def test_check_fails_when_compare_misses_a_change(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(reproduce, "compare", lambda readme, expected: [])
    assert reproduce.main(["--check"]) == 1
    assert "was not caught" in capsys.readouterr().err
