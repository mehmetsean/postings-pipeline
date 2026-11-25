from collections import Counter
from datetime import date
from itertools import combinations
from typing import Any

import pytest

from postings_pipeline.dedup import EXACT, KEEP, NEAR, REPOST, Decision, classify
from postings_pipeline.generate import STALE_LIMIT_DAYS
from postings_pipeline.normalize import Normalized, normalize

Data = tuple[list[dict[str, object]], list[dict[str, object]], dict[str, Any]]
DUPLICATE_CASES = {"exact_duplicate", "near_duplicate", "repost"}


def run(postings: list[dict[str, object]], as_of: date) -> dict[str, Decision]:
    return classify([normalize(p) for p in postings], as_of)


def as_of_of(plan: dict[str, Any]) -> date:
    return date.fromisoformat(plan["as_of"])


def planted_pairs(plan: dict[str, Any]) -> set[frozenset[str]]:
    return {
        frozenset((e["id"], e["original"]))
        for e in plan["postings"]
        if e["case"] in DUPLICATE_CASES
    }


def linked_pairs(decisions: dict[str, Decision]) -> set[frozenset[str]]:
    groups: dict[str, list[str]] = {}
    for ident, decision in decisions.items():
        groups.setdefault(decision.kept, []).append(ident)
    found = set()
    for members in groups.values():
        found |= {frozenset(pair) for pair in combinations(members, 2)}
    return found


@pytest.mark.parametrize("name", ["eval_set", "tuning_set"])
def test_no_unplanted_links(name: str, request: pytest.FixtureRequest) -> None:
    postings, _, plan = request.getfixturevalue(name)
    decisions = run(postings, as_of_of(plan))
    found = linked_pairs(decisions)
    expected = planted_pairs(plan)
    assert found
    assert found <= expected
    linked_ids = {i for pair in found for i in pair}
    for entry in plan["postings"]:
        if entry["case"] in {"hard_negative", "stale", "boundary_60"}:
            assert entry["id"] not in linked_ids
    assert Counter(e["case"] for e in plan["postings"])["hard_negative"] > 0


def counts(decisions: dict[str, Decision]) -> dict[str, int]:
    tally = Counter(d.outcome for d in decisions.values())
    stale = sum(1 for d in decisions.values() if d.stale)
    return {
        "keep": tally[KEEP],
        "exact": tally[EXACT],
        "near": tally[NEAR],
        "repost": tally[REPOST],
        "stale": stale,
    }


def planned(plan: dict[str, Any]) -> dict[str, int]:
    entries = plan["postings"]
    tally = Counter(e["expected_outcome"] for e in entries)
    return {
        "keep": tally[KEEP],
        "exact": tally[EXACT],
        "near": tally[NEAR],
        "repost": tally[REPOST],
        "stale": sum(1 for e in entries if e["expected_stale"]),
    }


def test_eval_run_matches_the_plan(eval_set: Data) -> None:
    postings, _, plan = eval_set
    got = counts(run(postings, as_of_of(plan)))
    assert got == planned(plan)
    assert got == {"keep": 435, "exact": 25, "near": 20, "repost": 20, "stale": 20}
    misses = [e for e in plan["postings"] if e["expected_miss"]]
    negatives = [e for e in plan["postings"] if e["case"] == "hard_negative"]
    assert len(misses) == 5
    assert len(negatives) == 20
    assert all(v > 0 for v in got.values())


def test_removing_an_exact_duplicate_lowers_exact_by_one(eval_set: Data) -> None:
    postings, _, plan = eval_set
    before = counts(run(postings, as_of_of(plan)))
    target = next(e["id"] for e in plan["postings"] if e["case"] == "exact_duplicate")
    rest = [p for p in postings if p["id"] != target]
    after = counts(run(rest, as_of_of(plan)))
    assert after["exact"] == before["exact"] - 1
    assert after["keep"] == before["keep"]


def test_removing_an_expected_miss_lowers_kept_only(eval_set: Data) -> None:
    postings, _, plan = eval_set
    before = counts(run(postings, as_of_of(plan)))
    target = next(e["id"] for e in plan["postings"] if e["expected_miss"])
    rest = [p for p in postings if p["id"] != target]
    after = counts(run(rest, as_of_of(plan)))
    assert after["near"] == before["near"]
    assert after["keep"] == before["keep"] - 1


def kept_at_age(plan: dict[str, Any], decisions: dict[str, Decision], age: int) -> int:
    return sum(
        1
        for e in plan["postings"]
        if e["age_days"] == age and decisions[e["id"]].outcome == KEEP
    )


def test_moving_the_stale_limit_changes_the_stale_count(eval_set: Data) -> None:
    postings, _, plan = eval_set
    as_of = as_of_of(plan)
    normalized: list[Normalized] = [normalize(p) for p in postings]
    base = classify(normalized, as_of)
    at59 = classify(normalized, as_of, stale_limit=STALE_LIMIT_DAYS - 1)
    at61 = classify(normalized, as_of, stale_limit=STALE_LIMIT_DAYS + 1)
    at_60 = kept_at_age(plan, base, 60)
    at_61 = kept_at_age(plan, base, 61)
    assert at_60 >= 5
    assert at_61 >= 1
    stale = counts(base)["stale"]
    assert counts(at59)["stale"] == stale + at_60
    assert counts(at61)["stale"] == stale - at_61
