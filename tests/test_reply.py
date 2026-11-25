import json
import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline.prompt import PROMPT_VERSION, build_prompt, retry_prompt
from postings_pipeline.provider import FakeProvider, ProviderError
from postings_pipeline.reply import (
    MAX_REPLY,
    ReplyError,
    check_fields,
    parse_reply,
    read_reply,
)
from replies import GOOD, with_change


def test_fake_provider_replays_in_order_and_counts() -> None:
    fake = FakeProvider(["one", "two"])
    assert fake.complete("a") == "one"
    assert fake.complete("b") == "two"
    assert fake.calls == 2
    assert fake.prompts == ["a", "b"]


def test_fake_provider_errors_when_exhausted() -> None:
    fake = FakeProvider(["only"])
    fake.complete("a")
    with pytest.raises(ProviderError, match=re.escape("no scripted reply left")):
        fake.complete("b")
    assert fake.calls == 2


def test_good_fields_pass() -> None:
    assert check_fields(dict(GOOD)) == []


def test_null_salary_and_years_pass() -> None:
    fields = with_change(salary_min=None, salary_max=None, years_experience=None)
    assert check_fields(fields) == []


def test_wrong_enum_is_rejected() -> None:
    errors = check_fields(with_change(remote_policy="anywhere"))
    assert len(errors) == 1
    assert errors[0].startswith("remote_policy: 'anywhere' is not one of")


def test_wrong_seniority_and_currency_are_rejected() -> None:
    assert len(check_fields(with_change(seniority="boss"))) == 1
    assert len(check_fields(with_change(currency="JPY"))) == 1


def test_missing_key_is_rejected() -> None:
    fields = dict(GOOD)
    del fields["skills"]
    assert check_fields(fields) == ["(reply): 'skills' is a required property"]


def test_extra_key_is_rejected() -> None:
    errors = check_fields(with_change(title="x"))
    assert len(errors) == 1
    assert "title" in errors[0]


def test_salary_one_sided_is_rejected() -> None:
    errors = check_fields(with_change(salary_max=None))
    assert errors == ["salary: salary_min and salary_max must both be null or both set"]


def test_salary_order_is_rejected() -> None:
    errors = check_fields(with_change(salary_min=120000, salary_max=110000))
    assert errors == ["salary: salary_min must not be above salary_max"]


def test_equal_salary_passes() -> None:
    assert check_fields(with_change(salary_min=5, salary_max=5)) == []


def test_text_salary_is_rejected_not_crashed() -> None:
    errors = check_fields(with_change(salary_min="90k"))
    assert any(e.startswith("salary_min:") for e in errors)


def test_bool_and_float_numbers_are_rejected() -> None:
    assert check_fields(with_change(years_experience=True)) != []
    assert check_fields(with_change(years_experience=2.5)) != []


def test_years_range_edges() -> None:
    assert check_fields(with_change(years_experience=40)) == []
    assert check_fields(with_change(years_experience=41)) != []
    assert check_fields(with_change(years_experience=-1)) != []


def test_duplicate_skills_are_rejected() -> None:
    assert check_fields(with_change(skills=["sql", "sql"])) != []
    assert check_fields(with_change(skills=[""])) != []


def test_error_list_is_cut_to_five() -> None:
    bad = {key: "x" for key in GOOD}
    assert len(check_fields(bad)) == 5


def test_parse_plain_json() -> None:
    assert parse_reply(json.dumps(GOOD)) == GOOD


def test_parse_strips_think_block() -> None:
    reply = '<think>I could say {"a": 1} first.\nOr not.</think>\n' + json.dumps(GOOD)
    assert parse_reply(reply) == GOOD


def test_parse_finds_object_inside_text() -> None:
    reply = "Here you go:\n```json\n" + json.dumps(GOOD) + "\n```\nDone."
    assert parse_reply(reply) == GOOD


def test_parse_skips_broken_brace_before_object() -> None:
    reply = "note { not json " + json.dumps(GOOD)
    assert parse_reply(reply) == GOOD


def test_parse_without_object_fails() -> None:
    with pytest.raises(ReplyError, match=re.escape("no JSON object found")):
        parse_reply("no braces here")
    with pytest.raises(ReplyError, match=re.escape("no JSON object found")):
        parse_reply("{ broken")


def test_parse_empty_after_think_fails() -> None:
    with pytest.raises(ReplyError, match=re.escape("no JSON object found")):
        parse_reply("<think>" + json.dumps(GOOD) + "</think>")


def test_read_reply_returns_fields() -> None:
    assert read_reply(json.dumps(GOOD)) == GOOD


def test_read_reply_error_text_names_the_field() -> None:
    reply = json.dumps(with_change(remote_policy="anywhere"))
    with pytest.raises(ReplyError, match=r"^remote_policy: 'anywhere' is not one of"):
        read_reply(reply)


@given(st.text())
def test_parse_never_raises_other_errors(text: str) -> None:
    try:
        parse_reply(text)
    except ReplyError:
        pass


def test_prompt_has_version_and_text() -> None:
    prompt = build_prompt("Some posting text")
    assert PROMPT_VERSION == "v1"
    assert prompt.endswith("Posting:\nSome posting text\n")


def test_retry_prompt_is_first_prompt_plus_error() -> None:
    first = build_prompt("Some posting text")
    again = retry_prompt(first, "seniority: 'boss' is not one of")
    assert again.startswith(first)
    assert "Problem: seniority: 'boss' is not one of" in again


def test_unclosed_think_block_is_stripped_to_the_end() -> None:
    with pytest.raises(ReplyError, match=re.escape("no JSON object found")):
        parse_reply("<think>" + json.dumps(GOOD))


def test_text_before_unclosed_think_is_kept() -> None:
    assert parse_reply(json.dumps(GOOD) + "<think>rest {") == GOOD


def test_long_reply_is_refused() -> None:
    long = json.dumps(GOOD) + " " * MAX_REPLY
    with pytest.raises(ReplyError, match=re.escape("the reply is longer than 100000")):
        parse_reply(long)
    assert parse_reply(json.dumps(GOOD) + " " * (MAX_REPLY - len(json.dumps(GOOD))))


def test_whole_floats_become_integers() -> None:
    reply = json.dumps(
        with_change(salary_min=90000.0, salary_max=120000.0, years_experience=5.0)
    )
    fields = read_reply(reply)
    assert fields["salary_min"] == 90000
    assert fields["salary_max"] == 120000
    assert isinstance(fields["salary_max"], int)
    assert isinstance(fields["salary_min"], int)
    assert isinstance(fields["years_experience"], int)
    assert fields["years_experience"] == 5


def test_fractional_floats_are_rejected() -> None:
    reply = json.dumps(with_change(salary_min=90000.5))
    with pytest.raises(ReplyError, match=r"^salary_min: 90000.5 is not of type"):
        read_reply(reply)
