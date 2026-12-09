import json
import re
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline import generate
from postings_pipeline.cache import Cache
from postings_pipeline.evaluate import (
    Counts,
    Prediction,
    clean_value,
    evaluate,
    format_scores,
    main,
    salary_value,
    score,
)
from postings_pipeline.extract import Extractor
from postings_pipeline.load import LoadError, load_labels, load_postings
from postings_pipeline.normalize import clean_text
from postings_pipeline.provider import FakeProvider

LABELS: dict[str, dict[str, object]] = {
    "p1": {
        "remote_policy": "remote",
        "seniority": "senior",
        "salary_min": 100000,
        "salary_max": 120000,
        "currency": "USD",
        "skills": ["python", "sql"],
        "years_experience": 5,
    },
    "p2": {
        "remote_policy": "onsite",
        "seniority": "junior",
        "salary_min": None,
        "salary_max": None,
        "currency": "USD",
        "skills": ["excel"],
        "years_experience": None,
    },
    "p3": {
        "remote_policy": "hybrid",
        "seniority": "mid",
        "salary_min": 50000,
        "salary_max": 60000,
        "currency": "EUR",
        "skills": ["sql", "r"],
        "years_experience": 2,
    },
}
PREDICTIONS: dict[str, Prediction] = {
    "p1": {
        "remote_policy": "Remote",
        "seniority": "senior",
        "salary_min": "$100k",
        "salary_max": "120,000",
        "currency": "USD",
        "skills": ["Python", "sql", "dbt"],
        "years_experience": 5,
    },
    "p2": {
        "remote_policy": "remote",
        "seniority": "junior",
        "salary_min": None,
        "salary_max": None,
        "currency": "USD",
        "skills": ["excel"],
        "years_experience": 3,
    },
    "p3": None,
}


def test_hand_derived_table() -> None:
    result = score(PREDICTIONS, LABELS, ["p1", "p2", "p3"])
    assert (result.total, result.failed) == (3, 1)
    expected = {
        "remote_policy": Counts(3, 1, 2, 3, 1),
        "seniority": Counts(3, 2, 2, 3, 2),
        "salary_min": Counts(3, 2, 1, 2, 1),
        "salary_max": Counts(3, 2, 1, 2, 1),
        "currency": Counts(3, 2, 2, 3, 2),
        "years_experience": Counts(3, 1, 2, 2, 1),
        "skills": Counts(3, 1, 4, 5, 3),
    }
    assert result.fields == expected
    assert result.fields["remote_policy"].precision() == 1 / 2
    assert result.fields["remote_policy"].recall() == 1 / 3
    assert result.fields["remote_policy"].exact_rate() == 1 / 3
    assert result.fields["skills"].precision() == 3 / 4
    assert result.fields["skills"].recall() == 3 / 5


def test_ids_pick_the_postings_scored() -> None:
    result = score(PREDICTIONS, LABELS, ["p1"])
    assert result.total == 1
    assert result.failed == 0
    assert result.fields["skills"] == Counts(1, 0, 3, 2, 2)
    assert result.fields["seniority"] == Counts(1, 1, 1, 1, 1)


def test_missing_prediction_counts_as_failed() -> None:
    result = score({}, LABELS, ["p1", "p2"])
    assert result.failed == 2
    assert result.fields["currency"] == Counts(2, 0, 0, 2, 0)
    assert result.fields["salary_min"] == Counts(2, 1, 0, 1, 0)


def test_empty_denominators_give_none() -> None:
    result = score({}, LABELS, [])
    assert result.total == 0
    assert result.fields["skills"].precision() is None
    assert result.fields["skills"].recall() is None
    assert result.fields["skills"].exact_rate() is None


def test_null_label_with_null_prediction_is_correct_but_not_counted() -> None:
    result = score({"p2": PREDICTIONS["p2"]}, LABELS, ["p2"])
    salary = result.fields["salary_min"]
    assert (salary.exact, salary.predicted, salary.labeled, salary.correct) == (
        1,
        0,
        0,
        0,
    )


def test_salary_text_equals_integer() -> None:
    assert salary_value("$120k") == 120000
    assert salary_value("120K") == 120000
    assert salary_value("120,000") == 120000
    assert salary_value("€50,000") == 50000
    assert salary_value(" £ 1.5k ") == 1500
    assert salary_value(120000) == 120000
    assert salary_value("120000") == 120000
    assert salary_value("1.5") == "1.5"
    assert salary_value("a lot") == "a lot"
    assert salary_value(None) is None
    assert salary_value(True) is True


def test_clean_value_rules() -> None:
    assert clean_value("seniority", "  <b>Senior</b> ") == "senior"
    assert clean_value("salary_min", "$90k") == 90000
    assert clean_value("years_experience", 4) == 4
    assert clean_value("years_experience", None) is None


@given(st.integers(min_value=0, max_value=10**9))
def test_salary_integer_text_round_trips(number: int) -> None:
    assert salary_value(f"{number:,}") == number
    assert salary_value(str(number)) == number


def test_format_has_every_field_and_na() -> None:
    text = format_scores("demo", score(PREDICTIONS, LABELS, ["p1", "p2", "p3"]))
    lines = text.split("\n")
    assert lines[0] == "demo: 3 postings, 1 failed"
    assert [line.split()[0] for line in lines[2:]] == [
        "remote_policy",
        "seniority",
        "salary_min",
        "salary_max",
        "currency",
        "skills",
        "years_experience",
    ]
    assert lines[2].split() == ["remote_policy", "0.333", "0.500", "0.333"]
    assert lines[7].split() == ["skills", "-", "0.750", "0.600"]
    empty = format_scores("none", score({}, LABELS, []))
    assert empty.split("\n")[2].split() == ["remote_policy", "n/a", "n/a", "n/a"]


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("eval")
    generate.write_dataset(path, generate.EVAL_SEED, generate.EVAL_SIZE)
    return path


def plan_counts(folder: Path) -> dict[str, int]:
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    counts = {"A": 0, "H": 0}
    for entry in plan["postings"]:
        counts[entry["family"]] += 1
    return counts


def rows(text: str, title: str) -> dict[str, list[str]]:
    block = text.split("\n\n")[
        [b.split(":")[0] for b in text.split("\n\n")].index(title)
    ]
    return {line.split()[0]: line.split()[1:] for line in block.split("\n")[2:]}


def oracle_extractor(folder: Path, bad: bool = False) -> Extractor:
    labels = load_labels(folder)
    replies = []
    for ident in sorted(labels):
        fields: dict[str, Any] = {k: v for k, v in labels[ident].items() if k != "id"}
        if bad:
            fields["seniority"] = "boss"
        replies.append(json.dumps(fields))
    return Extractor(FakeProvider(replies * (3 if bad else 1)), "oracle")


def test_regex_family_a_is_scored_apart_from_family_h(folder: Path) -> None:
    text = evaluate(folder)
    counts = plan_counts(folder)
    assert counts["A"] > 0 and counts["H"] > 0
    assert f"regex, family A: {counts['A']} postings, 0 failed" in text
    assert f"regex, family H: {counts['H']} postings, 0 failed" in text
    first = rows(text, "regex, family A")
    held = rows(text, "regex, family H")
    assert first["remote_policy"] == ["1.000", "1.000", "1.000"]
    assert first["skills"] == ["-", "1.000", "1.000"]
    assert held["remote_policy"] == ["0.000", "n/a", "0.000"]
    assert held["skills"] == ["-", "n/a", "0.000"]
    assert held["years_experience"][2] == "0.000"


def test_oracle_provider_scores_one_everywhere(folder: Path) -> None:
    text = evaluate(folder, {"oracle": oracle_extractor(folder)})
    for family in ("A", "H"):
        table = rows(text, f"oracle, family {family}")
        assert len(table) == 7
        for key, values in table.items():
            assert values[1:] == ["1.000", "1.000"], key


def test_failing_provider_lowers_recall_and_counts_failures(folder: Path) -> None:
    extractor = oracle_extractor(folder, bad=True)
    text = evaluate(folder, {"bad": extractor})
    counts = plan_counts(folder)
    assert f"bad, family A: {counts['A']} postings, {counts['A']} failed" in text
    assert f"bad, family H: {counts['H']} postings, {counts['H']} failed" in text
    assert rows(text, "bad, family H")["seniority"] == ["0.000", "n/a", "0.000"]
    assert extractor.model_calls == 3 * 500


def test_cached_provider_makes_no_second_pass_of_calls(folder: Path) -> None:
    labels = load_labels(folder)
    fake = oracle_extractor(folder)
    fake.cache = Cache(":memory:")
    evaluate(folder, {"oracle": fake})
    first_calls = fake.model_calls
    again = Extractor(FakeProvider([]), "oracle", fake.cache)
    evaluate(folder, {"oracle": again})
    texts = {clean_text(str(p["description"])) for p in load_postings(folder)}
    assert len(texts) < len(labels)
    assert first_calls == len(texts)
    assert again.model_calls == 0
    assert again.cache_hits == 500


def test_evaluate_rejects_posting_without_label(folder: Path, tmp_path: Path) -> None:
    for name in ("postings.jsonl", "plan.json"):
        (tmp_path / name).write_bytes((folder / name).read_bytes())
    lines = (folder / "labels.jsonl").read_text(encoding="utf-8").split("\n")
    (tmp_path / "labels.jsonl").write_text("\n".join(lines[1:]), encoding="utf-8")
    first = json.loads(lines[0])["id"]
    with pytest.raises(
        LoadError,
        match="^" + re.escape(f"{first}: missing from labels.jsonl or plan.json") + "$",
    ):
        evaluate(tmp_path)


def test_an_odd_id_without_a_label_is_escaped(folder: Path, tmp_path: Path) -> None:
    for name in ("labels.jsonl", "plan.json"):
        (tmp_path / name).write_bytes((folder / name).read_bytes())
    lines = (folder / "postings.jsonl").read_text(encoding="utf-8").split("\n")
    row = json.loads(lines[0])
    row["id"] = "a\nb"
    lines[0] = json.dumps(row)
    (tmp_path / "postings.jsonl").write_text("\n".join(lines), encoding="utf-8")
    message = "a\\nb: missing from labels.jsonl or plan.json"
    with pytest.raises(LoadError, match="^" + re.escape(message) + "$"):
        evaluate(tmp_path)


def test_main_prints_both_families(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(folder)]) == 0
    out = capsys.readouterr().out
    assert "regex, family A" in out
    assert "regex, family H" in out


def test_main_reports_load_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path)]) == 1
    assert capsys.readouterr().err == "error: postings.jsonl: cannot read file\n"


def test_script_header_defines_the_metrics() -> None:
    header = (Path(__file__).resolve().parents[1] / "scripts" / "eval.py").read_text(
        encoding="utf-8"
    )
    for phrase in (
        "Precision is correct non-null predictions over non-null predictions",
        "Recall is correct non-null predictions over non-null labels",
        "micro precision and recall",
        '"$120k" equals 120000',
        "all-null predictions",
    ):
        assert phrase in header
