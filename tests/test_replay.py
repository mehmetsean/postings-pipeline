import ast
import json
import re
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from postings_pipeline import provider as provider_module
from postings_pipeline.extract import Extractor
from postings_pipeline.load import LoadError
from postings_pipeline.prompt import PROMPT_VERSION, build_prompt
from postings_pipeline.provider import FakeProvider, ProviderError
from postings_pipeline.replay import (
    FIELDS,
    Recorder,
    ReplayProvider,
    SavedReply,
    load_replies,
    models_in,
    prompt_hash,
    write_replies,
)
from postings_pipeline.textcheck import bad_chars
from replies import GOOD, with_change

ABC_SHA = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
GOOD_REPLY = json.dumps(GOOD)
BAD_REPLY = json.dumps(with_change(remote_policy="anywhere"))
SRC = Path(provider_module.__file__).parent


def item(
    model: str = "m1", prompt: str = "abc", reply: str = "r", attempt: int = 1
) -> SavedReply:
    return SavedReply(
        model, "v1", "synthetic-000001", attempt, prompt_hash(prompt), reply
    )


def test_prompt_hash_matches_a_known_sha256() -> None:
    assert prompt_hash("abc") == ABC_SHA


def test_prompt_hash_uses_utf8() -> None:
    assert prompt_hash("caf\u00e9") == (
        "850f7dc43910ff890f8879c0ed26fe697c93a067ad93a7d50f466a7028a9bf4e"
    )


def test_nth_call_returns_nth_reply() -> None:
    saved = [item(reply="first"), item(reply="second"), item(reply="third")]
    replay = ReplayProvider("m1", saved)
    assert [replay.complete("abc") for _ in range(3)] == ["first", "second", "third"]


def test_each_prompt_has_its_own_call_count() -> None:
    saved = [
        item(prompt="a", reply="a1"),
        item(prompt="b", reply="b1"),
        item(prompt="a", reply="a2"),
    ]
    replay = ReplayProvider("m1", saved)
    assert replay.complete("a") == "a1"
    assert replay.complete("b") == "b1"
    assert replay.complete("a") == "a2"


def test_two_models_never_share_replies() -> None:
    saved = [item("m1", reply="from one"), item("m2", reply="from two")]
    assert ReplayProvider("m1", saved).complete("abc") == "from one"
    assert ReplayProvider("m2", saved).complete("abc") == "from two"
    with pytest.raises(ProviderError, match="no saved reply for model m3"):
        ReplayProvider("m3", saved).complete("abc")


def test_missing_entry_is_a_clean_error() -> None:
    replay = ReplayProvider("m1", [item(prompt="a")])
    message = f"no saved reply for model m1, prompt {prompt_hash('b')[:12]}, call 1"
    with pytest.raises(ProviderError, match=re.escape(message + " (saved: 0)")):
        replay.complete("b")


def test_running_out_of_replies_is_a_clean_error() -> None:
    replay = ReplayProvider("m1", [item(reply="only")])
    assert replay.complete("abc") == "only"
    message = f"no saved reply for model m1, prompt {ABC_SHA[:12]}, call 2 (saved: 1)"
    with pytest.raises(ProviderError, match=re.escape(message)):
        replay.complete("abc")


@given(
    replies=st.lists(st.text(max_size=20), min_size=1, max_size=6),
    other=st.lists(st.text(max_size=20), max_size=6),
)
def test_replay_returns_the_saved_order_for_any_replies(
    replies: list[str], other: list[str]
) -> None:
    saved = [item("m2", reply=r) for r in other]
    saved += [item("m1", reply=r) for r in replies]
    replay = ReplayProvider("m1", saved)
    assert [replay.complete("abc") for _ in replies] == replies


def test_models_in_is_sorted_and_unique() -> None:
    saved = [item("b"), item("a"), item("b")]
    assert models_in(saved) == ["a", "b"]
    assert models_in([]) == []


class Failing:
    def complete(self, prompt: str) -> str:
        raise ProviderError("down")


def test_recorder_numbers_attempts_per_posting() -> None:
    recorder = Recorder(FakeProvider(["a", "b", "c", "d"]), "m1", "v1")
    recorder.start("p1")
    assert [recorder.complete("x"), recorder.complete("y"), recorder.complete("z")] == [
        "a",
        "b",
        "c",
    ]
    recorder.start("p2")
    recorder.complete("w")
    got = [(s.model, s.prompt_version, s.posting_id, s.attempt) for s in recorder.saved]
    assert got == [
        ("m1", "v1", "p1", 1),
        ("m1", "v1", "p1", 2),
        ("m1", "v1", "p1", 3),
        ("m1", "v1", "p2", 1),
    ]
    assert [s.prompt_sha256 for s in recorder.saved] == [
        prompt_hash(p) for p in ("x", "y", "z", "w")
    ]
    assert [s.reply for s in recorder.saved] == ["a", "b", "c", "d"]


def test_recorder_refuses_a_fourth_attempt() -> None:
    recorder = Recorder(FakeProvider(["a"] * 5), "m1", "v1")
    recorder.start("p1")
    for _ in range(3):
        recorder.complete("x")
    with pytest.raises(ProviderError, match=re.escape("more than 3 attempts")):
        recorder.complete("x")
    assert len(recorder.saved) == 3


def test_recorder_needs_start() -> None:
    recorder = Recorder(FakeProvider(["a"]), "m1", "v1")
    with pytest.raises(ProviderError, match=re.escape("call start first")):
        recorder.complete("x")
    assert recorder.saved == []


def test_recorder_keeps_nothing_when_the_model_fails() -> None:
    recorder = Recorder(Failing(), "m1", "v1")
    recorder.start("p1")
    with pytest.raises(ProviderError, match="^down$"):
        recorder.complete("x")
    assert recorder.saved == []
    assert recorder.attempt == 0


def test_record_then_replay_gives_the_same_outcomes(tmp_path: Path) -> None:
    texts = ["Posting one text.", "Posting two text.", "Posting three text."]
    scripted = [GOOD_REPLY, BAD_REPLY, GOOD_REPLY, BAD_REPLY, BAD_REPLY, BAD_REPLY]
    recorder = Recorder(FakeProvider(scripted), "m1", PROMPT_VERSION)
    live = Extractor(recorder, "m1")
    first = []
    for number, text in enumerate(texts, start=1):
        recorder.start(f"p{number}")
        first.append(live.extract(text))
    assert [s.attempt for s in recorder.saved] == [1, 1, 2, 1, 2, 3]
    assert [s.posting_id for s in recorder.saved] == [
        "p1",
        "p2",
        "p2",
        "p3",
        "p3",
        "p3",
    ]
    assert first[0].fields == GOOD
    assert first[2].failed
    write_replies(tmp_path, recorder.saved)
    replay = ReplayProvider("m1", load_replies(tmp_path / "replies.jsonl"))
    again = Extractor(replay, "m1")
    assert [again.extract(text) for text in texts] == first
    assert again.model_calls == 6
    assert replay.calls[prompt_hash(build_prompt(texts[0]))] == 1


def test_write_makes_a_notice_and_plain_ascii_lines(tmp_path: Path) -> None:
    saved = [
        item(
            reply="dash "
            + chr(0x2014)
            + " here, caf"
            + chr(0xE9)
            + ", "
            + chr(0)
            + " nul"
        )
    ]
    path = write_replies(tmp_path / "data", saved)
    text = path.read_text(encoding="utf-8")
    assert bad_chars(text) == []
    assert text.isascii()
    assert text.endswith("}\n") and text.count("\n") == 1
    assert list(json.loads(text)) == list(FIELDS)
    assert (tmp_path / "data" / "NOTICE.txt").is_file()
    assert sorted(p.name for p in (tmp_path / "data").iterdir()) == [
        "NOTICE.txt",
        "replies.jsonl",
    ]
    assert load_replies(path) == saved


def test_write_twice_gives_equal_bytes(tmp_path: Path) -> None:
    saved = [item(reply="a"), item(reply="b", attempt=2)]
    first = write_replies(tmp_path, saved).read_bytes()
    second = write_replies(tmp_path, saved).read_bytes()
    assert first == second


texts = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=30)
names = st.text(alphabet="abcdef:.0123456789-", min_size=1, max_size=10)


@settings(max_examples=60, deadline=None)
@given(
    rows=st.lists(
        st.builds(
            SavedReply,
            names,
            names,
            names,
            st.integers(1, 3),
            st.text(alphabet="0123456789abcdef", min_size=64, max_size=64),
            texts,
        ),
        max_size=8,
    )
)
def test_write_then_load_is_the_identity(rows: list[SavedReply]) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = write_replies(Path(folder), rows)
        assert load_replies(path) == rows


GOOD_ROW = {
    "model": "m1",
    "prompt_version": "v1",
    "posting_id": "synthetic-000001",
    "attempt": 1,
    "prompt_sha256": ABC_SHA,
    "reply": "{}",
}


def put(tmp_path: Path, content: bytes | list[object]) -> Path:
    path = tmp_path / "replies.jsonl"
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text("".join(json.dumps(r) + "\n" for r in content), "utf-8")
    return path


def fails(path: Path, message: str) -> None:
    with pytest.raises(LoadError, match="^" + re.escape(message) + "$"):
        load_replies(path)


def test_good_file_loads(tmp_path: Path) -> None:
    loaded = load_replies(put(tmp_path, [GOOD_ROW]))
    assert loaded == [SavedReply("m1", "v1", "synthetic-000001", 1, ABC_SHA, "{}")]


def test_empty_file_loads_as_no_replies(tmp_path: Path) -> None:
    assert load_replies(put(tmp_path, b"")) == []


def test_missing_file(tmp_path: Path) -> None:
    fails(tmp_path / "replies.jsonl", "replies.jsonl: cannot read file")


def test_not_utf8(tmp_path: Path) -> None:
    fails(put(tmp_path, b"\xff\xfe\n"), "replies.jsonl: file is not UTF-8")


def test_not_json(tmp_path: Path) -> None:
    fails(put(tmp_path, b"{oops\n"), "replies.jsonl: line 1: not valid JSON")


def test_blank_line(tmp_path: Path) -> None:
    body = json.dumps(GOOD_ROW).encode() + b"\n\n"
    fails(put(tmp_path, body), "replies.jsonl: line 2: not valid JSON")


def test_not_an_object(tmp_path: Path) -> None:
    fails(put(tmp_path, [[1]]), "replies.jsonl: line 1: not a JSON object")


def test_duplicate_key(tmp_path: Path) -> None:
    body = b'{"model": "a", "model": "b"}\n'
    fails(put(tmp_path, body), "replies.jsonl: line 1: duplicate key model")


@pytest.mark.parametrize("key", FIELDS)
def test_missing_key(tmp_path: Path, key: str) -> None:
    row = {k: v for k, v in GOOD_ROW.items() if k != key}
    fails(put(tmp_path, [GOOD_ROW, row]), f"replies.jsonl: line 2: missing key {key}")


def test_unknown_key(tmp_path: Path) -> None:
    fails(
        put(tmp_path, [{**GOOD_ROW, "extra": 1}]),
        "replies.jsonl: line 1: unknown key extra",
    )


@pytest.mark.parametrize("key", ["model", "prompt_version", "posting_id"])
@pytest.mark.parametrize("value", [5, None, "", "  ", ["a"]])
def test_text_fields(tmp_path: Path, key: str, value: object) -> None:
    fails(
        put(tmp_path, [{**GOOD_ROW, key: value}]),
        f"replies.jsonl: line 1: {key} is not non-empty text",
    )


@pytest.mark.parametrize("value", ["1", 1.0, True, None])
def test_attempt_type(tmp_path: Path, value: object) -> None:
    fails(
        put(tmp_path, [{**GOOD_ROW, "attempt": value}]),
        "replies.jsonl: line 1: attempt is not a whole number",
    )


@pytest.mark.parametrize("value", [0, 4, -1, 10**30])
def test_attempt_range(tmp_path: Path, value: int) -> None:
    fails(
        put(tmp_path, [{**GOOD_ROW, "attempt": value}]),
        "replies.jsonl: line 1: attempt is not from 1 to 3",
    )


@pytest.mark.parametrize("value", [3, "", "abc", ABC_SHA.upper(), ABC_SHA + "0", None])
def test_hash_shape(tmp_path: Path, value: object) -> None:
    fails(
        put(tmp_path, [{**GOOD_ROW, "prompt_sha256": value}]),
        "replies.jsonl: line 1: prompt_sha256 is not 64 lowercase hex digits",
    )


@pytest.mark.parametrize("value", [None, 5, ["x"]])
def test_reply_type(tmp_path: Path, value: object) -> None:
    fails(
        put(tmp_path, [{**GOOD_ROW, "reply": value}]),
        "replies.jsonl: line 1: reply is not text",
    )


@settings(max_examples=100, deadline=None)
@given(body=st.binary(max_size=200))
def test_random_bytes_never_raise_anything_but_a_load_error(body: bytes) -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "replies.jsonl"
        path.write_bytes(body)
        try:
            load_replies(path)
        except LoadError:
            pass


def modules_with(name: str) -> list[str]:
    found = []
    for path in sorted(SRC.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [a.name for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            if name in names:
                found.append(path.stem)
    return found


def test_only_the_provider_module_imports_httpx_or_the_ollama_class() -> None:
    assert modules_with("httpx") == ["provider"]
    assert modules_with("OllamaProvider") == []
