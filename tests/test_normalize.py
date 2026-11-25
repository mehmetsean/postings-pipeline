import html
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline import normalize as norm_module
from postings_pipeline.dedup import digest
from postings_pipeline.normalize import (
    LOCATION_TABLE,
    MAX_PASSES,
    clean_company,
    clean_location,
    clean_text,
    normalize,
)
from postings_pipeline.words import LOCATIONS

MARKUP = st.text(alphabet=list("&;<>#amplgtx0123456789 /bp"), max_size=40)
ANY_TEXT = st.one_of(st.text(max_size=60), MARKUP)


def test_whitespace_is_collapsed_and_trimmed() -> None:
    assert clean_text("  Hello \n\t World  ") == "Hello World"


def test_nfkc_folds_ligatures_and_wide_letters() -> None:
    assert clean_text("ﬁne ＡＢ") == "fine AB"


def test_tags_are_removed() -> None:
    assert clean_text("<p>Hi <b>there</b></p>") == "Hi there"


def test_entities_are_decoded() -> None:
    assert clean_text("R&amp;D&nbsp;team &lt;3") == "R&D team <3"


def test_entity_that_decodes_to_a_tag_is_removed() -> None:
    assert clean_text("a &lt;b&gt;bold&lt;/b&gt; c") == "a bold c"


def test_double_escaped_markup_is_removed() -> None:
    assert clean_text("&amp;lt;b&amp;gt;x") == "x"


def test_comparison_signs_in_prose_are_kept() -> None:
    text = "Pay is 5 < 10 and years > 3 required"
    assert clean_text(text) == text


def test_letter_after_less_than_starts_a_tag_and_comments_stay() -> None:
    assert clean_text("a<b and c>d") == "a d"
    assert clean_text("x <!-- note --> y") == "x <!-- note --> y"


def test_entities_are_decoded_until_the_text_is_stable() -> None:
    assert clean_text("5 &amp;lt; 6") == "5 < 6"
    assert clean_text(clean_text("5 &amp;lt; 6")) == "5 < 6"


def test_nested_entities_stop_at_the_pass_cap() -> None:
    nested = "&" + "amp;" * 30 + "x"
    result = clean_text(nested)
    assert result == "&" + "amp;" * (30 - MAX_PASSES) + "x"


def test_decode_passes_are_bounded_without_timing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    real = html.unescape

    def counting(value: str) -> str:
        calls.append(1)
        return real(value)

    monkeypatch.setattr(norm_module.html, "unescape", counting)
    clean_text("&" + "amp;" * 20000)
    assert len(calls) <= MAX_PASSES


def test_zero_width_space_is_removed() -> None:
    assert clean_text("Bill\u200bing\u00ad Analyst") == "Billing Analyst"


def test_exact_duplicates_match_across_a_zero_width_space() -> None:
    plain = normalize(row("Billing Analyst"))
    hidden = normalize(row("Billing\u200b Analyst"))
    assert digest(plain) == digest(hidden)
    assert plain.block == hidden.block


def test_company_suffixes_are_trimmed() -> None:
    assert clean_company("Alder Works, Inc.") == "Alder Works"
    assert clean_company("Alder Works LLC") == "Alder Works"
    assert clean_company("Acme Co., Ltd.") == "Acme"


def test_company_words_that_are_not_suffixes_stay() -> None:
    assert clean_company("Alder Works Group") == "Alder Works Group"
    assert clean_company("Alder Works Global") == "Alder Works Global"
    assert clean_company("Incline Works") == "Incline Works"


def test_company_that_is_only_a_suffix_stays() -> None:
    assert clean_company("Inc") == "Inc"
    assert clean_company(",Inc") == ",Inc"


def test_location_table_rewrites_spellings() -> None:
    assert clean_location("NYC") == "New York, NY"
    assert clean_location(" austin, Texas ") == "Austin, TX"


def test_location_table_is_lowercase_and_stable() -> None:
    assert LOCATION_TABLE
    for key, value in LOCATION_TABLE.items():
        assert key == key.lower()
        assert clean_location(value) == value


def test_generator_locations_are_unchanged() -> None:
    for place in LOCATIONS:
        assert clean_location(place) == place


def row(title: str) -> dict[str, object]:
    return {
        "id": "synthetic-000002",
        "title": title,
        "company": "Alder Works",
        "location": "Austin, TX",
        "posted_date": "2026-06-01",
        "description": "Join us",
    }


def test_normalize_builds_clean_fields_and_comparison_copy() -> None:
    raw: dict[str, object] = {
        "id": "synthetic-000001",
        "title": " Billing  Analyst ",
        "company": "Alder Works, Inc.",
        "location": "SF",
        "posted_date": "2026-06-01",
        "description": "<p>Join  Us &amp; Grow</p>",
    }
    result = normalize(raw)
    assert result.id == "synthetic-000001"
    assert result.title == "Billing Analyst"
    assert result.company == "Alder Works"
    assert result.location == "San Francisco, CA"
    assert result.posted_date == date(2026, 6, 1)
    assert result.description == "Join Us & Grow"
    assert result.block == "alder works\nbilling analyst"
    assert result.text == "join us & grow"


@given(ANY_TEXT)
def test_clean_text_is_idempotent_and_never_raises(text: str) -> None:
    once = clean_text(text)
    assert clean_text(once) == once


@given(ANY_TEXT)
def test_clean_company_is_idempotent(text: str) -> None:
    once = clean_company(text)
    assert clean_company(once) == once


@given(ANY_TEXT)
def test_clean_location_is_idempotent(text: str) -> None:
    once = clean_location(text)
    assert clean_location(once) == once
