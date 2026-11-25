import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from postings_pipeline import config, scoring
from postings_pipeline.dedup import EXACT, KEEP, NEAR, Decision
from postings_pipeline.scoring import (
    Scores,
    f1,
    planted_pairs,
    predicted_pairs,
    run_scores,
    score_links,
    tune,
)

ROOT = Path(__file__).resolve().parents[1]


def entry(ident: str, case: str, original: str | None, miss: bool = False) -> Any:
    return {"id": ident, "case": case, "original": original, "expected_miss": miss}


PLAN = {
    "postings": [
        entry("a", "background", None),
        entry("b", "near_duplicate", "a"),
        entry("c", "background", None),
        entry("d", "near_duplicate", "c", miss=True),
        entry("e", "hard_negative", "f"),
        entry("f", "hard_negative", "e"),
    ]
}


def test_planted_pairs_on_a_hand_made_plan() -> None:
    assert planted_pairs(PLAN) == {frozenset("ab"), frozenset("cd")}
    assert planted_pairs(PLAN, with_misses=False) == {frozenset("ab")}


def test_predicted_pairs_on_hand_made_decisions() -> None:
    decisions = {
        "a": Decision(KEEP, False, "a"),
        "b": Decision(NEAR, False, "a"),
        "g": Decision(EXACT, False, "a"),
        "c": Decision(KEEP, False, "c"),
    }
    assert predicted_pairs(decisions) == {
        frozenset("ab"),
        frozenset("ag"),
        frozenset("bg"),
    }


def test_scores_count_a_wrong_link_and_a_miss() -> None:
    decisions = {
        "a": Decision(KEEP, False, "a"),
        "b": Decision(NEAR, False, "a"),
        "c": Decision(KEEP, False, "c"),
        "d": Decision(KEEP, False, "d"),
        "e": Decision(KEEP, False, "e"),
        "f": Decision(NEAR, False, "e"),
    }
    scores = score_links(decisions, PLAN)
    assert scores == Scores(0.5, 0.5, 1.0, 2, 2)
    assert f1(scores) == 0.5


def test_empty_cases_score_zero() -> None:
    decisions = {"a": Decision(KEEP, False, "a")}
    scores = score_links(decisions, {"postings": []})
    assert scores == Scores(0.0, 0.0, 0.0, 0, 0)
    assert f1(scores) == 0.0


def test_tuned_threshold_is_the_config_constant(tuning_set: Any) -> None:
    best, rows = tune(tuning_set)
    assert best == config.DEDUP_THRESHOLD
    assert len(rows) == len(scoring.GRID)


def test_tuning_picks_the_middle_of_equal_scores(tuning_set: Any) -> None:
    best, _ = tune(tuning_set, [0.1, 0.3, 0.4, 0.5, 0.9])
    assert best == 0.4


def test_hard_negatives_cost_precision_at_a_low_threshold(tuning_set: Any) -> None:
    low = run_scores(tuning_set, 0.1)
    tuned = run_scores(tuning_set, config.DEDUP_THRESHOLD)
    assert low.precision < tuned.precision


def test_eval_run_floors(eval_set: Any) -> None:
    scores = run_scores(eval_set, config.DEDUP_THRESHOLD)
    assert scores.precision >= 0.99
    assert scores.recall_without_misses >= 0.99
    assert scores.recall >= 0.9
    assert scores.recall < scores.recall_without_misses
    assert scores.planted == 70
    assert scores.predicted == 65


def test_main_prints_the_tuned_threshold(capsys: pytest.CaptureFixture[str]) -> None:
    assert scoring.main([]) == 0
    out = capsys.readouterr().out
    assert "tuned threshold: 0.5" in out
    assert "eval run, seed 1, 500 postings, threshold 0.5" in out


def test_main_fails_when_the_constant_is_stale(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(config, "DEDUP_THRESHOLD", 0.8)
    assert scoring.main([]) == 1
    assert "does not match the tuned threshold" in capsys.readouterr().out


def test_script_runs() -> None:
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "eval_dedup.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0
    assert "tuned threshold: 0.5" in done.stdout
