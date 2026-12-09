import re
from pathlib import Path

import pytest

from postings_pipeline import reproduce

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"

# Claim checks
CLAIMS = [
    (
        "gets 1.000 exact match on remote_policy for family A",
        ["| regex | A | 1.000 | 1.000 | 1.000 |"],
    ),
    ("0.000 on family H", ["| regex | H | 0.000 | n/a | 0.000 |"]),
    (
        "On family H, llama3.2:3b gets 0.686 on remote_policy and 0.525"
        " salary_min precision; qwen3:8b gets 1.000 on both",
        ["| llama3.2:3b | H | 0.686 | 0.525 |", "| qwen3:8b | H | 1.000 | 1.000 |"],
    ),
    ("Dedup precision is 1.0000", ["- dedup precision 1.0000"]),
    ("recall 0.9286", ["- dedup recall 0.9286"]),
    (
        "the misses are planted near duplicates",
        ["- dedup recall without expected misses 1.0000"],
    ),
    ("Seed 1, 500 synthetic postings", ["Seed 1, 500 synthetic postings"]),
]

PARTS = ["**Problem.**", "**What was measured.**", "**Result.**", "On synthetic data"]


def opening(text: str) -> str:
    assert "\n## Numbers" in text, "README has no Numbers heading"
    return text.split("\n## Numbers", 1)[0]


def problems(text: str) -> list[str]:
    head = opening(text)
    block = reproduce.read_block(text)
    found = []
    for phrase, lines in CLAIMS:
        if phrase not in head:
            found.append(f"opening lacks {phrase!r}")
        head = head.replace(phrase, "")
        for line in lines:
            if line not in block:
                found.append(f"block lacks {line!r}")
    for number in re.findall(r"\d[\d,.]*", head):
        found.append(f"opening number {number} has no check")
    return found


def missing_parts(text: str) -> list[str]:
    head = opening(text)
    return [part for part in PARTS if part not in head]


def test_opening_has_the_parts() -> None:
    assert missing_parts(README.read_text(encoding="utf-8")) == []


def test_opening_numbers_match_the_block() -> None:
    assert problems(README.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "old, new",
    [
        ("0.686 on remote_policy", "0.700 on remote_policy"),
        ("0.525 salary_min", "0.552 salary_min"),
        ("recall 0.9286", "recall 0.9300"),
        ("On family H, llama", "On family A, llama"),
        ("on both. Dedup", "on both, 0.913 overall. Dedup"),
        ("on both. Dedup", "on both, 1.000 overall. Dedup"),
        ("on both. Dedup", "on both, 0.91 overall. Dedup"),
        ("on both. Dedup", "on both, 65 of 70 found. Dedup"),
        ("the misses are", "the 5 misses are"),
        ("| llama3.2:3b | H | 0.686 | 0.525 |", "| llama3.2:3b | H | 0.686 | 0.600 |"),
        ("dedup recall without expected misses 1.0000", "dedup recall x 0.9"),
    ],
)
def test_changed_number_is_caught(old: str, new: str) -> None:
    text = README.read_text(encoding="utf-8")
    assert old in text
    assert problems(text.replace(old, new)) != []


def test_synthetic_label_is_required() -> None:
    text = README.read_text(encoding="utf-8")
    changed = text.replace("On synthetic data, the", "The")
    assert missing_parts(changed) == ["On synthetic data"]


def test_missing_heading_is_named() -> None:
    with pytest.raises(AssertionError, match="no Numbers heading"):
        opening("no heading here")
