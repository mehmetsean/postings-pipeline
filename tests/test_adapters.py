import copy
import json
import re
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline import pipeline
from postings_pipeline.adapters import (
    READERS,
    AdapterError,
    as_rows,
    make_id,
    read_source,
)
from postings_pipeline.extract import regex_outcome
from postings_pipeline.notice import NOTICE_TEXT
from postings_pipeline.schema import RAW_FIELDS
from postings_pipeline.words import COMPANIES, TITLES

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ID_RULE = re.compile(r"^[a-z0-9-]{8,64}$")
COMPANY = {"greenhouse": COMPANIES[0], "lever": COMPANIES[1], "ashby": COMPANIES[2]}
NAMES = ("greenhouse", "lever", "ashby")
LEVER_ONE = "0a1b2c3d-0000-4000-8000-000000000001"
LEVER_TWO = "0a1b2c3d-0000-4000-8000-000000000002"


def text_of(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


def rows_of(name: str) -> list[dict[str, object]]:
    return read_source(name, text_of(name), COMPANY[name])


def fails(name: str, data: object, message: str) -> None:
    with pytest.raises(AdapterError, match=re.escape(message) + "$"):
        read_source(name, json.dumps(data), COMPANIES[0])


def test_greenhouse_fixture_gives_two_postings() -> None:
    rows = rows_of("greenhouse")
    assert [r["id"] for r in rows] == ["greenhouse-4001001", "greenhouse-4001002"]
    first = rows[0]
    assert first["title"] == "Billing Analyst"
    assert first["company"] == COMPANIES[0]
    assert first["location"] == "Austin, TX"
    assert first["source"] == "greenhouse"
    assert first["url"] == "https://example.com/greenhouse/jobs/4001001"
    assert str(first["description"]).startswith("<p>Synthetic fixture text.")
    assert first["posted_date"] == "2026-06-10"


def test_greenhouse_date_is_converted_to_utc_first() -> None:
    assert rows_of("greenhouse")[1]["posted_date"] == "2026-06-13"


def test_lever_fixture_gives_two_postings() -> None:
    rows = rows_of("lever")
    assert [r["id"] for r in rows] == [f"lever-{LEVER_ONE}", f"lever-{LEVER_TWO}"]
    assert rows[0]["title"] == "Supply Planner"
    assert rows[0]["location"] == "Chicago, IL"
    assert rows[0]["url"] == f"https://example.com/lever/{LEVER_ONE}"
    assert rows[0]["posted_date"] == "2026-06-09"
    assert rows[1]["posted_date"] == "2026-06-10"
    assert str(rows[0]["description"]).startswith("Synthetic fixture text.")


def test_ashby_fixture_skips_the_unlisted_posting() -> None:
    rows = rows_of("ashby")
    assert [r["id"] for r in rows] == [
        "ashby-reporting-developer-01-fe033bbd",
        "ashby-inventory-planner-02-efe6fcd2",
    ]
    assert rows[0]["title"] == "Reporting Developer"
    assert rows[0]["posted_date"] == "2026-06-15"
    assert rows[0]["location"] == "Seattle, WA"


@pytest.mark.parametrize("name", NAMES)
def test_every_row_has_exactly_the_raw_fields(name: str) -> None:
    rows = rows_of(name)
    assert len(rows) == 2
    for row in rows:
        assert tuple(row) == RAW_FIELDS
        assert row["source"] == name
        assert ID_RULE.match(str(row["id"]))


@pytest.mark.parametrize("name", NAMES)
def test_fixture_urls_use_example_com_only(name: str) -> None:
    checked = 0
    for match in re.finditer(r"https?://[^\s\"]+", text_of(name)):
        assert urlparse(match.group(0)).hostname == "example.com"
        checked += 1
    assert checked >= 2


@pytest.mark.parametrize("name", NAMES)
def test_fixture_companies_and_titles_come_from_the_word_lists(name: str) -> None:
    rows = rows_of(name)
    assert rows
    for row in rows:
        assert row["company"] in COMPANIES
        assert row["title"] in TITLES


def test_notice_in_fixtures_folder_is_the_standard_text() -> None:
    assert (FIXTURES / "NOTICE.txt").read_text(encoding="utf-8") == NOTICE_TEXT


@pytest.mark.parametrize("name", NAMES)
def test_adapter_output_runs_through_the_pipeline(name: str) -> None:
    rows = rows_of(name)
    result = pipeline.run(rows, {}, date(2026, 6, 30), extract=regex_outcome)
    assert result.report["failed"] == []
    assert [r["id"] for r in result.records] == sorted(str(r["id"]) for r in rows)
    assert len(result.records) == 2
    assert result.records[0]["source"] == name
    assert result.records[0]["remote_policy"] in ("onsite", "hybrid", "remote")


def test_greenhouse_description_is_cleaned_by_the_pipeline() -> None:
    rows = rows_of("greenhouse")
    result = pipeline.run(rows, {}, date(2026, 6, 30), extract=regex_outcome)
    first = result.records[0]
    assert "<" not in str(first["description"])
    assert first["salary_min"] == 90000
    assert first["skills"] == ["python", "sql"]


def drop(data: Any, path: tuple[str | int, ...]) -> Any:
    copied = copy.deepcopy(data)
    node = copied
    for step in path[:-1]:
        node = node[step]
    del node[path[-1]]
    return copied


MISSING = [
    ("greenhouse", ("jobs", 0, "id"), "id"),
    ("greenhouse", ("jobs", 0, "title"), "title"),
    ("greenhouse", ("jobs", 0, "location", "name"), "location.name"),
    ("greenhouse", ("jobs", 0, "absolute_url"), "absolute_url"),
    ("greenhouse", ("jobs", 0, "updated_at"), "updated_at"),
    ("greenhouse", ("jobs", 0, "content"), "content"),
    ("lever", (0, "id"), "id"),
    ("lever", (0, "text"), "text"),
    ("lever", (0, "categories", "location"), "categories.location"),
    ("lever", (0, "hostedUrl"), "hostedUrl"),
    ("lever", (0, "createdAt"), "createdAt"),
    ("lever", (0, "descriptionPlain"), "descriptionPlain"),
    ("ashby", ("jobs", 0, "title"), "title"),
    ("ashby", ("jobs", 0, "location"), "location"),
    ("ashby", ("jobs", 0, "jobUrl"), "jobUrl"),
    ("ashby", ("jobs", 0, "publishedAt"), "publishedAt"),
    ("ashby", ("jobs", 0, "descriptionPlain"), "descriptionPlain"),
]


@pytest.mark.parametrize(("name", "path", "field"), MISSING)
def test_missing_field_is_a_clean_error(
    name: str, path: tuple[str | int, ...], field: str
) -> None:
    broken = drop(json.loads(text_of(name)), path)
    fails(name, broken, f"{name} job 1: missing field {field}")


def test_second_job_is_numbered_in_the_error() -> None:
    data = json.loads(text_of("lever"))
    del data[1]["text"]
    fails("lever", data, "lever job 2: missing field text")


def test_wrong_type_is_a_clean_error() -> None:
    data = json.loads(text_of("lever"))
    data[0]["createdAt"] = "yesterday"
    fails("lever", data, "lever job 1: createdAt is not a whole number")
    data = json.loads(text_of("greenhouse"))
    data["jobs"][0]["title"] = 5
    fails("greenhouse", data, "greenhouse job 1: title is not text")
    data = json.loads(text_of("greenhouse"))
    data["jobs"][0]["id"] = True
    fails("greenhouse", data, "greenhouse job 1: id is not text or a whole number")
    data = json.loads(text_of("lever"))
    data[0]["categories"] = "Chicago"
    fails("lever", data, "lever job 1: categories is not an object")


def test_empty_text_and_bad_dates_are_clean_errors() -> None:
    data = json.loads(text_of("greenhouse"))
    data["jobs"][0]["content"] = ""
    fails("greenhouse", data, "greenhouse job 1: content is empty")
    data = json.loads(text_of("greenhouse"))
    data["jobs"][0]["updated_at"] = "last week"
    fails("greenhouse", data, "greenhouse job 1: updated_at is not a date")
    data = json.loads(text_of("lever"))
    data[0]["createdAt"] = 10**30
    fails("lever", data, "lever job 1: createdAt is not a date")


TEXT_FIELDS = [
    row
    for row in MISSING
    if row[2] not in ("id", "updated_at", "createdAt", "publishedAt")
]


@pytest.mark.parametrize(("name", "path", "field"), TEXT_FIELDS)
def test_whitespace_only_text_is_a_clean_error(
    name: str, path: tuple[str | int, ...], field: str
) -> None:
    for blank in (" ", "\t\n ", "\u00a0"):
        data = json.loads(text_of(name))
        node = data
        for step in path[:-1]:
            node = node[step]
        node[path[-1]] = blank
        fails(name, data, f"{name} job 1: {path[-1]} is empty")


def test_wrong_top_level_shape_is_a_clean_error() -> None:
    fails("greenhouse", [], "greenhouse: top level is not an object")
    fails("greenhouse", {}, "greenhouse: missing field jobs")
    fails("greenhouse", {"jobs": 3}, "greenhouse: jobs is not a list")
    fails("greenhouse", {"jobs": [3]}, "greenhouse job 1: not an object")
    fails("lever", {}, "lever: top level is not a list")
    fails("ashby", {"jobs": {}}, "ashby: jobs is not a list")


def test_bad_json_is_a_clean_error() -> None:
    with pytest.raises(AdapterError, match=re.escape("ashby: not valid JSON") + "$"):
        read_source("ashby", "nope", COMPANIES[0])
    message = "ashby: duplicate key jobs"
    with pytest.raises(AdapterError, match=re.escape(message) + "$"):
        read_source("ashby", '{"jobs": [], "jobs": []}', COMPANIES[0])


def test_unknown_source_and_empty_company_are_clean_errors() -> None:
    with pytest.raises(AdapterError, match=re.escape("unknown source workday")):
        read_source("workday", "{}", COMPANIES[0])
    with pytest.raises(AdapterError, match=re.escape("company is empty")):
        read_source("lever", "[]", " ")


def test_duplicate_source_ids_are_refused() -> None:
    data = json.loads(text_of("lever"))
    data[1]["id"] = data[0]["id"]
    fails("lever", data, f"lever job 2: duplicate id lever-{LEVER_ONE}")


def test_a_duplicate_odd_id_is_escaped() -> None:
    def one(item: dict[str, object], where: str) -> dict[str, object]:
        return {name: "a\x1bb" for name in RAW_FIELDS}

    message = "lever job 2: duplicate id a\\x1bb"
    with pytest.raises(AdapterError, match=re.escape(message) + "$"):
        as_rows([{}, {}], "lever", COMPANIES[0], one)


def test_an_odd_source_name_is_escaped() -> None:
    with pytest.raises(AdapterError, match=re.escape("unknown source a\\x1bb") + "$"):
        read_source("a\x1bb", "{}", COMPANIES[0])


def test_an_empty_board_gives_no_rows() -> None:
    assert read_source("greenhouse", '{"jobs": []}', COMPANIES[0]) == []
    assert read_source("lever", "[]", COMPANIES[0]) == []


def test_id_is_source_and_source_id_lowercased() -> None:
    assert make_id("greenhouse", "4001001") == "greenhouse-4001001"
    assert make_id("lever", "ABC-def-123") == "lever-abc-def-123"


def test_id_with_odd_characters_gets_a_hash_suffix() -> None:
    first = make_id("ashby", "Job_One")
    assert re.fullmatch(r"ashby-job-one-[0-9a-f]{8}", first)
    assert make_id("ashby", "job-one") == "ashby-job-one"
    assert make_id("ashby", "Job One") != first


def test_short_id_gets_a_hash_suffix_to_reach_eight_characters() -> None:
    short = make_id("lever", "1")
    assert short == "lever-1-9e5d695d"
    assert ID_RULE.match(short)
    assert make_id("lever", "2") != short


def test_ids_with_a_leading_or_trailing_dash_get_a_hash_suffix() -> None:
    for source_id in ("-", "a-", "-a", "--"):
        found = make_id("lever", source_id)
        assert ID_RULE.match(found)
        assert "--" not in found
    assert re.fullmatch(r"lever-[0-9a-f]{8}", make_id("lever", "-"))
    assert make_id("lever", "-") != make_id("lever", "--")
    assert re.fullmatch(r"lever-a-[0-9a-f]{8}", make_id("lever", "a-"))
    assert re.fullmatch(r"lever-a-[0-9a-f]{8}", make_id("lever", "-a"))
    assert make_id("lever", "a-") != make_id("lever", "-a")


def test_id_of_exactly_64_characters_is_kept_whole() -> None:
    source_id = "a" * (64 - len("lever-"))
    assert make_id("lever", source_id) == "lever-" + source_id


def test_id_of_65_characters_is_cut_and_hashed() -> None:
    source_id = "a" * (65 - len("lever-"))
    found = make_id("lever", source_id)
    assert len(found) == 64
    assert found == "lever-" + "a" * 49 + "-5ebd7de6"
    other = make_id("lever", "a" * 48 + "b" * 17)
    assert len(other) == 64
    assert other != found


def test_cut_id_never_ends_a_part_with_two_dashes() -> None:
    source_id = "a" * 48 + "-" + "b" * 30
    found = make_id("lever", source_id)
    assert "--" not in found
    assert ID_RULE.match(found)


@given(st.text(max_size=300))
def test_id_always_fits_the_schema_rule(source_id: str) -> None:
    found = make_id("lever", source_id)
    assert ID_RULE.match(found)
    assert found == make_id("lever", source_id)


def json_values() -> st.SearchStrategy[object]:
    leaves = st.none() | st.booleans() | st.integers() | st.text(max_size=20)
    keys = st.sampled_from(["jobs", "id", "title", "location", "name", "text"])
    return st.recursive(
        leaves,
        lambda inner: (
            st.lists(inner, max_size=3) | st.dictionaries(keys, inner, max_size=4)
        ),
        max_leaves=12,
    )


@given(json_values())
def test_readers_only_raise_adapter_errors(data: object) -> None:
    for name in NAMES:
        try:
            rows = read_source(name, json.dumps(data), COMPANIES[0])
        except AdapterError:
            continue
        assert isinstance(rows, list)


def test_null_value_counts_as_missing() -> None:
    data = json.loads(text_of("lever"))
    data[0]["text"] = None
    fails("lever", data, "lever job 1: missing field text")


def test_date_without_a_zone_is_taken_as_written() -> None:
    data = json.loads(text_of("greenhouse"))
    data["jobs"][0]["updated_at"] = "2026-06-10T23:59:00"
    data["jobs"][1]["updated_at"] = "2026-06-11"
    rows = read_source("greenhouse", json.dumps(data), COMPANIES[0])
    assert [r["posted_date"] for r in rows] == ["2026-06-10", "2026-06-11"]


EDGE_DAYS = ["0001-01-01T00:00:00+05:00", "9999-12-31T23:59:59-05:00"]


@pytest.mark.parametrize("stamp", EDGE_DAYS)
@pytest.mark.parametrize(
    ("name", "path", "field"),
    [
        ("greenhouse", ("jobs", 0, "updated_at"), "updated_at"),
        ("ashby", ("jobs", 0, "publishedAt"), "publishedAt"),
    ],
)
def test_dates_past_the_calendar_edge_are_clean_errors(
    stamp: str, name: str, path: tuple[str | int, ...], field: str
) -> None:
    data = json.loads(text_of(name))
    node = data
    for step in path[:-1]:
        node = node[step]
    node[path[-1]] = stamp
    fails(name, data, f"{name} job 1: {field} is not a date")


def test_lever_millis_past_the_calendar_edge_are_clean_errors() -> None:
    for millis in (-(10**15), 10**15):
        data = json.loads(text_of("lever"))
        data[0]["createdAt"] = millis
        fails("lever", data, "lever job 1: createdAt is not a date")


@pytest.mark.parametrize("name", ["greenhouse", "lever"])
def test_a_huge_whole_number_id_is_a_clean_error(name: str) -> None:
    data = json.loads(text_of(name))
    job = data["jobs"][0] if name == "greenhouse" else data[0]
    for huge in (10**4400, -(10**4400), 10**18):
        job["id"] = huge
        message = f"{name} job 1: id is too large"
        with pytest.raises(AdapterError, match=re.escape(message) + "$"):
            READERS[name](data, COMPANIES[0])


def test_a_huge_id_in_text_is_a_clean_json_error() -> None:
    text = text_of("greenhouse").replace('"id": 4001001', '"id": 1' + "0" * 4400, 1)
    assert "0" * 4400 in text
    with pytest.raises(
        AdapterError, match=re.escape("greenhouse: not valid JSON") + "$"
    ):
        read_source("greenhouse", text, COMPANIES[0])


def test_a_whole_number_id_just_under_the_cap_is_kept() -> None:
    data = json.loads(text_of("greenhouse"))
    data["jobs"][0]["id"] = 10**18 - 1
    rows = read_source("greenhouse", json.dumps(data), COMPANIES[0])
    assert rows[0]["id"] == "greenhouse-" + "9" * 18
