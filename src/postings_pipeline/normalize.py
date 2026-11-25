import html
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

TAG = re.compile(r"</?[A-Za-z][^<>]*>")
SUFFIX = re.compile(
    r"[,\s]+(inc|incorporated|llc|ltd|limited|corp|corporation|co|gmbh|plc)\.?$",
    re.IGNORECASE,
)
LOCATION_TABLE = {
    "nyc": "New York, NY",
    "new york city": "New York, NY",
    "new york, new york": "New York, NY",
    "sf": "San Francisco, CA",
    "san francisco, california": "San Francisco, CA",
    "austin, texas": "Austin, TX",
    "denver, colorado": "Denver, CO",
    "chicago, illinois": "Chicago, IL",
    "boston, massachusetts": "Boston, MA",
    "seattle, washington": "Seattle, WA",
}


MAX_PASSES = 10


def strip_format(text: str) -> str:
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def clean_text(text: str) -> str:
    current = text
    for _ in range(MAX_PASSES):
        step = unicodedata.normalize("NFKC", current)
        step = strip_format(step)
        step = html.unescape(step)
        step = TAG.sub(" ", step)
        step = " ".join(step.split())
        if step == current:
            return step
        current = step
    return current


def clean_company(name: str) -> str:
    current = clean_text(name)
    while True:
        step = clean_text(SUFFIX.sub("", current))
        if not step:
            return current
        if step == current:
            return step
        current = step


def clean_location(place: str) -> str:
    current = clean_text(place)
    while True:
        step = clean_text(LOCATION_TABLE.get(current.lower(), current))
        if step == current:
            return step
        current = step


@dataclass(frozen=True)
class Normalized:
    id: str
    title: str
    company: str
    location: str
    posted_date: date
    description: str
    block: str
    text: str


def normalize(raw: dict[str, object]) -> Normalized:
    title = clean_text(str(raw["title"]))
    company = clean_company(str(raw["company"]))
    description = clean_text(str(raw["description"]))
    return Normalized(
        id=str(raw["id"]),
        title=title,
        company=company,
        location=clean_location(str(raw["location"])),
        posted_date=date.fromisoformat(str(raw["posted_date"])),
        description=description,
        block=f"{company.lower()}\n{title.lower()}",
        text=description.lower(),
    )
