# Contributing

Pull requests are welcome from anyone.

## Open an issue first

A released package is a promise to everyone whose pipeline already uses it: same resources, same columns, same meaning. Deciding what a change should be is the expensive part, and an issue costs you less than a rejected pull request.

Say which package, what you are loading, and what the API actually returned — a response snippet beats a description of one.

Typos, broken links and wrong examples need no issue. Just open the pull request.

## Set up

You need [uv](https://docs.astral.sh/uv/) and nothing else; it installs Python for you.

```bash
git clone https://github.com/Havbruksdataforeningen/dlt-sources.git
cd dlt-sources
uv sync --all-packages --all-groups
```

Tests run offline and need no supplier credentials.

## Changing a package

Work inside the package directory — it owns its tests, lint config and version:

```bash
cd packages/dlt-source-aquabyte
uv run ruff format src tests examples
uv run ruff check --fix src tests examples
uv run pyright
uv run pytest                    # offline; -m integration hits the live API
```

CI runs all four against every package. The one required check is `CI OK`.

The repo-level suite checks what packages share — layout, metadata, the version number, the workflows. Run it from the root:

```bash
uv run pytest tests
```

Easy to forget:

- **A changelog entry** under `## [Unreleased]`, describing what a *consumer of the package* will notice. Skip it for changes they cannot see.
- **The `## Compatibility` table** in the package README, if the change moves which API version the package targets.

## Adding a new source package

APIs that no package's credentials open yet mean a new package, and the recipe for one is its own document: [`docs/new-package.md`](docs/new-package.md).

## Pull requests

Branch off `main`. Prefix PR titles with the package name when it concerns one:

```
dlt-source-aquabyte: type the fishType field on harvest_report
```

Say what you verified, not only what you changed. Keep unrelated changes out.

Releasing is separate from any pull request: [`docs/release.md`](docs/release.md).

## Conventions

What can be checked is checked: `uv run pytest tests` at the root, and each package's ruff, pyright and pytest. Terms come from [`GLOSSARY-MAP.md`](GLOSSARY-MAP.md) and the package's `GLOSSARY.md`. Why one repo holds many packages: [`docs/monorepo.md`](docs/monorepo.md).

## Licensing

[Apache-2.0](LICENSE). Opening a pull request licenses your contribution the same way. There is no CLA.
