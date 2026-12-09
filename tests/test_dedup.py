from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline import dedup
from postings_pipeline.dedup import (
    EXACT,
    KEEP,
    NEAR,
    REPOST,
    classify,
    jaccard,
    shingles,
)
from postings_pipeline.normalize import Normalized, normalize

AS_OF = date(2026, 6, 30)
WORDS = [f"w{i}" for i in range(10)]
BASE = " ".join(WORDS)


def swap(words: list[str], index: int) -> str:
    changed = list(words)
    changed[index] = "changed"
    return " ".join(changed)


def make(
    ident: str,
    description: str = BASE,
    age: int = 5,
    company: str = "Alder Works",
    title: str = "Billing Analyst",
) -> Normalized:
    return normalize(
        {
            "id": ident,
            "title": title,
            "company": company,
            "location": "Austin, TX",
            "posted_date": (AS_OF - timedelta(days=age)).isoformat(),
            "description": description,
        }
    )


def outcomes(postings: list[Normalized], **kwargs: float) -> dict[str, str]:
    result = classify(postings, AS_OF, **kwargs)  # type: ignore[arg-type]
    return {ident: d.outcome for ident, d in result.items()}


def test_shingles_of_a_short_text() -> None:
    assert shingles("a b c d") == {("a", "b", "c"), ("b", "c", "d")}
    assert shingles("a b") == {("a", "b")}
    assert shingles("") == set()


def test_jaccard_on_hand_made_sets() -> None:
    a = {("1",), ("2",), ("3",)}
    b = {("2",), ("3",), ("4",)}
    assert jaccard(a, b) == 0.5
    assert jaccard(a, {("9",)}) == 0.0
    assert jaccard(a, a) == 1.0
    assert jaccard(set(), set()) == 1.0
    assert jaccard(a, set()) == 0.0


SHINGLE_SETS = st.sets(st.tuples(st.sampled_from("abcde")), max_size=6)


@given(SHINGLE_SETS, SHINGLE_SETS)
def test_jaccard_is_symmetric_and_between_zero_and_one(
    a: set[tuple[str, ...]], b: set[tuple[str, ...]]
) -> None:
    assert jaccard(a, b) == jaccard(b, a)
    assert 0.0 <= jaccard(a, b) <= 1.0


@given(SHINGLE_SETS)
def test_jaccard_is_one_for_equal_sets(a: set[tuple[str, ...]]) -> None:
    assert jaccard(a, set(a)) == 1.0


def test_exact_duplicate_with_same_date() -> None:
    result = outcomes([make("a-000001"), make("a-000002")])
    assert result == {"a-000001": KEEP, "a-000002": EXACT}


def test_tie_on_date_is_broken_by_id() -> None:
    result = outcomes([make("a-000002"), make("a-000001")])
    assert result == {"a-000001": KEEP, "a-000002": EXACT}


def test_earliest_date_is_kept_and_later_copy_is_a_repost() -> None:
    old = make("z-000009", age=20)
    new = make("a-000001", age=3)
    assert outcomes([new, old]) == {"z-000009": KEEP, "a-000001": REPOST}


def test_near_match_on_same_date_is_a_near_duplicate() -> None:
    other = make("a-000002", description=swap(WORDS, 9))
    assert outcomes([make("a-000001"), other], threshold=0.7) == {
        "a-000001": KEEP,
        "a-000002": NEAR,
    }


def test_near_match_on_later_date_is_a_repost() -> None:
    other = make("a-000002", description=swap(WORDS, 9), age=1)
    assert outcomes([make("a-000001", age=9), other], threshold=0.7) == {
        "a-000001": KEEP,
        "a-000002": REPOST,
    }


def test_chain_is_one_group_even_when_ends_differ() -> None:
    a = make("a-000001")
    b = make("a-000002", description=swap(WORDS, 2))
    middle = swap(WORDS, 2).split()
    c = make("a-000003", description=swap(middle, 7))
    assert jaccard(shingles(a.text), shingles(c.text)) < 0.4
    result = outcomes([c, b, a], threshold=0.4)
    assert result == {"a-000001": KEEP, "a-000002": NEAR, "a-000003": NEAR}


def test_threshold_is_inclusive() -> None:
    other = make("a-000002", description=swap(WORDS, 5))
    score = jaccard(shingles(BASE), shingles(other.text))
    assert score == 5 / 11
    both = [make("a-000001"), other]
    assert outcomes(both, threshold=score)["a-000002"] == NEAR
    assert outcomes(both, threshold=score + 0.01)["a-000002"] == KEEP


def test_same_block_with_different_body_stays_separate() -> None:
    other = make("a-000002", description="x1 x2 x3 x4 x5 x6 x7 x8 x9")
    assert outcomes([make("a-000001"), other]) == {"a-000001": KEEP, "a-000002": KEEP}


def test_changed_title_lands_in_another_block_and_is_missed() -> None:
    other = make("a-000002", title="Global Billing Analyst")
    assert outcomes([make("a-000001"), other]) == {"a-000001": KEEP, "a-000002": KEEP}


def test_changed_company_lands_in_another_block_and_is_missed() -> None:
    other = make("a-000002", company="Alder Works Global")
    assert outcomes([make("a-000001"), other]) == {"a-000001": KEEP, "a-000002": KEEP}


def test_company_suffix_and_case_do_not_split_a_block() -> None:
    other = make("a-000002", company="ALDER WORKS, Inc.", title="billing analyst")
    assert outcomes([make("a-000001"), other])["a-000002"] == EXACT


def test_stale_flag_at_60_and_61_days() -> None:
    postings = [make("a-000001", age=60), make("b-000002", age=61, title="Other")]
    flags = {i: d.stale for i, d in classify(postings, AS_OF).items()}
    assert flags == {"a-000001": False, "b-000002": True}


def test_stale_limit_can_move() -> None:
    postings = [make("a-000001", age=60), make("b-000002", age=61, title="Other")]
    at59 = {i: d.stale for i, d in classify(postings, AS_OF, stale_limit=59).items()}
    at61 = {i: d.stale for i, d in classify(postings, AS_OF, stale_limit=61).items()}
    assert at59 == {"a-000001": True, "b-000002": True}
    assert at61 == {"a-000001": False, "b-000002": False}


def test_stale_flag_is_only_on_the_kept_posting() -> None:
    old = make("a-000001", age=90)
    again = make("a-000002", age=70)
    result = classify([old, again], AS_OF)
    assert result["a-000001"].stale is True
    assert result["a-000002"].outcome == REPOST
    assert result["a-000002"].stale is False
    assert result["a-000002"].kept == "a-000001"


COMPANIES = ["Alder Works", "Kestrel Labs"]
TITLES = ["Billing Analyst", "Payroll Planner"]
BODIES = [BASE, swap(WORDS, 9), swap(WORDS, 0), "p q r s t u v w"]


@st.composite
def posting_lists(draw: st.DrawFn) -> list[Normalized]:
    size = draw(st.integers(min_value=0, max_value=8))
    found = []
    for number in range(size):
        found.append(
            make(
                f"p-{number:06d}",
                description=draw(st.sampled_from(BODIES)),
                age=draw(st.integers(min_value=0, max_value=90)),
                company=draw(st.sampled_from(COMPANIES)),
                title=draw(st.sampled_from(TITLES)),
            )
        )
    return found


@given(posting_lists(), st.randoms(use_true_random=False))
def test_outcomes_are_stable_under_input_order(
    postings: list[Normalized], rng: object
) -> None:
    shuffled = list(postings)
    rng.shuffle(shuffled)  # type: ignore[attr-defined]
    assert classify(shuffled, AS_OF, 0.5) == classify(postings, AS_OF, 0.5)


def test_equal_hash_with_different_text_is_not_linked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(dedup, "digest", lambda posting: "same")
    other = make("a-000002", description="x1 x2 x3 x4 x5 x6 x7 x8 x9")
    groups = dedup.link_groups([make("a-000001"), other], threshold=1.1)
    assert len(groups) == 2
