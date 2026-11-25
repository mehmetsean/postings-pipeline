import struct
import subprocess
import sys
import unicodedata
import zlib
from pathlib import Path

import pytest

from postings_pipeline import textcheck


def test_flags_em_and_en_dash() -> None:
    em = unicodedata.lookup("EM DASH")
    en = unicodedata.lookup("EN DASH")
    assert textcheck.bad_chars(f"a{em}b{en}c") == ["U+2014", "U+2013"]


def test_every_dash_punctuation_is_flagged_except_hyphen() -> None:
    dashes = [
        chr(n)
        for n in range(sys.maxunicode + 1)
        if unicodedata.category(chr(n)) == "Pd"
    ]
    assert len(dashes) > 5
    assert "-" in dashes
    for char in dashes:
        expected = [] if char == "-" else [f"U+{ord(char):04X}"]
        assert textcheck.bad_chars(char) == expected


def test_flags_minus_sign_and_hidden_characters() -> None:
    assert textcheck.bad_chars(chr(0x2212)) == ["U+2212"]
    assert textcheck.bad_chars(f"a{chr(0x200B)}b") == ["U+200B"]
    assert textcheck.bad_chars(f"a{chr(0x202E)}b") == ["U+202E"]
    assert textcheck.bad_chars("a\x00b") == ["U+0000"]
    assert textcheck.bad_chars("line\n\ttext\r") == []


@pytest.mark.parametrize("word", textcheck.BANNED_WORDS)
def test_every_banned_word_is_found(word: str) -> None:
    assert textcheck.banned_words(f"This is {word.upper()} text.") == [word]


def test_banned_word_after_normalizing() -> None:
    word = textcheck.BANNED_WORDS[0]
    wide = "".join(chr(ord(c) + 0xFEE0) for c in word)
    assert textcheck.banned_words(f"It is {wide}.") == [word]


def test_banned_word_needs_whole_word() -> None:
    word = textcheck.BANNED_WORDS[-1]
    text = f"{word.capitalize()}ow and {word}ing and a free-{word} test."
    assert textcheck.banned_words(text) == []
    assert textcheck.banned_words(f"It {word} rain.") == [word]


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def make_repo(root: Path) -> None:
    git(root, "init", "-q")


def test_main_passes_on_clean_repo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_repo(tmp_path)
    (tmp_path / "a.md").write_text("Plain text.\n", encoding="utf-8")
    assert textcheck.main(tmp_path) == 0
    assert "text check ok" in capsys.readouterr().out


def test_main_reports_each_problem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_repo(tmp_path)
    em = unicodedata.lookup("EM DASH")
    word = textcheck.BANNED_WORDS[0]
    (tmp_path / "a.md").write_text(f"It is {word} {em} yes.\n", encoding="utf-8")
    (tmp_path / "b.py").write_bytes(b"x = 1\x00\n")
    (tmp_path / f"c{em}d.txt").write_text("ok\n", encoding="utf-8")
    assert textcheck.main(tmp_path) == 1
    out = capsys.readouterr().out
    assert "a.md: U+2014" in out
    assert f"a.md: banned word {word}" in out
    assert "b.py: U+0000" in out
    assert "file name has U+2014" in out


def test_main_survives_deleted_tracked_file_and_links(tmp_path: Path) -> None:
    make_repo(tmp_path)
    (tmp_path / "gone.md").write_text("x\n", encoding="utf-8")
    git(tmp_path, "add", "gone.md")
    (tmp_path / "gone.md").unlink()
    (tmp_path / "folder").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "folder")
    (tmp_path / "bad.md").write_bytes(b"\xff\xfe broken")
    assert textcheck.main(tmp_path) == 0


def test_repo_itself_is_clean() -> None:
    root = Path(__file__).resolve().parents[1]
    assert textcheck.main(root) == 0


def test_falls_back_to_walking_when_not_a_git_repo(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.md").write_text("Plain.\n", encoding="utf-8")
    found = textcheck.tracked_files(tmp_path)
    assert tmp_path / "sub" / "a.md" in found
    assert textcheck.main(tmp_path) == 0


def test_fallback_when_git_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.md").write_text("Plain.\n", encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    assert textcheck.tracked_files(tmp_path) == [tmp_path / "a.md"]


def chunk(kind: bytes, body: bytes = b"") -> bytes:
    crc = zlib.crc32(kind + body)
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)


def clean_png() -> bytes:
    header = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
    data = zlib.compress(b"\x00\x00")
    parts = [chunk(b"IHDR", header), chunk(b"IDAT", data), chunk(b"IEND")]
    return textcheck.PNG_SIGNATURE + b"".join(parts)


def png_result(tmp_path: Path, raw: bytes) -> list[str]:
    tmp_path.mkdir(exist_ok=True)
    make_repo(tmp_path)
    (tmp_path / "a.png").write_bytes(raw)
    return problems_of(tmp_path)


def test_clean_png_passes(tmp_path: Path) -> None:
    assert png_result(tmp_path, clean_png()) == []


def test_real_screenshots_pass() -> None:
    root = Path(__file__).resolve().parents[1]
    shots = sorted((root / "docs" / "screenshots").glob("*.png"))
    assert len(shots) == 2
    for shot in shots:
        assert textcheck.png_problem(shot.read_bytes()) is None


def test_png_with_text_chunk_fails(tmp_path: Path) -> None:
    raw = clean_png()
    head, tail = raw[:-12], raw[-12:]
    bad = head + chunk(b"tEXt", b"note\x00hello") + tail
    assert png_result(tmp_path, bad) == ["a.png: png: chunk b'tEXt' is not allowed"]


def test_png_with_trailing_text_fails(tmp_path: Path) -> None:
    bad = clean_png() + b"hidden words"
    assert png_result(tmp_path, bad) == ["a.png: png: bytes after IEND"]


def test_png_with_bad_length_fails(tmp_path: Path) -> None:
    raw = clean_png()
    cut = raw[:20]
    assert png_result(tmp_path, cut) == ["a.png: png: bad chunk length"]
    stub = textcheck.PNG_SIGNATURE + b"\x00\x00"
    assert png_result(tmp_path / "x", stub) == ["a.png: png: cut chunk header"]


def test_png_with_bad_crc_or_no_end_fails(tmp_path: Path) -> None:
    raw = bytearray(clean_png())
    raw[29] ^= 0xFF
    assert png_result(tmp_path, bytes(raw)) == ["a.png: png: bad chunk crc"]
    no_end = clean_png()[:-12]
    assert png_result(tmp_path / "y", no_end) == ["a.png: png: no IEND chunk"]


def test_fake_png_is_still_text_checked(tmp_path: Path) -> None:
    make_repo(tmp_path)
    (tmp_path / "fake.png").write_bytes(b"x\x00y")
    assert textcheck.main(tmp_path) == 1
    em = unicodedata.lookup("EM DASH")
    (tmp_path / f"n{em}.png").write_bytes(clean_png())
    assert any("file name" in p for p in problems_of(tmp_path))


def problems_of(root: Path) -> list[str]:
    return [
        line
        for path in textcheck.tracked_files(root)
        for line in textcheck.check_file(path, root)
    ]
