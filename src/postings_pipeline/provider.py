from typing import Protocol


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
