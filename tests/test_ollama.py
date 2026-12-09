import json
import re

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from postings_pipeline import provider as provider_module
from postings_pipeline.extract import Extractor
from postings_pipeline.provider import OllamaProvider, ProviderError
from replies import GOOD

GOOD_REPLY = json.dumps(GOOD)


def make(handler: httpx.MockTransport, **kwargs: object) -> OllamaProvider:
    client = httpx.Client(transport=handler)
    return OllamaProvider("qwen3:8b", client=client, **kwargs)  # type: ignore[arg-type]


def answer(text: str) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"response": text, "done": True})

    return httpx.MockTransport(handle)


def test_request_body_and_url() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"response": "ok"})

    provider = make(httpx.MockTransport(handle))
    assert provider.complete("hello") == "ok"
    assert len(seen) == 1
    assert str(seen[0].url) == "http://localhost:11434/api/generate"
    assert seen[0].method == "POST"
    assert json.loads(seen[0].content) == {
        "model": "qwen3:8b",
        "prompt": "hello",
        "stream": False,
        "format": "json",
        "think": False,
        "options": {"temperature": 0},
    }


def test_custom_port_on_loopback() -> None:
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={"response": "ok"})

    client = httpx.Client(transport=httpx.MockTransport(handle))
    provider = OllamaProvider("m", base_url="http://127.0.0.1:9999/", client=client)
    provider.complete("x")
    assert seen == ["http://127.0.0.1:9999/api/generate"]


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "http://localhost.evil.com",
        "http://127.0.0.1.evil.com:11434",
        "http://localhost@evil.com:11434",
        "http://evil.com#@localhost",
        "http://evil.com/?x=localhost",
        "http://192.168.1.5:11434",
        "http://0.0.0.0:11434",
        "http://[::1]:11434",
        "https://localhost:11434",
        "ftp://localhost",
        "localhost:11434",
        "",
        "http://",
        "http://localhost:notaport",
        "http://localhost:99999",
        "http://localhost:0",
        "http://localhost:00080",
        "http://LOCALHOST:11434",
        "http://evil.com\\@localhost",
        "http://localhost:11434/extra",
        "http://localhost:11434?x=1",
        " http://localhost:11434",
        "http://localhost:11434\n",
        "http://LOCALHOST.evil.com",
    ],
)
def test_other_hosts_are_refused(url: str) -> None:
    with pytest.raises(ProviderError, match=re.escape("base URL must be")):
        OllamaProvider("m", base_url=url, client=httpx.Client())


@settings(deadline=None)
@given(host=st.from_regex(r"[a-z0-9.-]{1,30}", fullmatch=True))
def test_any_other_host_is_refused(host: str) -> None:
    if host in ("localhost", "127.0.0.1"):
        return
    with pytest.raises(ProviderError, match=re.escape("base URL must be")):
        OllamaProvider("m", base_url=f"http://{host}:11434", client=httpx.Client())


def test_client_is_built_without_proxy_or_redirects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}
    real = httpx.Client

    def spy(**kwargs: object) -> httpx.Client:
        seen.update(kwargs)
        return real(transport=answer("ok"))

    monkeypatch.setattr(provider_module.httpx, "Client", spy)
    OllamaProvider("m", timeout=7.5)
    assert seen == {"timeout": 7.5, "trust_env": False, "follow_redirects": False}


def test_think_option_is_sent() -> None:
    seen: list[object] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content)["think"])
        return httpx.Response(200, json={"response": "ok"})

    make(httpx.MockTransport(handle), think=True).complete("x")
    assert seen == [True]


def test_connection_error_is_clean() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(ProviderError, match=re.escape("cannot reach Ollama")):
        make(httpx.MockTransport(handle)).complete("x")


def test_timeout_is_clean() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    with pytest.raises(ProviderError, match=re.escape("cannot reach Ollama")):
        make(httpx.MockTransport(handle)).complete("x")


@pytest.mark.parametrize("status", [404, 500, 503, 307])
def test_http_error_is_clean(status: int) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="model missing")

    with pytest.raises(ProviderError, match=re.escape(f"Ollama answered {status}")):
        make(httpx.MockTransport(handle)).complete("x")


def test_http_error_text_is_escaped() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="bad\x1b[31m\nmodel")

    message = "Ollama answered 500: bad\\x1b[31m\\nmodel"
    with pytest.raises(ProviderError, match=re.escape(message) + "$"):
        make(httpx.MockTransport(handle)).complete("x")


def test_http_error_text_stops_before_an_escape() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="x" * 97 + "\x1bzzz")

    message = "Ollama answered 500: " + "x" * 97
    with pytest.raises(ProviderError, match=re.escape(message) + "$"):
        make(httpx.MockTransport(handle)).complete("x")


def test_unreachable_text_stops_before_an_escape() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("x" * 97 + "\x1bzzz")

    message = "cannot reach Ollama: ConnectError: " + "x" * 97
    with pytest.raises(ProviderError, match=re.escape(message) + "$"):
        make(httpx.MockTransport(handle)).complete("x")


def test_http_error_text_is_cut() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="x" * 5000)

    with pytest.raises(ProviderError) as info:
        make(httpx.MockTransport(handle)).complete("x")
    assert len(str(info.value)) < 300


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"not json", "Ollama answer is not JSON"),
        (b"\xff\xfe", "Ollama answer is not JSON"),
        (b"[1, 2]", "Ollama answer has no text in response"),
        (b'{"done": true}', "Ollama answer has no text in response"),
        (b'{"response": 5}', "Ollama answer has no text in response"),
        (b'{"response": null}', "Ollama answer has no text in response"),
    ],
)
def test_bad_answer_body_is_clean(content: bytes, message: str) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=content)

    with pytest.raises(ProviderError, match=re.escape(message)):
        make(httpx.MockTransport(handle)).complete("x")


def test_empty_reply_text_is_returned_as_is() -> None:
    assert make(answer("")).complete("x") == ""


def test_think_block_is_stripped_by_the_reply_parser() -> None:
    text = "<think>I should pick staff.</think>\n" + GOOD_REPLY
    extractor = Extractor(make(answer(text)), "qwen3:8b")
    outcome = extractor.extract("Some posting text.")
    assert outcome.fields == GOOD
    assert extractor.model_calls == 1


def test_provider_error_is_not_cached_or_retried() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    extractor = Extractor(make(httpx.MockTransport(handle)), "qwen3:8b")
    with pytest.raises(ProviderError):
        extractor.extract("Some posting text.")
    assert extractor.model_calls == 1
