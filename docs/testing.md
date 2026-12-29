# Testing

How tests are run here. **Not** how to write them — that is each package's own business.

## Each package owns its tests

A source package decides how it tests itself: what it fakes, what it asserts on, how it structures fixtures. One supplier's API might justify recorded responses; another might have a public sandbox worth testing against. The package author is the one who can make that call. [`packages/dlt-source-aquabyte/tests/`](../packages/dlt-source-aquabyte/tests/) is the worked example to copy from.

Each package configures pytest in its own `pyproject.toml`, so you can change markers or plugins without affecting anyone else. The one suite at the repo root, `tests/`, checks only what is no single package's business: the conventions packages share, the release workflow's rules, and that the version agrees across `pyproject.toml`, `CHANGELOG.md` and the git tag.

## CI has no supplier credentials

So whatever `uv run pytest` does in your package has to pass without them. Tests that need a real API stay out of the default run — `-m integration`, excluded by `addopts` — and are run by hand.

Every package's suite runs on every pull request, not only the ones you changed. That is simple and catches a change in one package that breaks another; make it smarter when it gets slow, not before. Coverage is printed, never enforced.

The one exception is a pull request that changes only docs: Markdown in the root, in `docs/`, in a package directory or in its `specs/`, and the `.dlt/*.toml.example` files. The suites read none of these, so the test jobs report without running them. Everything else still runs, including the root tests, which check links and changelogs, and the build, because a package's README is its PyPI page. The list is in the `test` job in [`ci.yml`](../.github/workflows/ci.yml); a file that is not on it means the suites run.

A test run writes only inside pytest's `tmp_path`, and CI fails if a `.duckdb` file or `~/.dlt/pipelines` appears. `dlt-source-aquabyte` points `DLT_LOCAL_DIR` and `DLT_DATA_DIR` at `tmp_path` in one fixture in its `conftest.py`; copy that.
