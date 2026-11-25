import copy
import hashlib
import re
from pathlib import Path
from typing import Any

import pytest

from postings_pipeline.schema import (
    LABEL_FIELDS,
    RAW_FIELDS,
    SCHEMA_PATH,
    load_schema,
    validate_record,
)

ROOT = Path(__file__).resolve().parents[1]

GOOD: dict[str, Any] = {
    "id": "synthetic-000001",
    "title": "Billing Analyst",
    "company": "Alder Works",
    "location": "Austin, TX",
    "remote_policy": "hybrid",
    "seniority": "mid",
    "salary_min": 80000,
    "salary_max": 95000,
    "currency": "USD",
    "skills": ["python", "sql"],
    "years_experience": 3,
    "posted_date": "2026-06-01",
    "source": "synthetic",
    "url": "https://example.com/jobs/synthetic-000001",
    "description": "A short text.",
}

EXPECTED_TYPES = {
    "id": "string",
    "title": "string",
    "company": "string",
    "location": "string",
    "skills": "array",
    "posted_date": "string",
    "url": "string",
    "description": "string",
    "salary_min": ["integer", "null"],
    "salary_max": ["integer", "null"],
    "years_experience": ["integer", "null"],
}
EXPECTED_ENUMS = {
    "remote_policy": ["onsite", "hybrid", "remote"],
    "seniority": ["intern", "junior", "mid", "senior", "staff", "lead"],
    "currency": ["USD", "EUR", "GBP"],
    "source": ["synthetic", "greenhouse", "lever", "ashby"],
}
EXPECTED_REQUIRED = [
    "id", "title", "company", "location", "remote_policy", "seniority",
    "salary_min", "salary_max", "currency", "skills", "years_experience",
    "posted_date", "source", "url", "description",
]  # fmt: skip


def test_schema_structure() -> None:
    schema = load_schema()
    props = schema["properties"]
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert schema["required"] == EXPECTED_REQUIRED
    assert sorted(props) == sorted(EXPECTED_REQUIRED)
    for name, expected in EXPECTED_TYPES.items():
        assert props[name]["type"] == expected, name
    for name, expected in EXPECTED_ENUMS.items():
        assert props[name]["enum"] == expected, name
        assert "type" not in props[name], name
    assert props["posted_date"]["format"] == "date"
    assert props["url"]["format"] == "uri"
    assert props["id"]["pattern"] == "^[a-z0-9-]{8,64}$"
    assert props["title"]["maxLength"] == 200
    assert props["company"]["maxLength"] == 120
    assert props["location"]["maxLength"] == 120
    assert props["description"]["maxLength"] == 20000
    assert props["years_experience"]["maximum"] == 40
    assert props["salary_min"]["minimum"] == 0
    assert props["skills"]["uniqueItems"] is True
    assert props["skills"]["maxItems"] == 40
    assert props["skills"]["items"] == {
        "type": "string",
        "minLength": 1,
        "maxLength": 40,
    }


def test_field_groups_cover_schema() -> None:
    assert len(RAW_FIELDS) == 8
    assert len(LABEL_FIELDS) == 7
    assert sorted(RAW_FIELDS + LABEL_FIELDS) == sorted(EXPECTED_REQUIRED)


def test_recorded_hash_matches_file() -> None:
    data = (ROOT / "DATA.md").read_text(encoding="utf-8")
    found = re.findall(
        r"SHA-256 of schemas/posting\.schema\.json: ([0-9a-f]{64})", data
    )
    assert len(found) == 1
    digest = hashlib.sha256(SCHEMA_PATH.read_bytes()).hexdigest()
    assert found[0] == digest


def test_good_record_passes() -> None:
    assert validate_record(GOOD) == []


def test_null_salary_pair_and_null_years_pass() -> None:
    record = {**GOOD, "salary_min": None, "salary_max": None, "years_experience": None}
    assert validate_record(record) == []


def test_equal_salary_passes() -> None:
    assert validate_record({**GOOD, "salary_min": 5, "salary_max": 5}) == []


def test_salary_order_rule() -> None:
    errors = validate_record({**GOOD, "salary_min": 90, "salary_max": 80})
    assert errors == ["salary: salary_min must not be above salary_max"]


@pytest.mark.parametrize("missing", ["salary_min", "salary_max"])
def test_salary_pair_rule(missing: str) -> None:
    errors = validate_record({**GOOD, missing: None})
    assert errors == ["salary: salary_min and salary_max must both be null or both set"]


def test_missing_key_reported() -> None:
    record = copy.deepcopy(GOOD)
    del record["title"]
    errors = validate_record(record)
    assert errors == ["(record): 'title' is a required property"]


def test_extra_key_reported() -> None:
    errors = validate_record({**GOOD, "stale": True})
    assert len(errors) == 1
    assert "Additional properties" in errors[0]


@pytest.mark.parametrize(
    ("field", "value", "word"),
    [
        ("remote_policy", "office", "is not one of"),
        ("currency", "JPY", "is not one of"),
        ("source", "web", "is not one of"),
        ("posted_date", "2026-13-40", "is not a 'date'"),
        ("posted_date", "20260601", "is not a 'date'"),
        ("url", "not a uri", "is not a 'uri'"),
        ("url", "example.com/jobs/1", "is not a 'uri'"),
        ("id", "SHORT", "does not match"),
        ("title", "x" * 201, "is too long"),
        ("title", "", "should be non-empty"),
        ("years_experience", 41, "greater than the maximum"),
        ("salary_min", -1, "less than the minimum"),
        ("skills", ["a", "a"], "has non-unique elements"),
        ("salary_max", 1.5, "is not of type"),
    ],
)
def test_bad_values_reported(field: str, value: object, word: str) -> None:
    errors = validate_record({**GOOD, field: value})
    assert len(errors) >= 1
    assert any(e.startswith(f"{field}: ") and word in e for e in errors), errors
