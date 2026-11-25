# Third-party notices

Runtime dependencies: jsonschema (pinned 4.26.0), httpx (pinned 0.28.1) and rfc3986-validator (pinned 0.1.1). Dev tools: pytest, pytest-cov, hypothesis, ruff, mypy and types-jsonschema. The build tool hatchling (1.33.0) builds the package. Each keeps its own license. Packages these install keep their own licenses too. Licenses as listed in the installed package metadata (check: `python scripts/list_licenses.py`):

- jsonschema 4.26.0: MIT
- httpx 0.28.1: BSD-3-Clause
- rfc3986-validator 0.1.1: MIT (the metadata reads "MIT license")
- pytest: MIT
- pytest-cov: MIT
- hypothesis: MPL-2.0
- ruff: MIT
- mypy: MIT
- types-jsonschema: Apache-2.0

hatchling is the build backend and is not installed in the check environment. Its license is MIT. Check: `gh api repos/pypa/hatch/license --jq .license.spdx_id`.
