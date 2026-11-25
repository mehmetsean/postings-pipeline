"""Save the replies of local Ollama models for a generator folder.

Usage: python scripts/record_replies.py DIR --model qwen3:8b --model llama3.2:3b
DIR holds postings.jsonl from the generator. This needs Ollama running on
localhost:11434 with the models pulled. Tests and CI never run it.
It writes data/replies.jsonl and data/NOTICE.txt (use --out for another folder).
Score the saved replies with: python scripts/eval.py DIR --replies data/replies.jsonl
"""

import sys

from postings_pipeline.provider import OllamaProvider
from postings_pipeline.record import main

if __name__ == "__main__":
    sys.exit(main(None, OllamaProvider))
