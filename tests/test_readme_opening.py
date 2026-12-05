import re
from collections import Counter
from pathlib import Path

import pytest

from postings_pipeline import reproduce

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
NUMBER = r"\b\d+\.\d{3,4}\b"

# Claim checks
CLAIMS = [
    (
        "gets 1.000 exact match on remote_policy for family A",
        ["| regex | A | 1.000 | 1.000 | 1.000 |"],
    ),
    ("0.000 on family H", ["| regex | H | 0.000 | n/a | 0.000 |"]),
    ("llama3.2:3b gets 0.686 on remote_policy", ["| llama3.2:3b | H | 0.686 |"]),
    ("0.525 salary_min precision", ["| llama3.2:3b | H | 0.686 | 0.525 |"]),
    ("qwen3:8b gets 1.000 on both", ["| qwen3:8b | H | 1.000 | 1.000 |"]),
    ("Dedup precision is 1.0000", ["- dedup precision 1.0000"]),
    ("recall 0.9286", ["- dedup recall 0.9286"]),
    ("Seed 1, 500 synthetic postings", ["Seed 1, 500 synthetic postings"]),
]


def opening(text: str) -> str:
    return text.split("## Numbers", 1)[0]


def problems(text: str) -> list[str]:
    head = opening(text)
    block = reproduce.read_block(text)
    found = []
    for phrase, lines in CLAIMS:
        if phrase not in head:
            found.append(f"opening lacks {phrase!r}")
        for line in lines:
            if line not in block:
                found.append(f"block lacks {line!r}")
    numbers = Counter(re.findall(NUMBER, head))
    covered = Counter(re.findall(NUMBER, " ".join(p for p, _ in CLAIMS)))
    for number, count in numbers.items():
        if count > covered[number]:
            found.append(f"opening number {number} has no check")
    return found


def test_opening_has_three_parts() -> None:
    head = opening(README.read_text(encoding="utf-8"))
    for part in ("**Problem.**", "**What was measured.**", "**Result.**"):
        assert part in head


def test_opening_numbers_match_the_block() -> None:
    assert problems(README.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "old, new",
    [
        ("0.686 on remote_policy", "0.700 on remote_policy"),
        ("0.525 salary_min", "0.552 salary_min"),
        ("recall 0.9286", "recall 0.9300"),
        ("on both. Dedup", "on both, 0.913 overall. Dedup"),
        ("on both. Dedup", "on both, 1.000 overall. Dedup"),
        ("| llama3.2:3b | H | 0.686 | 0.525 |", "| llama3.2:3b | H | 0.686 | 0.600 |"),
    ],
)
def test_changed_number_is_caught(old: str, new: str) -> None:
    text = README.read_text(encoding="utf-8")
    assert old in text
    assert problems(text.replace(old, new)) != []
