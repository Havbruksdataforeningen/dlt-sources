# Adding a new source package

How to add a new dlt source package to this repo, from copying the template folder to registering the project on PyPI. You need this only when no package's credentials open the API yet. Another API behind an existing package's login goes into that package (**Source package** in [`GLOSSARY-MAP.md`](../GLOSSARY-MAP.md)), and a change to a package that already exists is covered by [`CONTRIBUTING.md`](../CONTRIBUTING.md).

`packages/dlt-source-aquabyte/` is the template. There is no CI to write and no repository to create: the workspace globs `packages/*` and every CI job loops over it, so a new folder is picked up on the next push.

Throughout, `<sourcename>` is your supplier in lowercase — `aquabyte`, `fishtalk`, `barentswatch`. **A supplier with several APIs gets one package, not one per API**: each API becomes its own module under `src/`, named after it, exporting its own source and carrying its own OpenAPI document in `specs/`. They belong together because what a source package actually owns — the OAuth client, the base URL, the retry and rate-limiting discipline, the logging — is the supplier's, not the endpoint's; `dlt-source-barentswatch` holds `fishhealth.py` for that reason. Splitting is for a genuinely separate supplier, and the pipeline decides which sources it selects. Two spellings of the name matter and they are not interchangeable:

| | Looks like | Used for |
|---|---|---|
| **Distribution name** | `dlt-source-<sourcename>` | The folder, the PyPI project, the release tag, `pip install` |
| **Import name** | `dlt_source_<sourcename>` | The folder under `src/`, and every `import` |

**1. Copy the folder, named after the distribution.**

```bash
mkdir packages/dlt-source-<sourcename>
git archive HEAD packages/dlt-source-aquabyte \
  | tar -x --strip-components=2 -C packages/dlt-source-<sourcename>
mv packages/dlt-source-<sourcename>/src/dlt_source_{aquabyte,<sourcename>}
```

Copy through `git archive` rather than `cp -R`: you get the tracked files only, so no build residue, no `.duckdb` files and no local `.dlt/secrets.toml` come along.

**2. Rewrite the metadata, then let the root suite find what still names Aquabyte.**

In `pyproject.toml`, change `name`, `description` and `keywords`, and set `version = "0.1.0"`. Then, from the repo root:

```bash
uv sync --all-packages --all-groups     # picks up the new package, updates uv.lock
uv run pytest tests
```

`tests/test_package_conventions.py` names every place a copy goes quietly wrong — the `package-data` key, the isort setting, the project URLs, the `version("...")` call, tool settings that must stay identical to the template's, the listing in `README.md` and `GLOSSARY-MAP.md` — and what to change it to. Fix until it passes.

**3. Replace the contents.** Everything below is still Aquabyte's.

| Path | What to do |
|---|---|
| `src/`, `tests/`, `examples/` | Rewrite. One module per API, named after it, each exporting its own source. Tests must pass with no credentials — CI has none |
| `specs/` | Replace `openapi.json` with your supplier's spec, one file per API named after it (`fishhealth.json`), or drop the folder if they publish none |
| `.dlt/config.toml.example`, `.dlt/secrets.toml.example` | Rewrite for your config keys. These two are the only `.dlt/` files that belong in git; the real `config.toml` and `secrets.toml` are gitignored |
| `README.md` | Rewrite, keeping the `## Compatibility` table |
| `CHANGELOG.md` | Empty it down to `## [Unreleased]`, with one entry saying what the first release gives a consumer |
| `GLOSSARY.md` | Rewrite: the supplier's terms, as their API uses them |
| `REFERENCE.md` | Rewrite, or drop it until the package has operational detail worth separating from the README |

**4. Run the package checks** from [`CONTRIBUTING.md`](../CONTRIBUTING.md#changing-a-package), and build it the way the release will: `uv build --package dlt-source-<sourcename> --no-sources`.

**5. Open the pull request.** Include the changed `uv.lock`.

**6. Register the project on PyPI — before the first release, not now.**

Nothing in steps 1–5 touches PyPI, and the package can sit merged and unreleased for as long as you like. But the first release fails at the last step unless a **pending publisher** exists on both indexes, so do this before tagging: [`release.md`](release.md#first-release-of-a-package). It is a form on each of pypi.org and test.pypi.org, filled in the same way, and whoever fills it in owns the project — Havbruksdataforeningen's PyPI organization is still awaiting approval.
