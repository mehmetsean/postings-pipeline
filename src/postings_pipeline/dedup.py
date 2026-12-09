import hashlib
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from postings_pipeline.config import DEDUP_THRESHOLD, SHINGLE_SIZE, STALE_LIMIT_DAYS
from postings_pipeline.normalize import Normalized

KEEP = "keep"
EXACT = "exact duplicate"
NEAR = "near duplicate"
REPOST = "repost"

Shingles = set[tuple[str, ...]]


@dataclass(frozen=True)
class Decision:
    outcome: str
    stale: bool
    kept: str


def shingles(text: str, size: int = SHINGLE_SIZE) -> Shingles:
    words = text.split()
    if not words:
        return set()
    if len(words) <= size:
        return {tuple(words)}
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def jaccard(a: Shingles, b: Shingles) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def digest(posting: Normalized) -> str:
    body = f"{posting.block}\n{posting.text}"
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class Groups:
    def __init__(self, ids: list[str]) -> None:
        self.parent = {i: i for i in ids}

    def find(self, item: str) -> str:
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def join(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)


def link_groups(
    postings: list[Normalized], threshold: float = DEDUP_THRESHOLD
) -> list[list[Normalized]]:
    ordered = sorted(postings, key=lambda p: p.id)
    groups = Groups([p.id for p in ordered])
    by_hash: dict[str, list[Normalized]] = defaultdict(list)
    by_block: dict[str, list[Normalized]] = defaultdict(list)
    for posting in ordered:
        by_hash[digest(posting)].append(posting)
        by_block[posting.block].append(posting)
    for same in by_hash.values():
        for other in same[1:]:
            if other.text == same[0].text and other.block == same[0].block:
                groups.join(same[0].id, other.id)
    for block in by_block.values():
        sets = [shingles(p.text) for p in block]
        for i in range(len(block)):
            for j in range(i + 1, len(block)):
                if jaccard(sets[i], sets[j]) >= threshold:
                    groups.join(block[i].id, block[j].id)
    members: dict[str, list[Normalized]] = defaultdict(list)
    for posting in ordered:
        members[groups.find(posting.id)].append(posting)
    return list(members.values())


def is_stale(posted: date, as_of: date, limit: int = STALE_LIMIT_DAYS) -> bool:
    return (as_of - posted).days > limit


def classify(
    postings: list[Normalized],
    as_of: date,
    threshold: float = DEDUP_THRESHOLD,
    stale_limit: int = STALE_LIMIT_DAYS,
) -> dict[str, Decision]:
    result: dict[str, Decision] = {}
    for group in link_groups(postings, threshold):
        first = min(group, key=lambda p: (p.posted_date, p.id))
        stale = is_stale(first.posted_date, as_of, stale_limit)
        result[first.id] = Decision(KEEP, stale, first.id)
        for other in group:
            if other.id == first.id:
                continue
            if other.posted_date > first.posted_date:
                outcome = REPOST
            elif digest(other) == digest(first):
                outcome = EXACT
            else:
                outcome = NEAR
            result[other.id] = Decision(outcome, False, first.id)
    return result
