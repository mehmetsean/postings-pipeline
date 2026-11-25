import re
import struct
import subprocess
import sys
import unicodedata
import zlib
from pathlib import Path

BANNED_WORDS = (
    "seamless seamlessly robust leverage leverages leveraging cutting-edge "
    "comprehensive empower empowers unlock unlocks delve delves game-changer "
    "revolutionize revolutionary supercharge world-class next-generation "
    "state-of-the-art effortless effortlessly elevate tapestry embark synergy "
    "will"
).split()

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_CHUNKS = {b"IHDR", b"PLTE", b"IDAT", b"IEND"}
COLOR_DEPTHS = {
    0: (1, 2, 4, 8, 16),
    2: (8, 16),
    3: (1, 2, 4, 8),
    4: (8, 16),
    6: (8, 16),
}
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
ADAM7 = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)
MAX_PNG_BYTES = 64 * 1024 * 1024
HIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Zl", "Zp"}
ALLOWED_CONTROLS = {"\n", "\t", "\r"}
WORD_PATTERN = re.compile(
    r"(?<![\w-])(" + "|".join(re.escape(w) for w in BANNED_WORDS) + r")(?![\w-])",
    re.IGNORECASE,
)


def bad_chars(text: str) -> list[str]:
    found = []
    for char in text:
        category = unicodedata.category(char)
        is_dash = category == "Pd" and char != "-"
        is_minus = char == chr(0x2212)
        is_hidden = category in HIDDEN_CATEGORIES and char not in ALLOWED_CONTROLS
        if is_dash or is_minus or is_hidden:
            found.append(f"U+{ord(char):04X}")
    return found


def banned_words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKC", text)
    return [m.group(1).lower() for m in WORD_PATTERN.finditer(plain)]


def png_layout(header: bytes) -> tuple[list[tuple[int, int]], int, int] | str:
    width, height, depth, color, comp, filt, interlace = struct.unpack(
        ">IIBBBBB", header
    )
    if color not in COLOR_DEPTHS or depth not in COLOR_DEPTHS[color]:
        return "png: bad color type or bit depth"
    if width == 0 or height == 0:
        return "png: zero image size"
    if comp != 0 or filt != 0 or interlace not in (0, 1):
        return "png: bad IHDR method fields"
    bits = CHANNELS[color] * depth
    if interlace == 0:
        passes = [(width, height)]
    else:
        passes = []
        for x0, y0, dx, dy in ADAM7:
            w = (width - x0 + dx - 1) // dx
            h = (height - y0 + dy - 1) // dy
            if w > 0 and h > 0:
                passes.append((w, h))
    rows = [((w * bits + 7) // 8 + 1, h) for w, h in passes]
    total = sum(size * h for size, h in rows)
    return rows, total, color


def png_pixels_problem(
    data: bytes, rows: list[tuple[int, int]], total: int
) -> str | None:
    if total > MAX_PNG_BYTES:
        return "png: image too large"
    inflater = zlib.decompressobj()
    try:
        out = inflater.decompress(data, total + 1)
    except zlib.error:
        return "png: bad zlib data"
    if len(out) != total:
        return "png: wrong decompressed size"
    if not inflater.eof:
        return "png: cut zlib stream"
    if inflater.unused_data:
        return "png: bytes after zlib stream"
    pos = 0
    for size, count in rows:
        if any(out[pos + i * size] > 4 for i in range(count)):
            return "png: bad filter byte"
        pos += size * count
    return None


def png_problem(raw: bytes) -> str | None:
    if not raw.startswith(PNG_SIGNATURE):
        return "png: no signature"
    chunks = []
    pos = len(PNG_SIGNATURE)
    while pos < len(raw):
        if pos + 8 > len(raw):
            return "png: cut chunk header"
        size = struct.unpack(">I", raw[pos : pos + 4])[0]
        kind = raw[pos + 4 : pos + 8]
        if kind not in PNG_CHUNKS:
            return f"png: chunk {kind!r} is not allowed"
        end = pos + 8 + size + 4
        if end > len(raw):
            return "png: bad chunk length"
        crc = struct.unpack(">I", raw[end - 4 : end])[0]
        if zlib.crc32(raw[pos + 4 : end - 4]) != crc:
            return "png: bad chunk crc"
        chunks.append((kind, raw[pos + 8 : end - 4]))
        pos = end
        if kind == b"IEND":
            break
    if not chunks or chunks[-1][0] != b"IEND":
        return "png: no IEND chunk"
    if pos < len(raw):
        return "png: bytes after IEND"
    kinds = [kind for kind, _ in chunks]
    if kinds[0] != b"IHDR" or kinds.count(b"IHDR") != 1:
        return "png: IHDR must come first and once"
    if chunks[-1][1]:
        return "png: IEND is not empty"
    if kinds.count(b"PLTE") > 1:
        return "png: more than one PLTE"
    if b"IDAT" not in kinds:
        return "png: no IDAT chunk"
    first = kinds.index(b"IDAT")
    last = len(kinds) - 1 - kinds[::-1].index(b"IDAT")
    if kinds[first : last + 1].count(b"IDAT") != last - first + 1:
        return "png: IDAT chunks are not contiguous"
    if b"PLTE" in kinds and kinds.index(b"PLTE") > first:
        return "png: PLTE after IDAT"
    header = chunks[0][1]
    if len(header) != 13:
        return "png: IHDR length is not 13"
    layout = png_layout(header)
    if isinstance(layout, str):
        return layout
    rows, total, color = layout
    palette = [body for kind, body in chunks if kind == b"PLTE"]
    if palette:
        if color in (0, 4):
            return "png: PLTE not allowed for this color type"
        if len(palette[0]) == 0 or len(palette[0]) % 3 or len(palette[0]) > 768:
            return "png: bad PLTE length"
    elif color == 3:
        return "png: missing PLTE"
    data = b"".join(body for kind, body in chunks if kind == b"IDAT")
    return png_pixels_problem(data, rows, total)


def walk_files(root: Path) -> list[Path]:
    found = []
    for path in sorted(root.rglob("*")):
        if ".git" in path.relative_to(root).parts:
            continue
        found.append(path)
    return found


def tracked_files(root: Path) -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z", "-co", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            check=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return walk_files(root)
    names = [n for n in out.decode("utf-8", errors="replace").split("\0") if n]
    return [root / n for n in names]


def check_file(path: Path, root: Path) -> list[str]:
    name = path.relative_to(root).as_posix()
    problems = [f"{name}: file name has {c}" for c in bad_chars(name)]
    if path.is_symlink() or not path.is_file():
        return problems
    raw = path.read_bytes()
    is_png_name = path.suffix.lower() == ".png"
    if is_png_name or raw.startswith(PNG_SIGNATURE):
        found = png_problem(raw)
        if found is None and not is_png_name:
            found = "png: signature in a file without a .png suffix"
        return problems + ([f"{name}: {found}"] if found else [])
    text = raw.decode("utf-8", errors="replace")
    problems += [f"{name}: {c}" for c in bad_chars(text)]
    if path.suffix in {".md", ".txt"}:
        problems += [f"{name}: banned word {w}" for w in banned_words(text)]
    return problems


def main(root: Path) -> int:
    problems: list[str] = []
    for path in tracked_files(root):
        problems += check_file(path, root)
    for line in problems:
        print(line)
    if problems:
        return 1
    print("text check ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path.cwd()))
