import json
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from postings_pipeline.load import LoadError
from postings_pipeline.state import compare, content_hash, load_state, save_state

HEX = "a" * 64
OTHER = "b" * 64


def test_content_hash_is_sha256_of_the_clean_text() -> None:
    assert content_hash("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert content_hash("  a <b>b</b>\n c ") == content_hash("a b c")
    assert content_hash("a b") != content_hash("a c")


def test_round_trip_and_sorted_bytes(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    save_state(path, {"b-2": OTHER, "a-1": HEX})
    assert load_state(path) == {"a-1": HEX, "b-2": OTHER}
    first = path.read_bytes()
    save_state(path, {"a-1": HEX, "b-2": OTHER})
    assert path.read_bytes() == first
    assert first.decode("utf-8") == (
        '{\n "version": 1,\n "hashes": {\n  "a-1": "' + HEX + '",\n'
        '  "b-2": "' + OTHER + '"\n }\n}\n'
    )
    assert not list(tmp_path.glob("*.tmp"))


def test_a_missing_file_is_an_empty_state(tmp_path: Path) -> None:
    assert load_state(tmp_path / "none.json") == {}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{oops", "state.json: not valid JSON"),
        ("[]", "state.json: not a JSON object"),
        ('{"hashes": {}}', "state.json: keys must be version and hashes"),
        ('{"version": 1, "hashes": {}, "x": 1}', "state.json: keys must be"),
        ('{"version": 2, "hashes": {}}', "state.json: version is not 1"),
        ('{"version": true, "hashes": {}}', "state.json: version is not 1"),
        ('{"version": 1, "hashes": []}', "state.json: hashes is not an object"),
        ('{"version": 1, "hashes": {"a": 5}}', "state.json: hash for a is not text"),
        (
            '{"version": 1, "hashes": {"a": "XYZ"}}',
            "state.json: hash for a is not 64 lowercase hex digits",
        ),
        (
            '{"version": 1, "hashes": {"a": "' + HEX + '", "a": "' + HEX + '"}}',
            "state.json: duplicate key a",
        ),
    ],
)
def test_a_corrupt_state_file_is_a_clean_error(
    tmp_path: Path, text: str, message: str
) -> None:
    path = tmp_path / "state.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(LoadError, match=re.escape(message)):
        load_state(path)


def test_bytes_that_are_not_utf8_are_a_clean_error(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_bytes(b"\xff\xfe{")
    with pytest.raises(LoadError, match=re.escape("state.json: file is not UTF-8")):
        load_state(path)


def test_a_folder_in_place_of_the_file_is_a_clean_error(tmp_path: Path) -> None:
    (tmp_path / "state.json").mkdir()
    with pytest.raises(LoadError, match=re.escape("state.json: cannot read file")):
        load_state(tmp_path / "state.json")


def test_compare_counts_by_hand() -> None:
    old = {"a": HEX, "b": HEX, "c": HEX}
    new = {"a": HEX, "b": OTHER, "d": HEX, "e": OTHER}
    assert compare(old, new) == {"new": 2, "changed": 1, "unchanged": 1, "removed": 1}
    assert compare({}, {}) == {"new": 0, "changed": 0, "unchanged": 0, "removed": 0}


hashes = st.dictionaries(
    st.text("abc12-", min_size=1, max_size=6),
    st.sampled_from([HEX, OTHER, "c" * 64]),
    max_size=8,
)


@given(hashes, hashes)
def test_compare_parts_add_up(old: dict[str, str], new: dict[str, str]) -> None:
    found = compare(old, new)
    assert found["new"] + found["changed"] + found["unchanged"] == len(new)
    assert found["changed"] + found["unchanged"] + found["removed"] == len(old)


@given(hashes)
def test_save_then_load_gives_the_same_state(state: dict[str, str]) -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "state.json"
        save_state(path, state)
        assert load_state(path) == state
        assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1
