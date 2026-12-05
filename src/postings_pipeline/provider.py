import re
from typing import Any, Protocol

import httpx

from postings_pipeline.load import short

DEFAULT_URL = "http://localhost:11434"
LOOPBACK = re.compile(r"http://(?:localhost|127\.0\.0\.1)(?::([1-9]\d{0,4}))?/?")
MAX_PORT = 65535
ERROR_TEXT = 100


class ProviderError(RuntimeError):
    pass


class Provider(Protocol):
    def complete(self, prompt: str) -> str: ...


class FakeProvider:
    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls = 0
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        self.calls += 1
        if self.calls > len(self.replies):
            raise ProviderError("fake provider has no scripted reply left")
        return self.replies[self.calls - 1]


def check_base_url(url: str) -> str:
    found = LOOPBACK.fullmatch(url)
    if found is None or int(found.group(1) or 0) > MAX_PORT:
        raise ProviderError(
            "base URL must be http://localhost or http://127.0.0.1, "
            "with an optional port"
        )
    return url.rstrip("/")


class OllamaProvider:
    def __init__(
        self,
        model: str,
        base_url: str = DEFAULT_URL,
        client: httpx.Client | None = None,
        timeout: float = 300.0,
        think: bool = False,
    ) -> None:
        self.model = model
        self.url = check_base_url(base_url) + "/api/generate"
        self.think = think
        if client is None:
            client = httpx.Client(
                timeout=timeout, trust_env=False, follow_redirects=False
            )
        self.client = client

    def complete(self, prompt: str) -> str:
        body = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "think": self.think,
            "options": {"temperature": 0},
        }
        try:
            answer = self.client.post(self.url, json=body)
        except httpx.HTTPError as problem:
            raise ProviderError(
                f"cannot reach Ollama: {type(problem).__name__}: "
                f"{short(problem, ERROR_TEXT)}"
            ) from None
        if answer.status_code != 200:
            text = short(answer.text, ERROR_TEXT)
            raise ProviderError(f"Ollama answered {answer.status_code}: {text}")
        return read_answer(answer)


def read_answer(answer: httpx.Response) -> str:
    try:
        data: Any = answer.json()
    except ValueError:
        raise ProviderError("Ollama answer is not JSON") from None
    text = data.get("response") if isinstance(data, dict) else None
    if not isinstance(text, str):
        raise ProviderError("Ollama answer has no text in response")
    return text
