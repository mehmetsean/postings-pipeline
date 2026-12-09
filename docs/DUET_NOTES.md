# Duet notes

One line per decision made without asking.

- 2026-12-09: `make test` with the default `.venv` put the benchmark scratch folder inside the repo, so the benchmark test failed. Branch duet/make-test-scratch moves it to `~/.cache/postings-pipeline-bench` when `VENV` is relative and keeps `VENV-bench` when it is absolute (CI and `TZ_SCRATCH`).
- 2026-12-09: added CONTRIBUTING.md that repeats the README rule (no outside code, issues welcome). No other repo of the account had one to copy.
- 2026-12-09: PRs 14, 15 and 16 were left alone (open by the owner). Code fixes from this review avoid the files those PRs change, to keep them free of conflicts.
- 2026-12-09: the setup-uv bump (PR 2) cannot be run locally. Its old green run was on the self-hosted runner, where the setup-uv step is skipped, so it has not been checked yet.
