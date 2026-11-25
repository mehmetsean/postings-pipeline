from typing import Any

GOOD = {
    "remote_policy": "hybrid",
    "seniority": "senior",
    "salary_min": 90000,
    "salary_max": 110000,
    "currency": "EUR",
    "skills": ["python", "sql"],
    "years_experience": 5,
}


def with_change(**changes: object) -> dict[str, Any]:
    return {**GOOD, **changes}
