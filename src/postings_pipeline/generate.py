import argparse
import json
import random
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from postings_pipeline import templates
from postings_pipeline.config import STALE_LIMIT_DAYS
from postings_pipeline.load import os_message, plain
from postings_pipeline.notice import write_notice
from postings_pipeline.words import (
    BOILERPLATE,
    CHANGE_WORDS,
    CLOSINGS,
    COMPANIES,
    FILLERS,
    INTROS,
    LOCATIONS,
    SKILLS,
    TITLES,
)

EVAL_SEED = 1
EVAL_SIZE = 500
TUNING_SEED = 2
DEFAULT_AS_OF = date(2026, 6, 30)
EARLIEST_AS_OF = date(1900, 1, 1)
MIN_POSTINGS = 20
MAX_STALE_AGE = 180
LEVELS = ("intern", "junior", "mid", "senior", "staff", "lead")
POLICIES = ("onsite", "hybrid", "remote")
CURRENCIES = ("USD", "EUR", "GBP")
OUTCOMES = {
    "exact_duplicate": "exact duplicate",
    "near_duplicate": "near duplicate",
    "repost": "repost",
}


class GenerationError(ValueError):
    pass


@dataclass(frozen=True)
class Counts:
    exact: int
    near: int
    miss: int
    repost: int
    stale: int
    boundary: int
    hard_pairs: int


def planted_counts(n: int) -> Counts:
    near = max(2, n // 20)
    return Counts(
        exact=max(1, n // 20),
        near=near,
        miss=max(1, near // 5),
        repost=max(1, n // 25),
        stale=max(2, n // 25),
        boundary=max(1, n // 100),
        hard_pairs=max(1, n // 50),
    )


@dataclass
class Draft:
    case: str
    family: str
    pair: tuple[int, int]
    title: str
    company: str
    location: str
    age: int
    labels: dict[str, object]
    intro: int
    fillers: list[tuple[int, int]]
    closing: int
    extra: str = ""
    original: "Draft | None" = None
    partner: "Draft | None" = None
    expected_miss: bool = False
    outcome: str = "keep"
    ident: str = field(default="")


def filler(slot: tuple[int, int]) -> str:
    return FILLERS[slot[0]][slot[1]]


def describe(d: Draft) -> str:
    labels = d.labels
    skills = labels["skills"]
    assert isinstance(skills, list)
    years = labels["years_experience"]
    assert years is None or isinstance(years, int)
    low, high = labels["salary_min"], labels["salary_max"]
    assert low is None or isinstance(low, int)
    assert high is None or isinstance(high, int)
    intro = INTROS[d.intro].format(
        company=d.company, title=d.title, location=d.location
    )
    parts = [
        intro,
        filler(d.fillers[0]),
        templates.remote_sentence(d.family, str(labels["remote_policy"])),
        templates.seniority_sentence(d.family, str(labels["seniority"])),
        filler(d.fillers[1]),
        templates.years_sentence(d.family, years),
        filler(d.fillers[2]),
        templates.skills_sentence(d.family, skills),
        templates.salary_sentence(d.family, low, high, str(labels["currency"])),
        filler(d.fillers[3]),
        CLOSINGS[d.closing],
        d.extra,
    ]
    return " ".join(p for p in parts if p)


def make_labels(rng: random.Random) -> dict[str, object]:
    low: int | None = None
    high: int | None = None
    currency = "USD"
    if rng.random() < 0.7:
        low = rng.randrange(40, 160) * 1000
        high = low + rng.randrange(5, 50) * 1000
        currency = rng.choice(CURRENCIES)
    years = rng.randrange(0, 13) if rng.random() < 0.75 else None
    skills = sorted(rng.sample(SKILLS, rng.randrange(2, 7)))
    return {
        "remote_policy": rng.choice(POLICIES),
        "seniority": rng.choice(LEVELS),
        "salary_min": low,
        "salary_max": high,
        "currency": currency,
        "skills": skills,
        "years_experience": years,
    }


def new_draft(
    rng: random.Random, case: str, pair: tuple[int, int], age: int, location: str
) -> Draft:
    slots = rng.sample(range(len(FILLERS)), 4)
    return Draft(
        case=case,
        family=rng.choice("AH"),
        pair=pair,
        title=TITLES[pair[1]],
        company=COMPANIES[pair[0]],
        location=location,
        age=age,
        labels=make_labels(rng),
        intro=rng.randrange(len(INTROS)),
        fillers=[(i, 0) for i in slots],
        closing=rng.randrange(len(CLOSINGS)),
    )


def copy_of(source: Draft, case: str, age: int) -> Draft:
    return Draft(
        case=case,
        family=source.family,
        pair=source.pair,
        title=source.title,
        company=source.company,
        location=source.location,
        age=age,
        labels=dict(source.labels),
        intro=source.intro,
        fillers=list(source.fillers),
        closing=source.closing,
        extra=source.extra,
        original=source,
        outcome=OUTCOMES[case],
    )


def draw_pairs(rng: random.Random, count: int, repeat: bool) -> list[tuple[int, int]]:
    total = len(COMPANIES) * len(TITLES)
    if repeat:
        picks = [rng.randrange(total) for _ in range(count)]
    elif count > total:
        raise GenerationError(
            f"{count} unique pairs needed but only {total} exist; use repeat mode"
        )
    else:
        picks = rng.sample(range(total), count)
    return [(p // len(TITLES), p % len(TITLES)) for p in picks]


def make_near(rng: random.Random, source: Draft, changed: int | None) -> Draft:
    near = copy_of(source, "near_duplicate", source.age)
    twins = rng.sample(range(4), rng.randrange(1, 3))
    for slot in twins:
        index, _ = near.fillers[slot]
        near.fillers[slot] = (index, 1)
    near.extra = rng.choice(BOILERPLATE)
    if changed is not None:
        word = CHANGE_WORDS[changed % len(CHANGE_WORDS)]
        if changed % 2 == 0:
            near.title = f"{word} {near.title}"
        else:
            near.company = f"{near.company} {word}"
        near.expected_miss = True
        near.outcome = "keep"
    return near


def build_drafts(
    rng: random.Random, n: int, counts: Counts, repeat: bool
) -> list[Draft]:
    copies = counts.exact + counts.near + counts.repost
    fixed = counts.stale + counts.boundary + 2 * counts.hard_pairs
    background = n - copies - fixed
    if n < MIN_POSTINGS or background < copies:
        raise GenerationError(f"n={n} is too small, the minimum is {MIN_POSTINGS}")
    pairs = draw_pairs(rng, n - copies - counts.hard_pairs, repeat)
    where = iter(pairs)
    drafts: list[Draft] = []
    originals = []
    for i in range(background):
        age = rng.randint(1 if i < copies else 0, STALE_LIMIT_DAYS)
        draft = new_draft(rng, "background", next(where), age, rng.choice(LOCATIONS))
        drafts.append(draft)
        if i < copies:
            originals.append(draft)
    for i in range(counts.stale):
        age = 61 if i == 0 else rng.randint(61, MAX_STALE_AGE)
        drafts.append(new_draft(rng, "stale", next(where), age, rng.choice(LOCATIONS)))
    for _ in range(counts.boundary):
        age = STALE_LIMIT_DAYS
        drafts.append(
            new_draft(rng, "boundary_60", next(where), age, rng.choice(LOCATIONS))
        )
    for _ in range(counts.hard_pairs):
        pair = next(where)
        first = rng.choice(LOCATIONS)
        second = rng.choice([x for x in LOCATIONS if x != first])
        one = new_draft(rng, "hard_negative", pair, rng.randint(0, 60), first)
        two = new_draft(rng, "hard_negative", pair, rng.randint(0, 60), second)
        one.partner, two.partner = two, one
        drafts += [one, two]
    cursor = 0
    for _ in range(counts.exact):
        drafts.append(
            copy_of(originals[cursor], "exact_duplicate", originals[cursor].age)
        )
        cursor += 1
    for i in range(counts.near):
        changed = i if i < counts.miss else None
        drafts.append(make_near(rng, originals[cursor], changed))
        cursor += 1
    for _ in range(counts.repost):
        source = originals[cursor]
        drafts.append(copy_of(source, "repost", rng.randint(0, source.age - 1)))
        cursor += 1
    return drafts


def generate(
    seed: int, n: int, as_of: date = DEFAULT_AS_OF, repeat: bool = False
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
    if as_of < EARLIEST_AS_OF:
        raise GenerationError(f"as_of must not be before {EARLIEST_AS_OF}")
    rng = random.Random(seed)
    drafts = build_drafts(rng, n, planted_counts(n), repeat)
    rng.shuffle(drafts)
    for number, draft in enumerate(drafts, start=1):
        draft.ident = f"synthetic-{number:06d}"
    postings: list[dict[str, object]] = []
    labels: list[dict[str, object]] = []
    entries: list[dict[str, object]] = []
    for d in drafts:
        postings.append(
            {
                "id": d.ident,
                "title": d.title,
                "company": d.company,
                "location": d.location,
                "posted_date": (as_of - timedelta(days=d.age)).isoformat(),
                "source": "synthetic",
                "url": f"https://example.com/jobs/{d.ident}",
                "description": describe(d),
            }
        )
        labels.append({"id": d.ident, **d.labels})
        other = d.original or d.partner
        entries.append(
            {
                "id": d.ident,
                "family": d.family,
                "case": d.case,
                "original": other.ident if other else None,
                "age_days": d.age,
                "expected_miss": d.expected_miss,
                "expected_outcome": d.outcome,
                "expected_stale": d.age > STALE_LIMIT_DAYS,
            }
        )
    plan: dict[str, object] = {"as_of": as_of.isoformat(), "postings": entries}
    return postings, labels, plan


def write_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    lines = [json.dumps(r, ensure_ascii=False) + "\n" for r in rows]
    path.write_text("".join(lines), encoding="utf-8", newline="\n")


def write_dataset(
    out: Path, seed: int, n: int, as_of: date = DEFAULT_AS_OF, repeat: bool = False
) -> None:
    postings, labels, plan = generate(seed, n, as_of, repeat)
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "postings.jsonl", postings)
    write_jsonl(out / "labels.jsonl", labels)
    text = json.dumps(plan, ensure_ascii=False, indent=1) + "\n"
    (out / "plan.json").write_text(text, encoding="utf-8", newline="\n")
    write_notice(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="postings_pipeline.generate")
    parser.add_argument("--seed", type=int, default=EVAL_SEED)
    parser.add_argument("--n", type=int, default=EVAL_SIZE)
    parser.add_argument("--as-of", type=date.fromisoformat, default=DEFAULT_AS_OF)
    parser.add_argument("--repeat", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        write_dataset(args.out, args.seed, args.n, args.as_of, args.repeat)
    except GenerationError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(
            f"error: cannot write the output: {os_message(error)}",
            file=sys.stderr,
        )
        return 1
    print(f"wrote {args.n} postings to {plain(str(args.out))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
