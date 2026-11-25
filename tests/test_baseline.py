from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline.baseline import regex_extract
from postings_pipeline.templates import (
    remote_sentence,
    salary_sentence,
    seniority_sentence,
    skills_sentence,
    years_sentence,
)

EMPTY: dict[str, Any] = {
    "remote_policy": None,
    "seniority": None,
    "salary_min": None,
    "salary_max": None,
    "currency": "USD",
    "skills": [],
    "years_experience": None,
}


def test_nothing_found_gives_nulls_and_usd() -> None:
    assert regex_extract("A plain sentence.") == EMPTY
    assert regex_extract("") == EMPTY


def test_remote_policy() -> None:
    assert regex_extract("x Work mode: hybrid. y")["remote_policy"] == "hybrid"
    assert regex_extract("Work mode: remote.")["remote_policy"] == "remote"
    assert regex_extract("Work mode: onsite.")["remote_policy"] == "onsite"
    assert regex_extract("Work mode: moon.")["remote_policy"] is None


def test_seniority() -> None:
    assert regex_extract("Level: Senior.")["seniority"] == "senior"
    assert regex_extract("Level: Mid.")["seniority"] == "mid"
    assert regex_extract("Level: Boss.")["seniority"] is None


def test_years() -> None:
    assert regex_extract("Requires 7+ years of experience.")["years_experience"] == 7
    assert regex_extract("Requires 0+ years of experience.")["years_experience"] == 0
    assert regex_extract("Requires 12+ years of experience.")["years_experience"] == 12
    assert regex_extract("Requires many years.")["years_experience"] is None


def test_skills_are_lowercase_sorted_and_unique() -> None:
    found = regex_extract("Skills: SQL, Python, power bi, sql.")["skills"]
    assert found == ["power bi", "python", "sql"]
    assert regex_extract("Skills: r, go.")["skills"] == ["go", "r"]


def test_salary_and_currency() -> None:
    found = regex_extract("Salary: $120,000 to $145,000 per year.")
    assert (found["salary_min"], found["salary_max"], found["currency"]) == (
        120000,
        145000,
        "USD",
    )
    found = regex_extract("Salary: €50,000 to €60,500 per year.")
    assert (found["salary_min"], found["salary_max"], found["currency"]) == (
        50000,
        60500,
        "EUR",
    )
    assert regex_extract("Salary: £40,000 to £45,000 per year.")["currency"] == "GBP"


def test_salary_without_both_numbers_is_ignored() -> None:
    found = regex_extract("Salary: $120,000 per year.")
    assert found["salary_min"] is None
    assert found["currency"] == "USD"


def test_html_and_spacing_are_cleaned_first() -> None:
    found = regex_extract("<p>Work mode:\n  remote.</p>")
    assert found["remote_policy"] == "remote"


def test_reads_family_a_template_sentences() -> None:
    text = " ".join(
        [
            remote_sentence("A", "hybrid"),
            seniority_sentence("A", "staff"),
            str(years_sentence("A", 4)),
            skills_sentence("A", ["python", "sql"]),
            str(salary_sentence("A", 80000, 95000, "GBP")),
        ]
    )
    assert regex_extract(text) == {
        "remote_policy": "hybrid",
        "seniority": "staff",
        "salary_min": 80000,
        "salary_max": 95000,
        "currency": "GBP",
        "skills": ["python", "sql"],
        "years_experience": 4,
    }


@given(st.text())
def test_never_raises_and_keeps_shape(text: str) -> None:
    found = regex_extract(text)
    assert set(found) == set(EMPTY)
    assert (found["salary_min"] is None) == (found["salary_max"] is None)
