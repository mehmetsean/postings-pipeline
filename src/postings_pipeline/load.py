import json
from datetime import date
from pathlib import Path

from postings_pipeline.schema import LABEL_FIELDS, RAW_FIELDS

SHOW = 80


class LoadError(ValueError):
    pass


def plain(text: str) -> str:
    shown = ""
    for char in text:
        if char.isprintable():
            shown += char
        else:
            shown += char.encode("unicode_escape").decode("ascii")
    return shown


def short(value: object, limit: int = SHOW, last: bool = False) -> str:
    text = str(value)
    if last:
        text = text[::-1]
    pieces: list[str] = []
    size = 0
    for char in text:
        piece = plain(char)
        if size + len(piece) > limit:
            break
        pieces.append(piece)
        size += len(piece)
    if last:
        pieces.reverse()
    return "".join(pieces)


def os_message(error: OSError) -> str:
    return error.strerror or "unknown error"


def no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise LoadError(f"duplicate key {short(key)}")
        found[key] = value
    return found


def read_raw(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise LoadError(f"{plain(path.name)}: cannot read file") from None


def read_text(path: Path) -> str:
    try:
        return read_raw(path).decode("utf-8")
    except UnicodeDecodeError:
        raise LoadError(f"{plain(path.name)}: file is not UTF-8") from None


def parse(text: str, where: str) -> object:
    try:
        return json.loads(text, object_pairs_hook=no_duplicate_keys)
    except LoadError as error:
        raise LoadError(f"{where}: {error}") from None
    except (ValueError, RecursionError):
        raise LoadError(f"{where}: not valid JSON") from None


def read_lines(path: Path, required: tuple[str, ...]) -> list[dict[str, object]]:
    lines = read_text(path).split("\n")
    if lines[-1] == "":
        lines.pop()
    rows = []
    for number, line in enumerate(lines, start=1):
        where = f"{plain(path.name)}: line {number}"
        row = parse(line, where)
        if not isinstance(row, dict):
            raise LoadError(f"{where}: not a JSON object")
        for key in required:
            if key not in row:
                raise LoadError(f"{where}: missing key {key}")
        rows.append(row)
    return rows


def check_date(value: object, where: str, name: str) -> date:
    if not isinstance(value, str):
        raise LoadError(f"{where}: {name} is not text")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise LoadError(f"{where}: {name} is not a date") from None


def load_postings(folder: Path) -> list[dict[str, object]]:
    path = folder / "postings.jsonl"
    rows = read_lines(path, RAW_FIELDS)
    seen: set[str] = set()
    for number, row in enumerate(rows, start=1):
        where = f"{plain(path.name)}: line {number}"
        for key in RAW_FIELDS:
            if not isinstance(row[key], str):
                raise LoadError(f"{where}: {key} is not text")
        check_date(row["posted_date"], where, "posted_date")
        ident = str(row["id"])
        if ident in seen:
            raise LoadError(f"{where}: duplicate id {short(ident)}")
        seen.add(ident)
    return rows


def load_labels(folder: Path) -> dict[str, dict[str, object]]:
    path = folder / "labels.jsonl"
    found: dict[str, dict[str, object]] = {}
    for number, row in enumerate(read_lines(path, ("id", *LABEL_FIELDS)), start=1):
        ident = row["id"]
        if not isinstance(ident, str):
            raise LoadError(f"{plain(path.name)}: line {number}: id is not text")
        if ident in found:
            raise LoadError(
                f"{plain(path.name)}: line {number}: duplicate id {short(ident)}"
            )
        found[ident] = row
    return found


def load_as_of(folder: Path) -> date:
    path = folder / "plan.json"
    plan = parse(read_text(path), path.name)
    if not isinstance(plan, dict) or "as_of" not in plan:
        raise LoadError(f"{plain(path.name)}: missing key as_of")
    return check_date(plan["as_of"], path.name, "as_of")


def load_families(folder: Path) -> dict[str, str]:
    path = folder / "plan.json"
    plan = parse(read_text(path), path.name)
    if not isinstance(plan, dict) or not isinstance(plan.get("postings"), list):
        raise LoadError(f"{plain(path.name)}: missing key postings")
    found: dict[str, str] = {}
    for number, entry in enumerate(plan["postings"], start=1):
        where = f"{plain(path.name)}: postings entry {number}"
        if not isinstance(entry, dict):
            raise LoadError(f"{where}: not a JSON object")
        ident, family = entry.get("id"), entry.get("family")
        if not isinstance(ident, str):
            raise LoadError(f"{where}: id is not text")
        if family not in ("A", "H"):
            raise LoadError(f"{where}: family is not A or H")
        if ident in found:
            raise LoadError(f"{where}: duplicate id {short(ident)}")
        found[ident] = family
    return found
