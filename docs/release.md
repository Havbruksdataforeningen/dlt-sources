# Releasing a package

How to publish a new version of a source package to PyPI, written for your first release. Follow it top to bottom; every step shows the exact command.

The examples use `dlt-source-aquabyte` going from `0.1.0` to `0.2.0`. Substitute your package and versions.

Why the repo works this way: [`monorepo.md`](monorepo.md).

## The one thing to understand first

Each package in this repo is a separate package on PyPI, with its own version and its own users. Someone who installs `dlt-source-aquabyte` never sees this repo and must not be affected when another package changes. So **a release is always a release of one package**, never of the repo — and the git tag has to say which package it means:

```
dlt-source-aquabyte/v0.2.0
└──────┬──────────┘ └─┬──┘
   which package    which version
```

The publishing itself is automated. When you push a tag like that, [`release.yml`](../.github/workflows/release.yml) builds that one package and publishes it. Your job is the five steps that lead up to that push.

## Before you start

Start from a clean, current `main`:

```bash
git switch main
git pull
git status        # should say "working tree clean"
```

**Is this the package's very first release?** Then someone has to register it with PyPI once before anything can be published — do [First release of a package](#first-release-of-a-package) below before continuing.

## Step 1 — decide the new version

Look at what has changed since the last release:

```bash
git log dlt-source-aquabyte/v0.1.0..main -- packages/dlt-source-aquabyte/
```

and read the `Unreleased` section of `packages/dlt-source-aquabyte/CHANGELOG.md`.

Then pick which part of the version to bump. Judge by what changes **for someone using the package**, not by how much work it was:

| What changed for a user of the package | Bump | Example |
|---|---|---|
| A bug fix; nothing new, nothing removed | `patch` | 0.1.0 → 0.1.1 |
| Something new; existing pipelines keep working unchanged | `minor` | 0.1.0 → 0.2.0 |
| Existing pipelines break or produce different tables | `major` | 1.2.0 → 2.0.0 |

Not sure whether a change is breaking? Ask yourself: did a resource, column or parameter change name, type or meaning — or disappear? Did a default change? Would a pipeline written against the current release run unmodified and produce the same tables? If any answer is "no" or "not sure", treat it as breaking.

One special rule while a package is at `0.x`: being pre-1.0 is not permission to break things quietly. A breaking change gets a **minor** bump and says so at the top of the changelog entry.

### Is it proven yet?

A version can also say how sure you are of it. All of these are optional, and most releases need none:

| Version | Says | Bump |
|---|---|---|
| `0.2.0a1`, an alpha | Still changing: tables and parameters may change | `alpha` |
| `0.2.0b1`, a beta | The shape is settled; it has not run for real yet | `beta` |
| `0.2.0rc1`, a release candidate | Believed finished; becomes `0.2.0` unchanged if nothing turns up | `rc` |
| `0.2.0` | Final: it has run in a real pipeline | `stable` |

A pre-release is a real release on PyPI. Installers skip it unless a pipeline pins exactly that version, so a source can run in a real pipeline before its final version exists, and nobody else gets it by accident.

Both choices in one picture:

```mermaid
flowchart TD
    start(["What changes for someone using the package?"]) --> breaks{"Would an existing pipeline break,<br>or produce different tables?"}
    breaks -->|yes| zero{"Is the package at 0.x?"}
    zero -->|yes| minor_breaking["minor<br>and say so in the changelog"]
    zero -->|no| major["major"]
    breaks -->|no| adds{"Is there something new?"}
    adds -->|yes| minor["minor"]
    adds -->|"no, only fixes"| patch["patch"]
    minor_breaking --> trial
    major --> trial
    minor --> trial
    patch --> trial
    trial{"Should it run in a real pipeline<br>before the final version?"}
    trial -->|no| final(["Release it: 0.2.0"])
    trial -->|yes| settled{"Might tables or parameters<br>still change?"}
    settled -->|yes| alpha(["alpha: 0.2.0a1"])
    settled -->|no| finished{"Do you believe it is finished?"}
    finished -->|no| beta(["beta: 0.2.0b1"])
    finished -->|yes| candidate(["release candidate: 0.2.0rc1"])
```

## Step 2 — bump the version

On a new branch, let `uv` edit the version for you:

```bash
git switch -c release-aquabyte-0.2.0
uv version --package dlt-source-aquabyte --bump minor
```

This changes one line — `version` in `packages/dlt-source-aquabyte/pyproject.toml`. Check with `git diff` that that is all it changed.

## Optional: publish a pre-release

Before continuing you can publish a **pre-release** (step 1): it goes through the same tag, workflow and approval as a final version, so it also proves that the package builds, publishes and installs. Recommended for a first release or a risky change; skip ahead to step 3 otherwise. The example is a release candidate. An alpha or a beta works the same way, with `--bump alpha` or `--bump beta`.

On your release branch:

```bash
uv version --package dlt-source-aquabyte --bump minor --bump rc   # 0.1.0 -> 0.2.0rc1
git add packages/dlt-source-aquabyte/pyproject.toml uv.lock
git commit -m "Release candidate dlt-source-aquabyte 0.2.0rc1"
git push origin HEAD

uv run scripts/validate_release.py dlt-source-aquabyte/v0.2.0rc1
git tag -a dlt-source-aquabyte/v0.2.0rc1 -m 'dlt-source-aquabyte 0.2.0rc1'
git push origin dlt-source-aquabyte/v0.2.0rc1
```

The validator catches a reused candidate number before PyPI refuses it.

> **A package still at its initial version sets the candidate explicitly.** `--bump rc` derives the candidate from a *higher* release version, so it fails when `pyproject.toml` already holds the version you are about to release — `0.1.0 => 0.1.0rc1 didn't increase the version`. Pass the version instead: `uv version --package dlt-source-aquabyte 0.1.0rc1`, and use the matching `dlt-source-aquabyte/v0.1.0rc1` tag.

The workflow publishes it to PyPI once the run is approved. Then install it and check it works:

```bash
uv run --with 'dlt-source-aquabyte==0.2.0rc1' python -c 'import dlt_source_aquabyte'
```

A pipeline pins it the same way, `dlt-source-aquabyte==0.2.0rc1`. A pre-release stays listed on PyPI. One that must not be used is yanked on the project's PyPI page: it then installs only for a pin that names it.

If something is wrong, fix it on the branch and go to `rc2` with `uv version --package dlt-source-aquabyte --bump rc` (or an explicit `uv version --package dlt-source-aquabyte 0.1.0rc2` in the first-release case above) — PyPI refuses a version number that has already been used, so every attempt needs a fresh one.

When it looks good, drop the candidate marker and continue at step 3:

```bash
uv version --package dlt-source-aquabyte --bump stable   # 0.2.0rc1 -> 0.2.0
```

In the first-release case, set it back explicitly: `uv version --package dlt-source-aquabyte 0.1.0`.

## Step 3 — write the changelog entry

In `packages/dlt-source-aquabyte/CHANGELOG.md`, move the `Unreleased` content into a new section for this version:

```markdown
## [0.2.0] - 2026-08-14

### Added

- `welfare_scores` resource: per-pen fish welfare indicators from API v3.

### Fixed

- `biomass` no longer drops rows where `packing_method` is missing.
```

The date is the day you tag, not the day you write the entry — a release can sit on a branch for a while. The validator in step 5 checks it is present, real, not in the future, and no more than a week old, because nothing downstream notices a stale date.

The version number now lives in two places, and the tag will make it three. CI's `Versions` job checks that they agree on every pull request, so a bump that forgot the changelog — or a changelog entry no bump backs — fails here rather than at the tag, which is the point of no return.

Describe what a user of the package will notice, not what the commits say. If the release contains a breaking change (see the 0.x rule above), state it in bold at the top of the entry.

## Step 4 — open a pull request and get it merged

```bash
git add packages/dlt-source-aquabyte/pyproject.toml packages/dlt-source-aquabyte/CHANGELOG.md uv.lock
git commit -m "Release dlt-source-aquabyte 0.2.0"
git push origin HEAD
```

Open the pull request and get it reviewed and merged. The version that gets published is the one in `pyproject.toml`, so it must be on `main` before you tag — CI checks that the tag and the file agree, and stops the release if they do not.

## Step 5 — tag the merged commit

Once the pull request is merged, update your checkout and run the validator — it checks the tag you are about to create against `pyproject.toml`, the changelog and the index, before anything becomes permanent:

```bash
git switch main && git pull
uv run scripts/validate_release.py dlt-source-aquabyte/v0.2.0
```

When it says `Safe to tag`:

```bash
git tag -a dlt-source-aquabyte/v0.2.0 -m 'dlt-source-aquabyte 0.2.0'
git push origin dlt-source-aquabyte/v0.2.0
```

Two things to be careful about here:

- **Push the one tag by name, never `git push --tags`.** GitHub sends no event at all when more than three tags arrive at once, so the release would silently not run.
- **Pushing the tag is the point of no return.** PyPI never lets a version number be reused — not even after deleting it. If something is wrong, you fix it in a new version; you cannot re-release this one. The tag cannot be moved or deleted either: the repo's `release tags` ruleset blocks both, so a published version always points at the commit it was built from.

## What happens after the push

The workflow runs the same validator you ran in step 5, builds the package, and publishes it to PyPI, a pre-release (like `0.2.0rc1`) the same way as a final version. Watch it under the repo's **Actions** tab, then check the result at `https://pypi.org/p/dlt-source-aquabyte`.

Every version, a pre-release too, waits for approval in the `pypi` environment before it uploads. The environment accepts a deployment only from a tag matching `dlt-source-*/v*`, so a workflow run on a branch cannot publish. Be clear about what that approval is: the environment has one required reviewer and `prevent_self_review: false`, so with a single maintainer you approve your own run. It is a deliberate pause — a last chance to stop before the upload becomes permanent — not a second pair of eyes. Turning `prevent_self_review` on would block every release until there is a second maintainer.

## First release of a package

The workflow authenticates with **Trusted Publishing**: PyPI accepts the upload because the workflow matches a registered publisher, not because anyone holds a token. For a package that does not exist on PyPI yet, that registration is a **pending publisher**, and a human has to create it once, by hand, before the first publish. If it is missing, the release fails at the very last step with an `invalid-publisher` error that does not explain itself.

### Register the pending publisher

1. **Sign in** at [pypi.org](https://pypi.org/account/login/). It requires two-factor authentication before you can publish anything.
2. **Open the publishing page.** Your account menu, top right → **Your account** → **Publishing** in the left sidebar. Direct link: [pypi.org/manage/account/publishing](https://pypi.org/manage/account/publishing/).
3. **Choose the GitHub tab.** Under *Add a new pending publisher*, the providers are GitHub, Google, ActiveState and GitLab. Ours is GitHub.
4. **Fill in the five fields:**

   | Field | Value |
   |---|---|
   | PyPI Project Name | `dlt-source-<sourcename>` |
   | Owner | `Havbruksdataforeningen` |
   | Repository name | `dlt-sources` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

   `Owner` is the **GitHub** organization, not anything on PyPI. `Workflow name` is the filename, not the workflow's `name:`. `Environment name` is offered as optional — fill it in anyway; it is what stops a workflow run outside the reviewed environment from publishing.

5. **Click Add.** The publisher now appears under *Pending publishers* on the same page, and moves to the project itself after the first successful publish.

Two things this does not do:

- **It does not reserve the name.** The name is claimed the first time a publish actually runs, so check the name is still free, and do not leave a long gap between registering and releasing.
- **It does not need repeating per version.** One registration covers every future release of that package.

For a first release, publish a pre-release first: `0.1.0rc1` proves the whole chain — tag, workflow, publisher, install — before the final version is cut.

The environment name is `pypi` for every package, not one per package: [`release.yml`](../.github/workflows/release.yml) names it literally, and that GitHub environment already exists and already carries the required reviewers. Only the project name differs from what `dlt-source-aquabyte` registered.

### Who owns the project on PyPI

Nothing in that form says who owns the project on PyPI. It starts with a person, and moves to the association after its first release.

Havbruksdataforeningen has an organization on PyPI, [pypi.org/org/havbruksdataforeningen](https://pypi.org/org/havbruksdataforeningen/), and a released package belongs there. A new one cannot start there:

- **A pending publisher is created on an account's own Publishing page**, which makes the account that creates it the owner of that project once it publishes. There is no way to register one on behalf of someone else.
- **So whoever sets up a new package owns it at first**, and should register the pending publisher themselves. If you are adding `dlt-source-<sourcename>`, that is you.
- **After the first publish, move the project into the organization.** As an organization owner, go to **Your organizations → Manage → Projects**, pick the project and choose *Transfer existing project*. Only an organization owner can do this, and only for a project held by their own account, so each package is transferred by whoever owns it.

None of this affects publishing. Trusted Publishing matches the workflow, not the account, so a release runs the same before the move and after it.

Nothing downstream notices. The project keeps its URL, because PyPI's namespace is flat and organizations do not scope names, and it keeps its trusted publishers, because a publisher matches on the GitHub owner, repository, workflow and environment — none of which is affected by who owns the project on PyPI. Individual owners and maintainers keep their roles.

Reversing a transfer is not documented. Treat it as one way.

## Rules for the release workflow

If you change [`release.yml`](../.github/workflows/release.yml), `tests/test_workflows.py` holds the rules it must keep, each with its reason. `ing-bank/ordeq`, a uv workspace publishing to PyPI, uses the same tag scheme.
