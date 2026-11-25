from postings_pipeline.baseline import regex_extract
from postings_pipeline.cache import Cache, cache_key
from postings_pipeline.normalize import clean_text
from postings_pipeline.outcome import Outcome, done, failed
from postings_pipeline.prompt import PROMPT_VERSION, build_prompt, retry_prompt
from postings_pipeline.provider import Provider
from postings_pipeline.reply import ReplyError, read_reply

MAX_ATTEMPTS = 3


class Extractor:
    def __init__(
        self,
        provider: Provider,
        model: str,
        cache: Cache | None = None,
        version: str = PROMPT_VERSION,
    ) -> None:
        self.provider = provider
        self.model = model
        self.cache = cache
        self.version = version
        self.cache_hits = 0
        self.model_calls = 0

    def extract(self, raw_text: str) -> Outcome:
        text = clean_text(raw_text)
        key = cache_key(self.model, self.version, text)
        if self.cache is not None:
            stored = self.cache.get(key)
            if stored is not None:
                self.cache_hits += 1
                return stored
        outcome = self.ask(text)
        if self.cache is not None:
            self.cache.put(key, outcome)
        return outcome

    def ask(self, text: str) -> Outcome:
        first = build_prompt(text)
        prompt = first
        error = ""
        for _ in range(MAX_ATTEMPTS):
            self.model_calls += 1
            reply = self.provider.complete(prompt)
            try:
                return done(read_reply(reply))
            except ReplyError as problem:
                error = str(problem)
            prompt = retry_prompt(first, error)
        return failed(f"failed after {MAX_ATTEMPTS} attempts: {error}")


def regex_outcome(text: str) -> Outcome:
    return done(regex_extract(text))
