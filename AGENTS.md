# dlt-sources

A uv workspace of dlt source packages, one per supplier under `packages/`, each versioned and released on its own.

## Checks

In the package directory: `uv run ruff format src tests examples`, `uv run ruff check src tests examples`, `uv run pyright`, `uv run pytest`. At the root: `uv run pytest tests`, which checks the conventions every package shares and says what to change when one fails. CI runs all of them.

## What the checks cannot catch

- Source code: [`docs/source-guidelines.md`](docs/source-guidelines.md).
- Prose: [`docs/AGENTS.md`](docs/AGENTS.md). Domain terms: [`GLOSSARY-MAP.md`](GLOSSARY-MAP.md) and the package's `GLOSSARY.md`.
- A new package: [`docs/new-package.md`](docs/new-package.md). A release: [`docs/release.md`](docs/release.md).
- Issues are GitHub Issues, via `gh`: [`docs/issue-tracker.md`](docs/issue-tracker.md), labels in [`docs/triage-labels.md`](docs/triage-labels.md), domain docs in [`docs/domain.md`](docs/domain.md).
