# dlt-sources

A uv workspace of dlt source packages, one per supplier under `packages/`, each versioned and released on its own.

## Checks

In the package directory: `uv run ruff format src tests examples`, `uv run ruff check src tests examples`, `uv run pyright`, `uv run pytest`. At the root: `uv run pytest tests`, which checks the conventions every package shares and says what to change when one fails. CI runs all of them.
