import pytest

from postings_pipeline import templates as t


def test_join_and() -> None:
    assert t.join_and(["a"]) == "a"
    assert t.join_and(["a", "b"]) == "a and b"
    assert t.join_and(["a", "b", "c"]) == "a, b and c"


def test_family_a_sentences() -> None:
    assert t.remote_sentence("A", "hybrid") == "Work mode: hybrid."
    assert t.seniority_sentence("A", "senior") == "Level: Senior."
    assert t.years_sentence("A", 5) == "Requires 5+ years of experience."
    assert t.skills_sentence("A", ["sql", "python"]) == "Skills: sql, python."
    got = t.salary_sentence("A", 120000, 150000, "USD")
    assert got == "Salary: $120,000 to $150,000 per year."
    got = t.salary_sentence("A", 70000, 90000, "GBP")
    assert got == "Salary: £70,000 to £90,000 per year."


def test_family_h_sentences() -> None:
    assert t.remote_sentence("H", "remote") == "You can work from anywhere you like."
    assert t.remote_sentence("H", "onsite") == "You work from our office every day."
    assert t.seniority_sentence("H", "mid") == "This is a mid-level position."
    got = t.seniority_sentence("H", "intern")
    assert got == "This is an intern-level position."
    assert t.years_sentence("H", 0) == "You bring at least 0 years of hands-on work."
    got = t.skills_sentence("H", ["power bi", "sql", "dbt"])
    assert got == "You know your way around Power bi, Sql and Dbt."
    got = t.salary_sentence("H", 120000, 150000, "EUR")
    assert got == "The pay band is 120k to 150k EUR a year."


@pytest.mark.parametrize("family", ["A", "H"])
def test_missing_values_give_no_sentence(family: str) -> None:
    assert t.years_sentence(family, None) is None
    assert t.salary_sentence(family, None, None, "USD") is None
