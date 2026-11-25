import socket

import pytest

BLOCKED = "network access is blocked in tests"


def test_every_socket_entry_point_is_blocked() -> None:
    address = ("127.0.0.1", 9)
    with socket.socket() as sock:
        with pytest.raises(RuntimeError, match=BLOCKED):
            sock.connect(address)
        with pytest.raises(RuntimeError, match=BLOCKED):
            sock.connect_ex(address)
        with pytest.raises(RuntimeError, match=BLOCKED):
            sock.sendto(b"x", address)
    with pytest.raises(RuntimeError, match=BLOCKED):
        socket.create_connection(address)
    with pytest.raises(RuntimeError, match=BLOCKED):
        socket.getaddrinfo("localhost", 80)
