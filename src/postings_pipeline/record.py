import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from postings_pipeline.evaluate import load_texts
from postings_pipeline.load import LoadError, os_message, short
from postings_pipeline.provider import Provider, ProviderError
from postings_pipeline.replay import SavedReply, record_model, write_replies

Factory = Callable[[str], Provider]


def record(
    folder: Path,
    out: Path,
    models: list[str],
    make_provider: Factory,
    say: Callable[[str], None] = print,
) -> list[SavedReply]:
    if len(set(models)) != len(models):
        raise ProviderError("each model can be given only once")
    texts = load_texts(folder)
    saved: list[SavedReply] = []
    for model in models:
        say(f"recording {short(model)} on {len(texts)} postings")
        saved += record_model(make_provider(model), model, texts)
        write_replies(out, saved)
        say(f"saved {len(saved)} replies so far")
    return saved


def main(argv: list[str] | None, make_provider: Factory) -> int:
    parser = argparse.ArgumentParser(description="Save model replies for a folder.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data"))
    parser.add_argument("--model", action="append", required=True)
    args = parser.parse_args(argv)
    try:
        record(args.folder, args.out, args.model, make_provider)
    except (LoadError, ProviderError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(
            f"error: cannot write the replies: {os_message(error)}",
            file=sys.stderr,
        )
        return 1
    return 0
