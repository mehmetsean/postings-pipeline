import hashlib
import html
import re
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urlparse

from postings_pipeline.load import LoadError, parse, short
from postings_pipeline.schema import RAW_FIELDS

MAX_ID = 64
MAX_INT_ID = 10**18
MIN_ID = 8
HASH_LENGTH = 8
NOT_ID_CHARS = re.compile(r"[^a-z0-9]+")
SOURCES = ("greenhouse", "lever", "ashby")


class AdapterError(LoadError):
    pass


Path = tuple[str, ...]
Reader = Callable[[object, str], list[dict[str, object]]]
OneJob = Callable[[dict[str, object], str], dict[str, object] | None]


def make_id(source: str, source_id: str) -> str:
    original = f"{source}-{source_id}"
    plain = original.lower()
    clean = NOT_ID_CHARS.sub("-", plain).strip("-")
    if clean == plain and MIN_ID <= len(clean) <= MAX_ID:
        return clean
    digest = hashlib.sha256(original.encode("utf-8")).hexdigest()[:HASH_LENGTH]
    keep = MAX_ID - HASH_LENGTH - 1
    return clean[:keep].rstrip("-") + "-" + digest


def dig(row: dict[str, object], path: Path, where: str) -> object:
    node: object = row
    for number, step in enumerate(path):
        if not isinstance(node, dict):
            raise AdapterError(f"{where}: {path[number - 1]} is not an object")
        if step not in node:
            raise AdapterError(f"{where}: missing field {'.'.join(path)}")
        node = node[step]
    if node is None:
        raise AdapterError(f"{where}: missing field {'.'.join(path)}")
    return node


def text_at(row: dict[str, object], path: Path, where: str) -> str:
    value = dig(row, path, where)
    name = path[-1]
    if not isinstance(value, str):
        raise AdapterError(f"{where}: {name} is not text")
    if not value.strip():
        raise AdapterError(f"{where}: {name} is empty")
    return value


def whole_at(row: dict[str, object], path: Path, where: str) -> int:
    value = dig(row, path, where)
    if not isinstance(value, int) or isinstance(value, bool):
        raise AdapterError(f"{where}: {path[-1]} is not a whole number")
    return value


def id_at(row: dict[str, object], where: str) -> str:
    value = dig(row, ("id",), where)
    if isinstance(value, bool) or not isinstance(value, str | int):
        raise AdapterError(f"{where}: id is not text or a whole number")
    if isinstance(value, int) and abs(value) >= MAX_INT_ID:
        raise AdapterError(f"{where}: id is too large")
    return str(value)


def day_of_text(value: str, where: str, name: str) -> str:
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is not None:
            stamp = stamp.astimezone(UTC)
    except (OverflowError, ValueError):
        raise AdapterError(f"{where}: {name} is not a date") from None
    return stamp.date().isoformat()


def day_of_millis(value: int, where: str, name: str) -> str:
    try:
        stamp = datetime.fromtimestamp(value / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        raise AdapterError(f"{where}: {name} is not a date") from None
    return stamp.date().isoformat()


def job_list(data: object, source: str) -> list[object]:
    if not isinstance(data, dict):
        raise AdapterError(f"{source}: top level is not an object")
    if "jobs" not in data:
        raise AdapterError(f"{source}: missing field jobs")
    jobs = data["jobs"]
    if not isinstance(jobs, list):
        raise AdapterError(f"{source}: jobs is not a list")
    return jobs


def as_rows(
    items: list[object], source: str, company: str, one: OneJob
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    seen: set[str] = set()
    for number, item in enumerate(items, start=1):
        where = f"{source} job {number}"
        if not isinstance(item, dict):
            raise AdapterError(f"{where}: not an object")
        row = one(item, where)
        if row is None:
            continue
        row["company"] = company
        if row["id"] in seen:
            raise AdapterError(f"{where}: duplicate id {short(row['id'])}")
        seen.add(str(row["id"]))
        rows.append(order(row))
    return rows


def order(row: dict[str, object]) -> dict[str, object]:
    return {name: row[name] for name in RAW_FIELDS}


def greenhouse_job(item: dict[str, object], where: str) -> dict[str, object] | None:
    stamp = text_at(item, ("updated_at",), where)
    content = text_at(item, ("content",), where)
    return {
        "id": make_id("greenhouse", id_at(item, where)),
        "title": text_at(item, ("title",), where),
        "location": text_at(item, ("location", "name"), where),
        "posted_date": day_of_text(stamp, where, "updated_at"),
        "source": "greenhouse",
        "url": text_at(item, ("absolute_url",), where),
        "description": html.unescape(content),
    }


def lever_job(item: dict[str, object], where: str) -> dict[str, object] | None:
    created = whole_at(item, ("createdAt",), where)
    return {
        "id": make_id("lever", id_at(item, where)),
        "title": text_at(item, ("text",), where),
        "location": text_at(item, ("categories", "location"), where),
        "posted_date": day_of_millis(created, where, "createdAt"),
        "source": "lever",
        "url": text_at(item, ("hostedUrl",), where),
        "description": text_at(item, ("descriptionPlain",), where),
    }


def ashby_job(item: dict[str, object], where: str) -> dict[str, object] | None:
    if item.get("isListed") is False:
        return None
    link = text_at(item, ("jobUrl",), where)
    stamp = text_at(item, ("publishedAt",), where)
    last = urlparse(link).path.rstrip("/").split("/")[-1]
    return {
        "id": make_id("ashby", last),
        "title": text_at(item, ("title",), where),
        "location": text_at(item, ("location",), where),
        "posted_date": day_of_text(stamp, where, "publishedAt"),
        "source": "ashby",
        "url": link,
        "description": text_at(item, ("descriptionPlain",), where),
    }


def read_greenhouse(data: object, company: str) -> list[dict[str, object]]:
    items = job_list(data, "greenhouse")
    return as_rows(items, "greenhouse", company, greenhouse_job)


def read_lever(data: object, company: str) -> list[dict[str, object]]:
    if not isinstance(data, list):
        raise AdapterError("lever: top level is not a list")
    return as_rows(data, "lever", company, lever_job)


def read_ashby(data: object, company: str) -> list[dict[str, object]]:
    items = job_list(data, "ashby")
    return as_rows(items, "ashby", company, ashby_job)


READERS: dict[str, Reader] = {
    "greenhouse": read_greenhouse,
    "lever": read_lever,
    "ashby": read_ashby,
}


def read_source(source: str, text: str, company: str) -> list[dict[str, object]]:
    if source not in READERS:
        raise AdapterError(f"unknown source {short(source)}")
    if not company.strip():
        raise AdapterError("company is empty")
    try:
        data = parse(text, source)
    except LoadError as error:
        raise AdapterError(str(error)) from None
    return READERS[source](data, company)
