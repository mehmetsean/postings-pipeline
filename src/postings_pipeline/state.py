import hashlib
import json
import os
import re
from pathlib import Path

from postings_pipeline.load import LoadError, parse, plain, read_text, short
from postings_pipeline.normalize import clean_text

STATE_NAME = "state.json"
VERSION = 1
SHA256 = re.compile(r"[0-9a-f]{64}")


def content_hash(text: str) -> str:
    return hashlib.sha256(clean_text(text).encode("utf-8")).hexdigest()


def check_state(data: object, name: str) -> dict[str, str]:
    if not isinstance(data, dict):
        raise LoadError(f"{name}: not a JSON object")
    if sorted(data) != ["hashes", "version"]:
        raise LoadError(f"{name}: keys must be version and hashes")
    version = data["version"]
    if isinstance(version, bool) or version != VERSION:
        raise LoadError(f"{name}: version is not {VERSION}")
    hashes = data["hashes"]
    if not isinstance(hashes, dict):
        raise LoadError(f"{name}: hashes is not an object")
    found: dict[str, str] = {}
    for ident, value in hashes.items():
        if not isinstance(value, str):
            raise LoadError(f"{name}: hash for {short(ident)} is not text")
        if SHA256.fullmatch(value) is None:
            raise LoadError(
                f"{name}: hash for {short(ident)} is not 64 lowercase hex digits"
            )
        found[ident] = value
    return found


def load_state(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    return check_state(parse(read_text(path), plain(path.name)), plain(path.name))


def save_state(path: Path, hashes: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"version": VERSION, "hashes": dict(sorted(hashes.items()))}
    text = json.dumps(body, ensure_ascii=False, indent=1) + "\n"
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)


def compare(old: dict[str, str], new: dict[str, str]) -> dict[str, int]:
    same = sum(1 for key, value in new.items() if old.get(key) == value)
    changed = sum(1 for key, value in new.items() if key in old and old[key] != value)
    return {
        "new": sum(1 for key in new if key not in old),
        "changed": changed,
        "unchanged": same,
        "removed": sum(1 for key in old if key not in new),
    }
