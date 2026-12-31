# dlt-sources

Shared [dlt](https://dlthub.com/) source packages for Havbruksdataforeningen members — one repo, one folder per source, each published as its own package.

> **Status: pre-1.0.** Each package is verified against its supplier's live API before release. Folders here may still move; what a package promises its users is covered by its own version.

## Source packages

| Source package | Description |
|---|---|
| [`dlt-source-aquabyte`](packages/dlt-source-aquabyte/) | Aquabyte — camera-based monitoring of farmed salmon (sites, pens, biomass, lice, welfare, environment) |
| [`dlt-source-barentswatch`](packages/dlt-source-barentswatch/) | BarentsWatch — one source per API, `fishhealth_source` so far: the weekly lice, treatment, disease and licence report per aquaculture locality, in detail or summarised across a production area, as reported to the Norwegian Food Safety Authority |
| [`dlt-source-elhub`](packages/dlt-source-elhub/) | Elhub — the metering points and hourly electricity metering values of your own organisation, via Maskinporten |
| [`dlt-source-optoscale`](packages/dlt-source-optoscale/) | Optoscale — camera-based monitoring of farmed fish (biomass, weight distributions, lice, health, behaviour, environment), per cage and fish group |

## Layout

A [uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/): each source is a folder with its **own** `pyproject.toml` — own name, own dependencies, own independent version. The root is never published, and the monorepo is invisible to consumers.

```
dlt-sources/
├── pyproject.toml                    ← workspace root
└── packages/
    ├── dlt-source-aquabyte/
    │   ├── pyproject.toml
    │   ├── src/dlt_source_aquabyte/  ← what a consumer installs
    │   ├── tests/
    │   └── examples/
    └── dlt-source-barentswatch/
        └── … the same layout
```

Adding a source = adding a folder; CI and conventions are inherited. Why it works this way: [`docs/monorepo.md`](docs/monorepo.md).

## Developing

```bash
uv sync --all-packages --all-groups   # one shared dev environment

cd packages/dlt-source-aquabyte       # each package has its own tests and lint config
uv run pytest    # offline by default; live API tests need -m integration
```

Build one package: `uv build --package dlt-source-aquabyte` (from the root). CI runs every package's format check, lint, and tests on every PR.

## Releasing

Versions are independent per package, and a tag names what it releases — `dlt-source-aquabyte/v0.2.0`, or a pre-release such as `…/v0.2.0rc1`: both go to PyPI. Trusted Publishing, no stored tokens.

The step-by-step guide, written for your first release, is [`docs/release.md`](docs/release.md).

## Contributing

[`CONTRIBUTING.md`](CONTRIBUTING.md) — setup and what to run before a pull request. Adding a package: [`docs/new-package.md`](docs/new-package.md). Open an issue first.

Security problems go to [`SECURITY.md`](SECURITY.md), not the issue tracker.

## License

[Apache-2.0](LICENSE), with a copy shipped in each package. A vendor's OpenAPI document stays that vendor's material — see the package's own README.
