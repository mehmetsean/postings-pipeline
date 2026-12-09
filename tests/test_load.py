import json
import re
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline import generate
from postings_pipeline.load import (
    LoadError,
    load_as_of,
    load_families,
    load_labels,
    load_postings,
    plain,
    short,
)

GOOD = {
    "id": "synthetic-000001",
    "title": "Billing Analyst",
    "company": "Alder Works",
    "location": "Austin, TX",
    "posted_date": "2026-06-01",
    "source": "synthetic",
    "url": "https://example.com/jobs/1",
    "description": "text",
}
GOOD_LABELS = {
    "id": "synthetic-000001",
    "remote_policy": "remote",
    "seniority": "mid",
    "salary_min": None,
    "salary_max": None,
    "currency": "USD",
    "skills": ["sql"],
    "years_experience": None,
}


def put(folder: Path, name: str, rows: list[object] | bytes | str) -> None:
    if isinstance(rows, bytes):
        (folder / name).write_bytes(rows)
    elif isinstance(rows, str):
        (folder / name).write_text(rows, encoding="utf-8")
    else:
        text = "".join(json.dumps(r) + "\n" for r in rows)
        (folder / name).write_text(text, encoding="utf-8")


def fails(call: object, message: str) -> None:
    with pytest.raises(LoadError, match="^" + re.escape(message) + "$"):
        call()  # type: ignore[operator]


def test_real_generator_output_loads(tmp_path: Path) -> None:
    generate.write_dataset(tmp_path, generate.EVAL_SEED, generate.EVAL_SIZE)
    assert len(load_postings(tmp_path)) == 500
    assert len(load_labels(tmp_path)) == 500
    assert load_as_of(tmp_path).isoformat() == "2026-06-30"


def test_good_rows_load(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", [GOOD])
    put(tmp_path, "labels.jsonl", [GOOD_LABELS])
    assert load_postings(tmp_path) == [GOOD]
    assert load_labels(tmp_path) == {"synthetic-000001": GOOD_LABELS}


def test_empty_file_gives_no_rows(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", "")
    assert load_postings(tmp_path) == []


def test_missing_file_and_folder_in_place_of_file(tmp_path: Path) -> None:
    fails(lambda: load_postings(tmp_path), "postings.jsonl: cannot read file")
    (tmp_path / "postings.jsonl").mkdir()
    fails(lambda: load_postings(tmp_path), "postings.jsonl: cannot read file")


def test_non_utf8_file(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", b"\xff\xfe\n")
    fails(lambda: load_postings(tmp_path), "postings.jsonl: file is not UTF-8")


def test_bad_json_and_blank_line(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", json.dumps(GOOD) + "\n{oops\n")
    fails(lambda: load_postings(tmp_path), "postings.jsonl: line 2: not valid JSON")
    put(tmp_path, "postings.jsonl", json.dumps(GOOD) + "\n\n" + json.dumps(GOOD))
    fails(lambda: load_postings(tmp_path), "postings.jsonl: line 2: not valid JSON")


def test_deeply_nested_json(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", "[" * 200000 + "\n")
    fails(lambda: load_postings(tmp_path), "postings.jsonl: line 1: not valid JSON")


def test_line_that_is_not_an_object(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", [[1]])
    fails(lambda: load_postings(tmp_path), "postings.jsonl: line 1: not a JSON object")


def test_missing_key(tmp_path: Path) -> None:
    row = {k: v for k, v in GOOD.items() if k != "url"}
    put(tmp_path, "postings.jsonl", [row])
    fails(lambda: load_postings(tmp_path), "postings.jsonl: line 1: missing key url")


def test_duplicate_key(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", '{"id": "a", "id": "b"}\n')
    fails(lambda: load_postings(tmp_path), "postings.jsonl: line 1: duplicate key id")


def test_field_that_is_not_text(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", [{**GOOD, "title": 5}])
    fails(lambda: load_postings(tmp_path), "postings.jsonl: line 1: title is not text")


def test_bad_date(tmp_path: Path) -> None:
    put(tmp_path, "postings.jsonl", [{**GOOD, "posted_date": "June 1"}])
    message = "postings.jsonl: line 1: posted_date is not a date"
    fails(lambda: load_postings(tmp_path), message)


def test_duplicate_id_is_cut_to_80_characters(tmp_path: Path) -> None:
    long_id = "x" * 100
    put(tmp_path, "postings.jsonl", [{**GOOD, "id": long_id}, {**GOOD, "id": long_id}])
    message = "postings.jsonl: line 2: duplicate id " + "x" * 80
    fails(lambda: load_postings(tmp_path), message)


def test_label_errors(tmp_path: Path) -> None:
    put(tmp_path, "labels.jsonl", [{k: v for k, v in GOOD_LABELS.items() if k != "id"}])
    fails(lambda: load_labels(tmp_path), "labels.jsonl: line 1: missing key id")
    put(tmp_path, "labels.jsonl", [{**GOOD_LABELS, "id": 7}])
    fails(lambda: load_labels(tmp_path), "labels.jsonl: line 1: id is not text")
    put(tmp_path, "labels.jsonl", [GOOD_LABELS, GOOD_LABELS])
    message = "labels.jsonl: line 2: duplicate id synthetic-000001"
    fails(lambda: load_labels(tmp_path), message)


def test_plan_errors(tmp_path: Path) -> None:
    fails(lambda: load_as_of(tmp_path), "plan.json: cannot read file")
    put(tmp_path, "plan.json", "{oops")
    fails(lambda: load_as_of(tmp_path), "plan.json: not valid JSON")
    put(tmp_path, "plan.json", "[]")
    fails(lambda: load_as_of(tmp_path), "plan.json: missing key as_of")
    put(tmp_path, "plan.json", '{"postings": []}')
    fails(lambda: load_as_of(tmp_path), "plan.json: missing key as_of")
    put(tmp_path, "plan.json", '{"as_of": 5}')
    fails(lambda: load_as_of(tmp_path), "plan.json: as_of is not text")
    put(tmp_path, "plan.json", '{"as_of": "soon"}')
    fails(lambda: load_as_of(tmp_path), "plan.json: as_of is not a date")
    put(tmp_path, "plan.json", '{"as_of": "2026-06-30", "as_of": "2026-06-29"}')
    fails(lambda: load_as_of(tmp_path), "plan.json: duplicate key as_of")


def load_plan(folder: Path) -> None:
    for loader in (load_families, load_as_of):
        try:
            loader(folder)
        except LoadError:
            pass


def only_load_errors(name: str, data: bytes) -> None:
    with tempfile.TemporaryDirectory() as raw:
        folder = Path(raw)
        (folder / name).write_bytes(data)
        loaders = {
            "postings.jsonl": load_postings,
            "labels.jsonl": load_labels,
            "plan.json": load_plan,
        }
        try:
            loaders[name](folder)
        except LoadError:
            pass


@given(st.binary(max_size=200))
def test_loaders_only_raise_load_error_on_any_bytes(data: bytes) -> None:
    for name in ("postings.jsonl", "labels.jsonl", "plan.json"):
        only_load_errors(name, data)


JSON_PIECES = st.lists(
    st.sampled_from(['{"id":"a"', '"x":1', "}", "[", "]", ",", "null", "\n", '"']),
    max_size=12,
).map("".join)


@given(JSON_PIECES)
def test_loaders_only_raise_load_error_on_json_like_text(text: str) -> None:
    for name in ("postings.jsonl", "labels.jsonl", "plan.json"):
        only_load_errors(name, text.encode("utf-8"))


def test_families_load_from_real_output(tmp_path: Path) -> None:
    generate.write_dataset(tmp_path, generate.EVAL_SEED, generate.EVAL_SIZE)
    families = load_families(tmp_path)
    assert len(families) == 500
    assert set(families.values()) == {"A", "H"}


def test_family_errors(tmp_path: Path) -> None:
    fails(lambda: load_families(tmp_path), "plan.json: cannot read file")
    put(tmp_path, "plan.json", "{oops")
    fails(lambda: load_families(tmp_path), "plan.json: not valid JSON")
    for text in ("[]", '{"as_of": "2026-06-30"}', '{"postings": 3}'):
        put(tmp_path, "plan.json", text)
        fails(lambda: load_families(tmp_path), "plan.json: missing key postings")
    where = "plan.json: postings entry 1"
    cases = {
        '{"postings": [5]}': f"{where}: not a JSON object",
        '{"postings": [{"family": "A"}]}': f"{where}: id is not text",
        '{"postings": [{"id": 3, "family": "A"}]}': f"{where}: id is not text",
        '{"postings": [{"id": "x"}]}': f"{where}: family is not A or H",
        '{"postings": [{"id": "x", "family": "B"}]}': f"{where}: family is not A or H",
        '{"postings": [{"id": "x", "family": "A"}, {"id": "x", "family": "H"}]}': (
            "plan.json: postings entry 2: duplicate id x"
        ),
    }
    for text, message in cases.items():
        put(tmp_path, "plan.json", text)
        fails(lambda: load_families(tmp_path), message)


def test_plain_escapes_control_and_hidden_characters() -> None:
    assert plain("a\nb\x1b[31m\u200bc.db") == "a\\nb\\x1b[31m\\u200bc.db"
    assert plain("caf\u00e9 data.jsonl") == "caf\u00e9 data.jsonl"
    assert plain("\udc80") == "\\udc80"


def test_short_escapes_then_cuts_to_80() -> None:
    assert short("\n" * 100) == "\\n" * 40
    assert short("x" * 100) == "x" * 80


def test_short_never_cuts_an_escape_in_half() -> None:
    assert short("x" * 79 + "\n") == "x" * 79
    assert short("x" * 77 + "\x1b") == "x" * 77
    assert short("x" * 76 + "\x1b") == "x" * 76 + "\\x1b"
    assert short("x" * 75 + "\u200b") == "x" * 75
    assert short("x" * 74 + "\u202e" + "y" * 9) == "x" * 74 + "\\u202e"
    assert short("") == ""
    assert short("\x00" * 30) == "\\x00" * 20


def test_short_with_a_limit_and_from_the_end() -> None:
    assert short("ab\ncd", 3) == "ab"
    assert short("ab\ncd", 4) == "ab\\n"
    assert short("ab\ncd", 3, last=True) == "cd"
    assert short("ab\ncd", 4, last=True) == "\\ncd"
    assert short("\x1b" + "y" * 298, 300, last=True) == "y" * 298


@given(st.text(max_size=200), st.integers(min_value=0, max_value=120))
def test_short_is_the_longest_whole_escaped_prefix(text: str, limit: int) -> None:
    shown = short(text, limit)
    cuts = [k for k in range(len(text) + 1) if plain(text[:k]) == shown]
    assert cuts
    assert len(shown) <= limit
    end = max(cuts)
    assert end == len(text) or len(plain(text[: end + 1])) > limit


@given(st.text(max_size=200), st.integers(min_value=0, max_value=120))
def test_short_from_the_end_is_the_longest_whole_escaped_suffix(
    text: str, limit: int
) -> None:
    shown = short(text, limit, last=True)
    starts = [k for k in range(len(text) + 1) if plain(text[k:]) == shown]
    assert starts
    assert len(shown) <= limit
    start = min(starts)
    assert start == 0 or len(plain(text[start - 1 :])) > limit


@given(st.text(max_size=200))
def test_plain_and_short_show_only_printable_text(text: str) -> None:
    assert plain(text).isprintable()
    assert short(text).isprintable()
    assert len(short(text)) <= 80
