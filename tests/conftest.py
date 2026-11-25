import socket
from typing import Any

import pytest

from postings_pipeline.generate import EVAL_SEED, EVAL_SIZE, TUNING_SEED, generate


@pytest.fixture(autouse=True)
def block_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise RuntimeError("network access is blocked in tests")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


Data = tuple[list[dict[str, object]], list[dict[str, object]], dict[str, Any]]


@pytest.fixture(scope="session")
def eval_set() -> Data:
    return generate(EVAL_SEED, EVAL_SIZE)


@pytest.fixture(scope="session")
def tuning_set() -> Data:
    return generate(TUNING_SEED, EVAL_SIZE)
