import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^)\s]+)\)")


def test_every_relative_markdown_link_resolves() -> None:
    files = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
    checked = 0
    for file in files:
        for target in LINK.findall(file.read_text(encoding="utf-8")):
            if re.match(r"[a-z]+:|#", target):
                continue
            path = (file.parent / target.split("#")[0]).resolve()
            assert path.exists(), f"{file.name}: broken link {target}"
            checked += 1
    assert checked > 5
