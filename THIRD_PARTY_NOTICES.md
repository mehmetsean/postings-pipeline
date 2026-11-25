# Third-party notices

Versions of packages that httpx installs are not pinned, so they are listed without a version.

Runtime dependencies: jsonschema (pinned 4.26.0), httpx (pinned 0.28.1) and rfc3986-validator (pinned 0.1.1). Dev tools: pytest, pytest-cov, hypothesis, ruff, mypy and types-jsonschema. The build tool hatchling (1.33.0) builds the package. Each keeps its own license. Packages these install keep their own licenses too. Licenses as listed in the installed package metadata (check: `python scripts/list_licenses.py`):

- jsonschema 4.26.0: MIT
- httpx 0.28.1: BSD-3-Clause
- rfc3986-validator 0.1.1: MIT (the metadata reads "MIT license")
- httpcore: BSD-3-Clause (installed by httpx)
- h11: MIT (installed by httpx)
- anyio: MIT (installed by httpx)
- certifi: MPL-2.0 (installed by httpx)
- idna: BSD-3-Clause (installed by httpx)
- attrs: MIT (installed by jsonschema)
- referencing: MIT (installed by jsonschema)
- jsonschema-specifications: MIT (installed by jsonschema)
- rpds-py: MIT (installed by jsonschema)
- typing-extensions: PSF-2.0 (installed by jsonschema)
- pytest: MIT
- pytest-cov: MIT
- hypothesis: MPL-2.0
- ruff: MIT
- mypy: MIT
- types-jsonschema: Apache-2.0

hatchling is the build backend and is not installed in the check environment. Its license is MIT. Check: `gh api repos/pypa/hatch/license --jq .license.spdx_id`.

Models: `qwen3:8b` and `llama3.2:3b` run in a local Ollama and are not part of this repository. Each keeps its own license (check: `ollama show qwen3:8b --license` prints the Apache License 2.0, `ollama show llama3.2:3b --license` prints the Llama 3.2 Community License Agreement). The saved replies in `data/replies.jsonl` are model output. Built with Llama: the `llama3.2:3b` replies come from a model under the Llama 3.2 Community License. Ollama is a separate program and is not installed by this package.
