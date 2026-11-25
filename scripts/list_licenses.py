import re
from importlib.metadata import PackageNotFoundError, metadata, requires

ROOTS = ["jsonschema"]
NAMES = [
    "jsonschema",
    "httpx",
    "httpcore",
    "h11",
    "anyio",
    "certifi",
    "idna",
    "rfc3986-validator",
    "pytest",
    "pytest-cov",
    "hypothesis",
    "ruff",
    "mypy",
    "types-jsonschema",
]


def clean(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def walk(root: str, seen: set[str]) -> None:
    if root in seen:
        return
    seen.add(root)
    for line in requires(root) or []:
        if "extra ==" in line:
            continue
        found = re.match(r"[A-Za-z0-9._-]+", line)
        if found:
            try:
                walk(clean(found.group(0)), seen)
            except PackageNotFoundError:
                pass


def all_names() -> list[str]:
    seen: set[str] = set()
    for root in ROOTS:
        walk(root, seen)
    return NAMES + sorted(seen - {clean(n) for n in NAMES})


if __name__ == "__main__":
    for name in all_names():
        try:
            info = metadata(name)
        except PackageNotFoundError:
            continue
        print(name, info.get("License-Expression") or info.get("License") or "unknown")
