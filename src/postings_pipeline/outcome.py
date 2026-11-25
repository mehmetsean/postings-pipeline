from dataclasses import dataclass
from typing import Any

MAX_REASON = 200


@dataclass(frozen=True)
class Outcome:
    fields: dict[str, Any] | None
    reason: str

    @property
    def failed(self) -> bool:
        return self.fields is None


def done(fields: dict[str, Any]) -> Outcome:
    return Outcome(fields, "")


def failed(reason: str) -> Outcome:
    return Outcome(None, reason[:MAX_REASON])
