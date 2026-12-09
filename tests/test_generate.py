import json
import os
import random
import subprocess
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from postings_pipeline import generate, words
from postings_pipeline.generate import Counts, GenerationError, planted_counts
from postings_pipeline.notice import NOTICE_TEXT
from postings_pipeline.schema import RAW_FIELDS, validate_record

AS_OF = date(2026, 6, 30)


def read_lines(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


@pytest.fixture(scope="module")
def eval_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("eval")
    generate.write_dataset(out, generate.EVAL_SEED, generate.EVAL_SIZE)
    return out


def load(out: Path) -> tuple[list[Any], list[Any], dict[str, Any]]:
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    return read_lines(out / "postings.jsonl"), read_lines(out / "labels.jsonl"), plan


def test_planted_counts_for_eval_size() -> None:
    assert planted_counts(500) == Counts(25, 25, 5, 20, 20, 5, 10)
    assert planted_counts(20) == Counts(1, 2, 1, 1, 2, 1, 1)


def test_files_and_notice(eval_run: Path) -> None:
    names = sorted(p.name for p in eval_run.iterdir())
    assert names == ["NOTICE.txt", "labels.jsonl", "plan.json", "postings.jsonl"]
    assert (eval_run / "NOTICE.txt").read_text(encoding="utf-8") == NOTICE_TEXT


def test_same_seed_gives_same_bytes(tmp_path: Path, eval_run: Path) -> None:
    again = tmp_path / "again"
    generate.write_dataset(again, generate.EVAL_SEED, generate.EVAL_SIZE)
    for name in ["postings.jsonl", "labels.jsonl", "plan.json", "NOTICE.txt"]:
        assert (again / name).read_bytes() == (eval_run / name).read_bytes()


def test_other_seed_gives_other_bytes(tmp_path: Path, eval_run: Path) -> None:
    generate.write_dataset(tmp_path, generate.TUNING_SEED, generate.EVAL_SIZE)
    other = (tmp_path / "postings.jsonl").read_bytes()
    assert other != (eval_run / "postings.jsonl").read_bytes()


def test_every_record_validates(eval_run: Path) -> None:
    postings, labels, _ = load(eval_run)
    assert len(postings) == 500
    assert len(labels) == 500
    for posting, label in zip(postings, labels, strict=True):
        assert posting["id"] == label["id"]
        assert tuple(posting) == RAW_FIELDS
        full = {**posting, **{k: v for k, v in label.items() if k != "id"}}
        assert validate_record(full) == []


def test_ids_and_urls(eval_run: Path) -> None:
    postings, _, _ = load(eval_run)
    assert [p["id"] for p in postings] == [f"synthetic-{i:06d}" for i in range(1, 501)]
    for p in postings:
        assert p["url"] == f"https://example.com/jobs/{p['id']}"
        assert p["source"] == "synthetic"


def test_plan_fields_and_counts(eval_run: Path) -> None:
    postings, _, plan = load(eval_run)
    entries = plan["postings"]
    assert plan["as_of"] == AS_OF.isoformat()
    assert [e["id"] for e in entries] == [p["id"] for p in postings]
    keys = [
        "id", "family", "case", "original", "age_days", "expected_miss",
        "expected_outcome", "expected_stale",
    ]  # fmt: skip
    for e in entries:
        assert list(e) == keys
    cases = Counter(e["case"] for e in entries)
    assert cases["exact_duplicate"] == 25
    assert cases["near_duplicate"] == 25
    assert cases["repost"] == 20
    assert cases["stale"] == 20
    assert cases["boundary_60"] == 5
    assert cases["hard_negative"] == 20
    assert cases["background"] == 500 - 25 - 25 - 20 - 20 - 5 - 20
    assert sum(1 for e in entries if e["expected_miss"]) == 5
    assert {e["family"] for e in entries} == {"A", "H"}


def test_ages_and_dates(eval_run: Path) -> None:
    postings, _, plan = load(eval_run)
    as_of = date.fromisoformat(plan["as_of"])
    ages = {}
    for p, e in zip(postings, plan["postings"], strict=True):
        age = (as_of - date.fromisoformat(p["posted_date"])).days
        assert age == e["age_days"]
        ages[e["id"]] = age
        if e["case"] == "stale":
            assert age >= 61
        else:
            assert 0 <= age <= 60
        assert e["expected_stale"] == (age > 60)
        if e["case"] == "boundary_60":
            assert age == 60
    values = [e["age_days"] for e in plan["postings"]]
    assert 60 in values
    assert 61 in values
    assert sum(1 for e in plan["postings"] if e["expected_stale"]) == 20
    assert sum(1 for v in values if v == 60) >= 5
    assert sum(1 for v in values if v == 61) >= 1


def test_copy_rules(eval_run: Path) -> None:
    postings, labels, plan = load(eval_run)
    by_id = {p["id"]: p for p in postings}
    label_of = {x["id"]: x for x in labels}
    seen: set[str] = set()
    checked = Counter[str]()
    for e in plan["postings"]:
        case = e["case"]
        if case not in {"exact_duplicate", "near_duplicate", "repost"}:
            continue
        checked[case] += 1
        copy, source = by_id[e["id"]], by_id[e["original"]]
        assert e["original"] not in seen
        seen.add(e["original"])
        assert plan_entry(plan, e["original"])["case"] == "background"
        assert {**label_of[e["id"]], "id": 0} == {**label_of[e["original"]], "id": 0}
        assert copy["id"] != source["id"]
        if case == "exact_duplicate":
            assert copy["posted_date"] == source["posted_date"]
            assert copy["description"] == source["description"]
            assert copy["title"] == source["title"]
            assert e["expected_outcome"] == "exact duplicate"
        if case == "repost":
            assert copy["posted_date"] > source["posted_date"]
            assert copy["posted_date"] <= plan["as_of"]
            assert copy["description"] == source["description"]
            assert e["expected_outcome"] == "repost"
        if case == "near_duplicate":
            assert copy["posted_date"] == source["posted_date"]
            assert copy["description"] != source["description"]
            changed = (copy["title"], copy["company"]) != (
                source["title"],
                source["company"],
            )
            assert changed == e["expected_miss"]
            expected = "keep" if changed else "near duplicate"
            assert e["expected_outcome"] == expected
    assert checked == {"exact_duplicate": 25, "near_duplicate": 25, "repost": 20}


def plan_entry(plan: dict[str, Any], ident: str) -> dict[str, Any]:
    found = [e for e in plan["postings"] if e["id"] == ident]
    assert len(found) == 1
    entry: dict[str, Any] = found[0]
    return entry


def test_near_duplicate_misses_use_change_words(eval_run: Path) -> None:
    postings, _, plan = load(eval_run)
    by_id = {p["id"]: p for p in postings}
    base = set(words.COMPANIES) | set(words.TITLES)
    misses = [e for e in plan["postings"] if e["expected_miss"]]
    assert len(misses) == 5
    for e in misses:
        copy = by_id[e["id"]]
        text = {copy["title"], copy["company"]}
        assert len(text - base) == 1
        (changed,) = text - base
        assert any(w in changed.split() for w in words.CHANGE_WORDS)


def test_pairs_unique_apart_from_hard_negative_couples(eval_run: Path) -> None:
    postings, _, plan = load(eval_run)
    by_id = {p["id"]: p for p in postings}
    copies = {"exact_duplicate", "near_duplicate", "repost"}
    pairs = Counter(
        (by_id[e["id"]]["company"], by_id[e["id"]]["title"])
        for e in plan["postings"]
        if e["case"] not in copies
    )
    hard = {
        (by_id[e["id"]]["company"], by_id[e["id"]]["title"])
        for e in plan["postings"]
        if e["case"] == "hard_negative"
    }
    assert len(hard) == 10
    for pair, count in pairs.items():
        assert count == (2 if pair in hard else 1)
    for pair in hard:
        assert pair[0] in words.COMPANIES
        assert pair[1] in words.TITLES


def test_hard_negatives_differ(eval_run: Path) -> None:
    postings, labels, plan = load(eval_run)
    by_id = {p["id"]: p for p in postings}
    entries = [e for e in plan["postings"] if e["case"] == "hard_negative"]
    assert len(entries) == 20
    for e in entries:
        mine, other = by_id[e["id"]], by_id[e["original"]]
        assert plan_entry(plan, e["original"])["original"] == e["id"]
        assert (mine["company"], mine["title"]) == (other["company"], other["title"])
        assert mine["location"] != other["location"]
        assert mine["description"] != other["description"]
        assert e["expected_outcome"] == "keep"
        assert e["expected_miss"] is False


def test_families_use_their_own_phrasing(eval_run: Path) -> None:
    postings, _, plan = load(eval_run)
    seen = Counter[str]()
    for p, e in zip(postings, plan["postings"], strict=True):
        text = p["description"]
        if e["family"] == "A":
            assert "Work mode: " in text
            assert "Level: " in text
            seen["A"] += 1
        else:
            assert "Work mode: " not in text
            assert "Level: " not in text
            assert "-level position." in text
            seen["H"] += 1
    assert seen["A"] > 100
    assert seen["H"] > 100


def test_salary_text_matches_labels() -> None:
    postings, labels, plan = generate.generate(1, 500)
    with_salary = 0
    without = 0
    for p, label, e in zip(postings, labels, plan["postings"], strict=True):
        text = str(p["description"])
        if label["salary_min"] is None:
            without += 1
            assert label["currency"] == "USD"
            assert "Salary:" not in text
            assert "pay band" not in text
        else:
            with_salary += 1
            low = int(str(label["salary_min"])) // 1000
            if e["family"] == "A":
                assert f"{low},000" in text
            else:
                assert f"is {low}k to " in text
    assert with_salary > 200
    assert without > 50


def test_too_few_pairs_gives_clean_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(generate, "COMPANIES", ("A", "B"))
    monkeypatch.setattr(generate, "TITLES", ("x", "y", "z"))
    with pytest.raises(
        GenerationError,
        match=r"^\d+ unique pairs needed but only 6 exist; use repeat mode$",
    ):
        generate.generate(1, 40)
    postings, _, _ = generate.generate(1, 40, repeat=True)
    assert len(postings) == 40


def test_repeat_mode_allows_more_than_the_product() -> None:
    postings, _, _ = generate.generate(3, 2000, repeat=True)
    pairs = {(p["company"], p["title"]) for p in postings}
    assert len(postings) == 2000
    assert len(pairs) < 2000


def test_full_product_fits_without_repeat() -> None:
    product = len(words.COMPANIES) * len(words.TITLES)
    rng = random.Random(1)
    pairs = generate.draw_pairs(rng, product, repeat=False)
    assert len(set(pairs)) == product
    with pytest.raises(
        GenerationError, match="50001 unique pairs needed but only 50000 exist"
    ):
        generate.draw_pairs(rng, product + 1, repeat=False)


@pytest.mark.parametrize("n", [0, 19])
def test_too_small_run_is_refused(n: int) -> None:
    with pytest.raises(
        GenerationError, match=rf"^n={n} is too small, the minimum is 20$"
    ):
        generate.generate(1, n)


def test_smallest_run_works() -> None:
    postings, _, plan = generate.generate(1, 20)
    assert len(postings) == 20
    cases = Counter(e["case"] for e in plan["postings"])
    assert cases["boundary_60"] == 1
    assert cases["stale"] == 2


def test_as_of_range_edges() -> None:
    low = generate.EARLIEST_AS_OF
    postings, _, plan = generate.generate(1, 40, as_of=low)
    assert plan["as_of"] == "1900-01-01"
    oldest = max(e["age_days"] for e in plan["postings"])
    assert oldest >= 61
    earliest = min(p["posted_date"] for p in postings)
    assert earliest == (low - timedelta(days=oldest)).isoformat()
    assert earliest < "1900-01-01"
    high = date(9999, 12, 31)
    postings, _, plan = generate.generate(1, 40, as_of=high)
    assert plan["as_of"] == "9999-12-31"
    assert max(p["posted_date"] for p in postings) <= "9999-12-31"
    before = low - timedelta(days=1)
    with pytest.raises(GenerationError, match=r"^as_of must not be before 1900-01-01$"):
        generate.generate(1, 40, as_of=before)


def test_cli_escapes_the_folder_it_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "a\nb"
    assert generate.main(["--n", "30", "--out", str(out)]) == 0
    assert capsys.readouterr().out == f"wrote 30 postings to {tmp_path}/a\\nb\n"


def test_cli_writes_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "nested" / "run"
    code = generate.main(
        ["--seed", "5", "--n", "30", "--as-of", "2026-01-31", "--out", str(out)]
    )
    assert code == 0
    assert "wrote 30 postings" in capsys.readouterr().out
    postings, _, plan = load(out)
    assert len(postings) == 30
    assert plan["as_of"] == "2026-01-31"


def test_cli_reports_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = generate.main(["--n", "5", "--out", str(tmp_path / "x")])
    assert code == 1
    captured = capsys.readouterr()
    assert captured.err == "error: n=5 is too small, the minimum is 20\n"
    assert captured.out == ""
    assert not (tmp_path / "x").exists()


def test_cli_reports_a_write_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    code = generate.main(["--n", "30", "--out", str(blocker / "run")])
    assert code == 1
    captured = capsys.readouterr()
    assert captured.err == "error: cannot write the output: Not a directory\n"
    assert captured.out == ""


@settings(max_examples=25, deadline=None)
@given(seed=st.integers(0, 10**9), n=st.integers(20, 90))
def test_generator_properties(seed: int, n: int) -> None:
    one = generate.generate(seed, n)
    two = generate.generate(seed, n)
    assert one == two
    postings, labels, plan = one
    assert len(postings) == n
    counts = planted_counts(n)
    entries = plan["postings"]
    cases = Counter(e["case"] for e in entries)
    assert cases["exact_duplicate"] == counts.exact
    assert cases["near_duplicate"] == counts.near
    assert cases["repost"] == counts.repost
    assert cases["stale"] == counts.stale
    assert cases["boundary_60"] == counts.boundary
    assert cases["hard_negative"] == 2 * counts.hard_pairs
    for p, label, e in zip(postings, labels, entries, strict=True):
        full = {**p, **{k: v for k, v in label.items() if k != "id"}}
        assert validate_record(full) == []
        if e["case"] == "stale":
            assert e["age_days"] >= 61
        else:
            assert 0 <= e["age_days"] <= 60
    ages = [e["age_days"] for e in entries]
    assert 60 in ages
    assert 61 in ages


def run_cli(out: Path, hash_seed: str) -> None:
    env = {**os.environ, "PYTHONHASHSEED": hash_seed}
    subprocess.run(
        [
            sys.executable,
            "-m",
            "postings_pipeline.generate",
            "--n",
            "60",
            "--out",
            str(out),
        ],
        check=True,
        capture_output=True,
        env=env,
    )


def test_output_is_byte_equal_under_two_hash_seeds(tmp_path: Path) -> None:
    first = tmp_path / "one"
    second = tmp_path / "two"
    run_cli(first, "1")
    run_cli(second, "2")
    names = sorted(p.name for p in first.iterdir())
    assert names == ["NOTICE.txt", "labels.jsonl", "plan.json", "postings.jsonl"]
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_default_run_matches_the_eval_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert generate.main(["--out", str(tmp_path)]) == 0
    assert "wrote 500 postings" in capsys.readouterr().out
    postings, labels, plan = load(tmp_path)
    assert len(postings) == 500
    assert len(labels) == 500
    cases = Counter(entry["case"] for entry in plan["postings"])
    assert cases["exact_duplicate"] == 25
    assert cases["near_duplicate"] == 25
    assert cases["repost"] == 20
    assert cases["stale"] == 20
    assert cases["boundary_60"] == 5
    assert cases["hard_negative"] == 20
    misses = [e for e in plan["postings"] if e["expected_miss"]]
    assert len(misses) == 5
