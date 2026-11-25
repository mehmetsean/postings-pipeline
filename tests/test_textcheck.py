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


def build_png(
    header: bytes | None = None,
    idat: bytes | None = None,
    extra: dict[str, bytes] | None = None,
    order: list[str] | None = None,
) -> bytes:
    parts = {
        "IHDR": chunk(b"IHDR", header or struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)),
        "IDAT": chunk(b"IDAT", zlib.compress(b"\x00\x00") if idat is None else idat),
        "IEND": chunk(b"IEND"),
    }
    for name, raw in (extra or {}).items():
        parts[name] = raw
    names = order or ["IHDR", "IDAT", "IEND"]
    return textcheck.PNG_SIGNATURE + b"".join(parts[n] for n in names)


def ihdr(
    w: int = 1,
    h: int = 1,
    depth: int = 8,
    color: int = 0,
    comp: int = 0,
    filt: int = 0,
    il: int = 0,
) -> bytes:
    return struct.pack(">IIBBBBB", w, h, depth, color, comp, filt, il)


def test_build_png_default_is_clean() -> None:
    assert textcheck.png_problem(build_png()) is None


def test_iend_body_fails() -> None:
    raw = build_png(extra={"IEND": chunk(b"IEND", b"secret words")})
    assert textcheck.png_problem(raw) == "png: IEND is not empty"


def test_iend_twice_fails() -> None:
    raw = assemble(HEAD, chunk(b"IDAT", DATA), END, END)
    assert textcheck.png_problem(raw) == "png: bytes after IEND"


def test_ihdr_wrong_length_fails() -> None:
    raw = build_png(header=ihdr() + b"hidden")
    assert textcheck.png_problem(raw) == "png: IHDR length is not 13"
    assert (
        textcheck.png_problem(build_png(header=ihdr()[:12]))
        == "png: IHDR length is not 13"
    )


@pytest.mark.parametrize(
    ("header", "message"),
    [
        (ihdr(depth=3), "png: bad color type or bit depth"),
        (ihdr(color=1), "png: bad color type or bit depth"),
        (ihdr(color=2, depth=4), "png: bad color type or bit depth"),
        (ihdr(w=0), "png: zero image size"),
        (ihdr(h=0), "png: zero image size"),
        (ihdr(comp=1), "png: bad IHDR method fields"),
        (ihdr(filt=1), "png: bad IHDR method fields"),
        (ihdr(il=2), "png: bad IHDR method fields"),
    ],
)
def test_ihdr_bad_fields_fail(header: bytes, message: str) -> None:
    assert textcheck.png_problem(build_png(header=header)) == message


def test_raw_text_in_idat_fails() -> None:
    raw = build_png(idat=b"this is plain hidden text, not zlib")
    assert textcheck.png_problem(raw) == "png: bad zlib data"


def test_text_after_zlib_stream_in_idat_fails() -> None:
    raw = build_png(idat=zlib.compress(b"\x00\x00") + b"hidden")
    assert textcheck.png_problem(raw) == "png: bytes after zlib stream"


def test_pixel_data_size_must_match_exactly() -> None:
    short = build_png(idat=zlib.compress(b"\x00"))
    long = build_png(idat=zlib.compress(b"\x00\x00\x00"))
    assert textcheck.png_problem(short) == "png: wrong decompressed size"
    assert textcheck.png_problem(long) == "png: wrong decompressed size"


def test_bad_filter_byte_fails() -> None:
    raw = build_png(idat=zlib.compress(b"\x09\x00"))
    assert textcheck.png_problem(raw) == "png: bad filter byte"


def test_decompression_bomb_is_capped() -> None:
    bomb = zlib.compress(b"\x00" * 50_000_000)
    assert textcheck.png_problem(build_png(idat=bomb)) == "png: wrong decompressed size"
    huge = build_png(header=ihdr(w=100_000, h=100_000), idat=bomb)
    assert textcheck.png_problem(huge) == "png: image too large"


def test_interlaced_image_needs_exact_size() -> None:
    header = ihdr(w=3, h=3, il=1)
    exact = b"\x00" * 15
    assert (
        textcheck.png_problem(build_png(header=header, idat=zlib.compress(exact)))
        is None
    )
    wrong = zlib.compress(exact + b"x")
    assert (
        textcheck.png_problem(build_png(header=header, idat=wrong))
        == "png: wrong decompressed size"
    )


def assemble(*parts: bytes) -> bytes:
    return textcheck.PNG_SIGNATURE + b"".join(parts)


DATA = zlib.compress(b"\x00\x00")
HEAD = chunk(b"IHDR", ihdr())
PAL_HEAD = chunk(b"IHDR", ihdr(color=3))
PAL = chunk(b"PLTE", b"\x00\x00\x00")
END = chunk(b"IEND")


def test_idat_split_in_two_chunks_is_fine() -> None:
    two = chunk(b"IDAT", DATA[:3]) + chunk(b"IDAT", DATA[3:])
    assert textcheck.png_problem(assemble(HEAD, two, END)) is None


def test_palette_rules() -> None:
    gray = ihdr(color=3)
    good = chunk(b"PLTE", b"\x00\x00\x00" * 2)
    order = ["IHDR", "PLTE", "IDAT", "IEND"]
    ok = build_png(header=gray, extra={"PLTE": good}, order=order)
    assert textcheck.png_problem(ok) is None
    for body in (b"", b"abcd", b"\x00" * 771):
        bad = build_png(header=gray, extra={"PLTE": chunk(b"PLTE", body)}, order=order)
        assert textcheck.png_problem(bad) == "png: bad PLTE length"
    full = build_png(
        header=gray, extra={"PLTE": chunk(b"PLTE", b"\x00" * 768)}, order=order
    )
    assert textcheck.png_problem(full) is None
    assert textcheck.png_problem(build_png(header=gray)) == "png: missing PLTE"
    text = chunk(b"PLTE", b"hidden text here")
    with_text = build_png(header=ihdr(color=2), extra={"PLTE": text}, order=order)
    assert textcheck.png_problem(with_text) == "png: bad PLTE length"
    not_allowed = build_png(extra={"PLTE": good}, order=order)
    assert (
        textcheck.png_problem(not_allowed)
        == "png: PLTE not allowed for this color type"
    )


def test_chunk_order_rules() -> None:
    idat = chunk(b"IDAT", DATA)
    cases = [
        (assemble(PAL_HEAD, idat, PAL, END), "png: PLTE after IDAT"),
        (assemble(PAL_HEAD, PAL, PAL, idat, END), "png: more than one PLTE"),
        (assemble(idat, HEAD, END), "png: IHDR must come first and once"),
        (assemble(HEAD, HEAD, idat, END), "png: IHDR must come first and once"),
        (assemble(HEAD, END), "png: no IDAT chunk"),
        (assemble(HEAD, idat, END, idat), "png: bytes after IEND"),
        (assemble(HEAD, idat, END, END), "png: bytes after IEND"),
        (assemble(HEAD, idat), "png: no IEND chunk"),
        (
            assemble(
                HEAD, chunk(b"IDAT", DATA[:3]), PAL, chunk(b"IDAT", DATA[3:]), END
            ),
            "png: IDAT chunks are not contiguous",
        ),
    ]
    for raw, message in cases:
        assert textcheck.png_problem(raw) == message


def test_suffix_is_case_insensitive(tmp_path: Path) -> None:
    make_repo(tmp_path)
    (tmp_path / "a.PNG").write_bytes(build_png(extra={"IEND": chunk(b"IEND", b"x")}))
    assert problems_of(tmp_path) == ["a.PNG: png: IEND is not empty"]


def test_png_name_without_signature_fails(tmp_path: Path) -> None:
    make_repo(tmp_path)
    (tmp_path / "a.png").write_bytes(b"just some text")
    (tmp_path / "b.PNG").write_bytes(b"")
    assert problems_of(tmp_path) == [
        "a.png: png: no signature",
        "b.PNG: png: no signature",
    ]


def test_signature_with_other_suffix_fails(tmp_path: Path) -> None:
    make_repo(tmp_path)
    (tmp_path / "a.txt").write_bytes(build_png())
    (tmp_path / "b.dat").write_bytes(build_png(extra={"IEND": chunk(b"IEND", b"x")}))
    assert problems_of(tmp_path) == [
        "a.txt: png: signature in a file without a .png suffix",
        "b.dat: png: IEND is not empty",
    ]
