import re
import subprocess
import sys
import unicodedata
from pathlib import Path

BANNED_WORDS = (
    "seamless seamlessly robust leverage leverages leveraging cutting-edge "
    "comprehensive empower empowers unlock unlocks delve delves game-changer "
    "revolutionize revolutionary supercharge world-class next-generation "
    "state-of-the-art effortless effortlessly elevate tapestry embark synergy "
    "will"
).split()

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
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
    if path.suffix == ".png" and raw.startswith(PNG_SIGNATURE):
        return problems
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
