import json
from pathlib import Path

from postings_pipeline.export import (
    BULK_NAME,
    STATIC_NAME,
    build_record,
    bulk_text,
    static_text,
    write_export,
)
from postings_pipeline.normalize import normalize
from postings_pipeline.notice import NOTICE_TEXT
from postings_pipeline.schema import validate_record

RAW: dict[str, object] = {
    "id": "synthetic-000007",
    "title": "Billing  Analyst",
    "company": "Alder Works, Inc.",
    "location": "SF",
    "posted_date": "2026-06-01",
    "source": "synthetic",
    "url": "https://example.com/jobs/7",
    "description": "<p>Join us &amp; grow</p>",
}
LABELS: dict[str, object] = {
    "id": "synthetic-000007",
    "remote_policy": "hybrid",
    "seniority": "senior",
    "salary_min": 100000,
    "salary_max": 120000,
    "currency": "EUR",
    "skills": ["SQL", "python", "sql"],
    "years_experience": 5,
}


def record(
    raw: dict[str, object] = RAW, labels: dict[str, object] = LABELS
) -> dict[str, object]:
    return build_record(normalize(raw), raw, labels)


def test_record_uses_clean_text_and_sorted_lowercase_skills() -> None:
    made = record()
    assert made["title"] == "Billing Analyst"
    assert made["company"] == "Alder Works"
    assert made["location"] == "San Francisco, CA"
    assert made["description"] == "Join us & grow"
    assert made["skills"] == ["python", "sql"]
    assert made["currency"] == "EUR"
    assert validate_record(made) == []


def test_record_holds_only_schema_fields() -> None:
    assert sorted(record()) == sorted(
        [
            "id",
            "title",
            "company",
            "location",
            "remote_policy",
            "seniority",
            "salary_min",
            "salary_max",
            "currency",
            "skills",
            "years_experience",
            "posted_date",
            "source",
            "url",
            "description",
        ]
    )


def test_currency_is_usd_when_salary_is_null() -> None:
    labels = {**LABELS, "salary_min": None, "salary_max": None, "currency": "EUR"}
    assert record(labels=labels)["currency"] == "USD"


def test_currency_stays_when_only_one_salary_is_set() -> None:
    labels = {**LABELS, "salary_min": None, "currency": "EUR"}
    assert record(labels=labels)["currency"] == "EUR"


def test_skills_that_are_not_text_pass_through_for_validation() -> None:
    made = record(labels={**LABELS, "skills": "sql"})
    assert made["skills"] == "sql"
    assert validate_record(made) != []


def test_bulk_file_alternates_action_and_document_lines() -> None:
    one = {"id": "synthetic-000001", "title": "Café"}
    two = {"id": "synthetic-000002", "title": "B"}
    text = bulk_text([one, two])
    lines = text.split("\n")
    assert lines[-1] == ""
    assert lines[:-1] == [
        '{"index":{"_id":"synthetic-000001"}}',
        '{"id":"synthetic-000001","title":"Café"}',
        '{"index":{"_id":"synthetic-000002"}}',
        '{"id":"synthetic-000002","title":"B"}',
    ]
    assert not text.endswith("\n\n")


def test_bulk_file_of_nothing_is_empty() -> None:
    assert bulk_text([]) == ""


def test_static_file_is_a_top_level_array() -> None:
    rows: list[dict[str, object]] = [{"id": "a"}, {"id": "b"}]
    text = static_text(rows)
    assert json.loads(text) == rows
    assert text.endswith("]\n")
    assert static_text([]) == "[]\n"


def test_write_export_makes_three_files(tmp_path: Path) -> None:
    write_export(tmp_path / "out", [record()])
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert names == ["NOTICE.txt", BULK_NAME, STATIC_NAME]
    notice = (tmp_path / "out" / "NOTICE.txt").read_text(encoding="utf-8")
    assert notice == NOTICE_TEXT
    bulk = (tmp_path / "out" / BULK_NAME).read_text(encoding="utf-8")
    assert len(bulk.split("\n")) == 3
