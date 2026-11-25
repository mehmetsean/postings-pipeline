from importlib.metadata import metadata

NAMES = [
    "jsonschema",
    "httpx",
    "rfc3986-validator",
    "pytest",
    "pytest-cov",
    "hypothesis",
    "ruff",
    "mypy",
    "types-jsonschema",
]

for name in NAMES:
    info = metadata(name)
    print(name, info.get("License-Expression") or info.get("License") or "unknown")
