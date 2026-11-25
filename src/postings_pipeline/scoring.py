import argparse
from dataclasses import dataclass
from datetime import date
from itertools import combinations
from typing import Any

from postings_pipeline import config
from postings_pipeline.dedup import Decision, classify
from postings_pipeline.generate import EVAL_SEED, EVAL_SIZE, TUNING_SEED, generate
from postings_pipeline.normalize import normalize

DUPLICATE_CASES = ("exact_duplicate", "near_duplicate", "repost")
GRID = [round(step * 0.05, 2) for step in range(2, 20)]

Pair = frozenset[str]


@dataclass(frozen=True)
class Scores:
    precision: float
    recall: float
    recall_without_misses: float
    predicted: int
    planted: int


def planted_pairs(plan: dict[str, Any], with_misses: bool = True) -> set[Pair]:
    found = set()
    for entry in plan["postings"]:
        if entry["case"] not in DUPLICATE_CASES:
            continue
        if entry["expected_miss"] and not with_misses:
            continue
        found.add(frozenset((entry["id"], entry["original"])))
    return found


def predicted_pairs(decisions: dict[str, Decision]) -> set[Pair]:
    groups: dict[str, list[str]] = {}
    for ident, decision in decisions.items():
        groups.setdefault(decision.kept, []).append(ident)
    found: set[Pair] = set()
    for members in groups.values():
        found |= {frozenset(pair) for pair in combinations(members, 2)}
    return found


def ratio(top: float, bottom: float) -> float:
    if bottom == 0:
        return 0.0
    return top / bottom


def score_links(decisions: dict[str, Decision], plan: dict[str, Any]) -> Scores:
    predicted = predicted_pairs(decisions)
    planted = planted_pairs(plan)
    reachable = planted_pairs(plan, with_misses=False)
    return Scores(
        precision=ratio(len(predicted & planted), len(predicted)),
        recall=ratio(len(predicted & planted), len(planted)),
        recall_without_misses=ratio(len(predicted & reachable), len(reachable)),
        predicted=len(predicted),
        planted=len(planted),
    )


def f1(scores: Scores) -> float:
    return ratio(2 * scores.precision * scores.recall, scores.precision + scores.recall)


def run_scores(data: tuple[Any, Any, dict[str, Any]], threshold: float) -> Scores:
    postings, _, plan = data
    normalized = [normalize(p) for p in postings]
    as_of = date.fromisoformat(plan["as_of"])
    return score_links(classify(normalized, as_of, threshold), plan)


def tune(
    data: tuple[Any, Any, dict[str, Any]], grid: list[float] = GRID
) -> tuple[float, list[tuple[float, Scores]]]:
    rows = [(value, run_scores(data, value)) for value in grid]
    top = max(f1(scores) for _, scores in rows)
    best = [value for value, scores in rows if f1(scores) == top]
    return best[len(best) // 2], rows


def show(scores: Scores) -> str:
    return (
        f"precision {scores.precision:.4f}  recall {scores.recall:.4f}  "
        f"recall without expected misses {scores.recall_without_misses:.4f}  "
        f"(predicted links {scores.predicted}, planted links {scores.planted})"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eval_dedup")
    parser.parse_args(argv)
    tuning = generate(TUNING_SEED, EVAL_SIZE)
    best, rows = tune(tuning)
    print(f"threshold tuning on seed {TUNING_SEED}, {EVAL_SIZE} postings")
    for value, scores in rows:
        print(f"  {value:.2f}  {show(scores)}")
    print(f"tuned threshold: {best}")
    print(f"config constant DEDUP_THRESHOLD: {config.DEDUP_THRESHOLD}")
    if best != config.DEDUP_THRESHOLD:
        print("error: the config constant does not match the tuned threshold")
        return 1
    result = run_scores(generate(EVAL_SEED, EVAL_SIZE), config.DEDUP_THRESHOLD)
    print(f"eval run, seed {EVAL_SEED}, {EVAL_SIZE} postings, threshold {best}")
    print(f"  {show(result)}")
    return 0
