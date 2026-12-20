import json
import re
import sqlite3
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from postings_pipeline.cache import Cache, cache_file, cache_key, pack, unpack
from postings_pipeline.extract import Extractor
from postings_pipeline.load import LoadError
from postings_pipeline.outcome import done, failed
from postings_pipeline.prompt import PROMPT_VERSION, build_prompt
from postings_pipeline.provider import FakeProvider, ProviderError
from replies import GOOD, with_change

GOOD_REPLY = json.dumps(GOOD)
BAD_REPLY = json.dumps(with_change(remote_policy="anywhere"))
TEXT = "Alder Works is hiring an analyst in Austin, TX."


def make(tmp_path: Path, replies: list[str]) -> tuple[Extractor, FakeProvider]:
    fake = FakeProvider(replies)
    return Extractor(fake, "fake-model", Cache(tmp_path / "c.db")), fake


def make_cache(tmp_path: Path) -> Cache:
    return Cache(tmp_path / "c.db")


def test_valid_reply_first_try(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, [GOOD_REPLY])
    outcome = extractor.extract(TEXT)
    assert outcome.fields == GOOD
    assert not outcome.failed
    assert fake.calls == 1
    assert fake.prompts[0] == build_prompt(TEXT)


def test_invalid_then_valid(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, [BAD_REPLY, GOOD_REPLY])
    outcome = extractor.extract(TEXT)
    assert outcome.fields == GOOD
    assert fake.calls == 2


def test_retry_prompt_has_first_prompt_and_previous_error(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, [BAD_REPLY, "no json", GOOD_REPLY])
    extractor.extract(TEXT)
    first = build_prompt(TEXT)
    assert fake.prompts[0] == first
    assert fake.prompts[1].startswith(first)
    assert "remote_policy: 'anywhere' is not one of" in fake.prompts[1]
    assert fake.prompts[2].startswith(first)
    assert "Problem: no JSON object found in the reply" in fake.prompts[2]
    assert "anywhere" not in fake.prompts[2]


def test_always_invalid_fails_after_three_attempts(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, [BAD_REPLY] * 5)
    outcome = extractor.extract(TEXT)
    assert outcome.failed
    assert outcome.fields is None
    assert outcome.reason.startswith("failed after 3 attempts: remote_policy:")
    assert fake.calls == 3


def test_reason_is_cut_to_200_characters() -> None:
    assert len(failed("x" * 500).reason) == 200
    assert failed("x" * 200).reason == "x" * 200


def test_think_block_then_json(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, ["<think>hmm</think>" + GOOD_REPLY])
    assert extractor.extract(TEXT).fields == GOOD
    assert fake.calls == 1


def test_wrong_enum_is_not_accepted(tmp_path: Path) -> None:
    extractor, _ = make(tmp_path, [BAD_REPLY, BAD_REPLY, BAD_REPLY])
    assert extractor.extract(TEXT).failed


def test_warm_rerun_makes_zero_calls(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, [GOOD_REPLY])
    first = extractor.extract(TEXT)
    second = extractor.extract(TEXT)
    assert second == first
    assert fake.calls == 1
    assert extractor.cache_hits == 1
    assert extractor.model_calls == 1


def test_failed_outcome_is_cached_and_not_retried(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, [BAD_REPLY] * 3)
    first = extractor.extract(TEXT)
    second = extractor.extract(TEXT)
    assert first.failed
    assert second == first
    assert fake.calls == 3
    assert extractor.cache_hits == 1


def test_cache_survives_reopen(tmp_path: Path) -> None:
    cache = make_cache(tmp_path)
    Extractor(FakeProvider([GOOD_REPLY]), "fake-model", cache).extract(TEXT)
    cache.close()
    fake = FakeProvider([])
    again = Extractor(fake, "fake-model", make_cache(tmp_path))
    assert again.extract(TEXT).fields == GOOD
    assert fake.calls == 0


def test_each_put_is_seen_before_close(tmp_path: Path) -> None:
    cache = make_cache(tmp_path)
    Extractor(FakeProvider([GOOD_REPLY]), "fake-model", cache).extract(TEXT)
    other = sqlite3.connect(tmp_path / "c.db")
    count = other.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0]
    other.close()
    cache.close()
    assert count == 1


def test_close_leaves_only_the_cache_file(tmp_path: Path) -> None:
    cache = make_cache(tmp_path)
    Extractor(FakeProvider([GOOD_REPLY]), "fake-model", cache).extract(TEXT)
    cache.close()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["c.db"]


def test_no_cache_asks_every_time() -> None:
    fake = FakeProvider([GOOD_REPLY, GOOD_REPLY])
    extractor = Extractor(fake, "fake-model")
    extractor.extract(TEXT)
    extractor.extract(TEXT)
    assert fake.calls == 2


def test_provider_error_is_not_cached(tmp_path: Path) -> None:
    cache = make_cache(tmp_path)
    extractor = Extractor(FakeProvider([]), "fake-model", cache)
    with pytest.raises(ProviderError, match=re.escape("no scripted reply left")):
        extractor.extract(TEXT)
    assert cache.get(cache_key("fake-model", PROMPT_VERSION, TEXT)) is None


def test_two_prompt_versions_do_not_share_a_key(tmp_path: Path) -> None:
    cache = make_cache(tmp_path)
    one = Extractor(FakeProvider([GOOD_REPLY]), "m", cache, version="v1")
    two_fake = FakeProvider([GOOD_REPLY])
    two = Extractor(two_fake, "m", cache, version="v2")
    one.extract(TEXT)
    two.extract(TEXT)
    assert two_fake.calls == 1


def test_two_models_do_not_share_a_key(tmp_path: Path) -> None:
    cache = make_cache(tmp_path)
    Extractor(FakeProvider([GOOD_REPLY]), "a", cache).extract(TEXT)
    other = FakeProvider([GOOD_REPLY])
    Extractor(other, "b", cache).extract(TEXT)
    assert other.calls == 1


def test_key_is_hex_sha256_and_depends_on_every_part() -> None:
    base = cache_key("m", "v1", "t")
    assert re.fullmatch(r"[0-9a-f]{64}", base)
    assert cache_key("m", "v1", "t") == base
    assert len({base, cache_key("n", "v1", "t"), cache_key("m", "v2", "t")}) == 3
    assert cache_key("m", "v1", "u") != base


def test_key_parts_cannot_slide() -> None:
    assert cache_key("a", "bc", "d") != cache_key("ab", "c", "d")
    assert cache_key("a", "b", "cd") != cache_key("a", "bc", "d")


def test_pack_and_unpack_round_trip() -> None:
    assert unpack(pack(done(GOOD))) == done(GOOD)
    assert unpack(pack(failed("why"))) == failed("why")


def test_unpack_rejects_bad_shapes() -> None:
    bad = [
        "not json",
        "[1]",
        "{}",
        '{"failed": 3}',
        '{"fields": {"seniority": "boss"}}',
        '{"fields": "x"}',
        json.dumps({"fields": GOOD, "failed": "x"}),
    ]
    for value in bad:
        assert unpack(value) is None


def test_corrupt_cache_row_is_asked_again(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, [GOOD_REPLY])
    key = cache_key("fake-model", PROMPT_VERSION, TEXT)
    extractor.cache.open()  # type: ignore[union-attr]
    db = sqlite3.connect(str(tmp_path / "c.db"))
    db.execute("INSERT INTO outcomes VALUES (?, ?)", (key, "garbage"))
    db.commit()
    db.close()
    assert extractor.extract(TEXT).fields == GOOD
    assert fake.calls == 1
    assert extractor.extract(TEXT).fields == GOOD
    assert fake.calls == 1


@settings(max_examples=40, deadline=None)
@given(text=st.text(max_size=200), good=st.booleans())
def test_cache_returns_stored_outcome_without_second_call(
    text: str, good: bool
) -> None:
    replies = [GOOD_REPLY] if good else [BAD_REPLY] * 3
    fake = FakeProvider(replies)
    cache = Cache(":memory:")
    extractor = Extractor(fake, "fake-model", cache)
    first = extractor.extract(text)
    calls = fake.calls
    assert calls == (1 if good else 3)
    assert extractor.extract(text) == first
    assert fake.calls == calls
    assert first.failed == (not good)


def test_key_uses_clean_text(tmp_path: Path) -> None:
    extractor, fake = make(tmp_path, [GOOD_REPLY])
    extractor.extract("<p>Alder  Works\nis hiring</p>")
    extractor.extract("Alder Works is hiring")
    assert fake.calls == 1
    assert fake.prompts[0] == build_prompt("Alder Works is hiring")
    assert extractor.cache.get(  # type: ignore[union-attr]
        cache_key("fake-model", PROMPT_VERSION, "Alder Works is hiring")
    )


def test_cache_file_name_is_the_model_hash(tmp_path: Path) -> None:
    digest = "801dcad02f38c48984c325de964ab7c9213d4c51f101cd2f6aeacff576868987"
    assert cache_file(tmp_path, "qwen3:8b") == tmp_path / f"cache-{digest}.sqlite"
    lone = "91a681b998555fb475479817b126c94e57e52011fa1842c5d188795a4a05226b"
    assert cache_file(tmp_path, "\ud800") == tmp_path / f"cache-{lone}.sqlite"


@settings(max_examples=200, deadline=None)
@given(st.text(max_size=80))
def test_cache_file_stays_in_the_folder_for_any_name(name: str) -> None:
    folder = Path("/nonexistent-folder-for-names")
    path = cache_file(folder, name)
    assert path.parent == folder
    assert re.fullmatch(r"cache-[0-9a-f]{64}\.sqlite", path.name)


def test_cache_file_refuses_a_link_out_of_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    name = cache_file(folder, "m").name
    (folder / name).symlink_to(tmp_path / "outside.sqlite")
    message = f"{name}: cache file is outside its folder"
    with pytest.raises(LoadError, match="^" + re.escape(message) + "$"):
        cache_file(folder, "m")


def test_cache_file_refuses_a_link_loop(tmp_path: Path) -> None:
    name = cache_file(tmp_path, "m").name
    (tmp_path / name).symlink_to(tmp_path / name)
    message = f"{name}: cache file is outside its folder"
    with pytest.raises(LoadError, match="^" + re.escape(message) + "$"):
        cache_file(tmp_path, "m")


def test_cache_file_rejects_two_links_pointing_to_each_other(tmp_path: Path) -> None:
    path = cache_file(tmp_path, "model")
    second = tmp_path / "second.sqlite"
    path.symlink_to(second.name)
    second.symlink_to(path.name)
    with pytest.raises(LoadError, match="cache file is outside its folder"):
        cache_file(tmp_path, "model")
    assert path.readlink() == Path(second.name)
    assert second.readlink() == Path(path.name)


def test_cache_open_rechecks_the_folder_after_a_late_link(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    path = cache_file(folder, "m")
    cache = Cache(path, folder)
    path.symlink_to(tmp_path / "outside.sqlite")
    message = f"{path.name}: cache file is outside its folder"
    with pytest.raises(LoadError, match="^" + re.escape(message) + "$"):
        cache.put("k", done({}))
    assert not (tmp_path / "outside.sqlite").exists()


def test_cache_open_with_a_folder_works_inside_it(tmp_path: Path) -> None:
    path = cache_file(tmp_path, "m")
    cache = Cache(path, tmp_path)
    cache.put("k", failed("x"))
    assert cache.get("k") == failed("x")
    cache.close()
    assert path.is_file()


def test_cache_open_refuses_a_symlink_inside_its_folder(tmp_path: Path) -> None:
    target = tmp_path / "real.sqlite"
    sqlite3.connect(target).close()
    before = target.read_bytes()
    link = tmp_path / "a\nb.sqlite"
    link.symlink_to(target)
    message = "a\\nb.sqlite: cache file is a symlink"
    for cache in (Cache(link, tmp_path), Cache(link)):
        with pytest.raises(LoadError, match="^" + re.escape(message) + "$"):
            cache.put("k", done({}))
        assert cache.db is None
    assert target.read_bytes() == before


def test_cache_errors_escape_the_file_name(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    link = folder / "x\x1b[31m.sqlite"
    link.symlink_to(tmp_path / "outside.sqlite")
    message = "x\\x1b[31m.sqlite: cache file is outside its folder"
    with pytest.raises(LoadError, match="^" + re.escape(message) + "$"):
        Cache(link, folder).put("k", done({}))
