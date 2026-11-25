import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "posting.schema.json"

RAW_FIELDS = (
    "id",
    "title",
    "company",
    "location",
    "posted_date",
    "source",
    "url",
    "description",
)
LABEL_FIELDS = (
    "remote_policy",
    "seniority",
    "salary_min",
    "salary_max",
    "currency",
    "skills",
    "years_experience",
)


def load_schema() -> dict[str, Any]:
    text = SCHEMA_PATH.read_text(encoding="utf-8")
    schema: dict[str, Any] = json.loads(text)
    return schema


_VALIDATOR = Draft202012Validator(load_schema(), format_checker=FormatChecker())


def salary_errors(low: object, high: object) -> list[str]:
    if (low is None) != (high is None):
        return ["salary: salary_min and salary_max must both be null or both set"]
    if isinstance(low, int) and isinstance(high, int) and low > high:
        return ["salary: salary_min must not be above salary_max"]
    return []


def validate_record(record: dict[str, Any]) -> list[str]:
    errors = []
    for error in _VALIDATOR.iter_errors(record):
        path = "/".join(str(p) for p in error.absolute_path) or "(record)"
        errors.append(f"{path}: {error.message}")
    errors += salary_errors(record.get("salary_min"), record.get("salary_max"))
    return sorted(errors)
