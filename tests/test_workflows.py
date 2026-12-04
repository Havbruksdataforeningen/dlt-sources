"""The rules the GitHub workflows must keep, because breaking one is silent until a release goes wrong.

PyYAML is not declared here: it arrives with dlt, which every package depends on.
"""

from __future__ import annotations

import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
PACKAGES = REPO_ROOT / "packages"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _steps(workflow: dict):
    for job in workflow["jobs"].values():
        yield from job.get("steps", [])


RELEASE = _load("release.yml")


@pytest.mark.parametrize("name", sorted(p.name for p in WORKFLOWS.glob("*.yml")))
def test_actions_are_pinned_to_a_commit(name: str) -> None:
    """A tag can be moved under us; a SHA cannot. Dependabot keeps the pins current."""
    for step in _steps(_load(name)):
        if "uses" in step:
            assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"]), f"{name}: {step['uses']} is not SHA-pinned"


def test_publishing_identity_is_granted_per_job() -> None:
    assert RELEASE["permissions"] == {}
    for job_id, job in RELEASE["jobs"].items():
        if job.get("permissions", {}).get("id-token") == "write":
            assert job_id.startswith("publish-"), f"{job_id} holds id-token: write"


def test_environment_names_are_literal() -> None:
    """An environment named by an expression is created on the fly, with no protection rules."""
    environments = {job["environment"]["name"] for job in RELEASE["jobs"].values() if "environment" in job}
    assert environments == {"pypi", "testpypi"}


def test_only_the_pypa_action_publishes() -> None:
    """`uv publish` makes no PEP 740 attestations and hides trusted-publishing failures."""
    runs = " ".join(step.get("run", "") for step in _steps(RELEASE))
    assert "uv publish" not in runs
    assert "twine" not in runs
    for job_id, job in RELEASE["jobs"].items():
        if job.get("permissions", {}).get("id-token") == "write":
            uses = [step.get("uses", "") for step in job["steps"]]
            assert any(u.startswith("pypa/gh-action-pypi-publish@") for u in uses), f"{job_id} publishes some other way"


def test_release_builds_as_a_consumer_installs() -> None:
    builds = [s["run"] for s in _steps(RELEASE) if "uv build" in s.get("run", "")]
    assert builds
    assert all("--no-sources" in run for run in builds)


def test_ci_tests_the_ends_of_the_supported_python_range() -> None:
    """A floor nothing runs at is a floor nobody knows still holds; the classifiers promise the same range."""
    matrix = _load("ci.yml")["jobs"]["test"]["strategy"]["matrix"]["python-version"]
    floor, ceiling = (tuple(int(n) for n in v.split(".")) for v in (min(matrix, key=_minor), max(matrix, key=_minor)))
    for pyproject in sorted(PACKAGES.glob("*/pyproject.toml")):
        project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
        assert project["requires-python"] == f">={floor[0]}.{floor[1]}", f"{pyproject.parent.name}: CI floor differs"
        promised = sorted(
            _minor(c.rsplit(" ", 1)[-1]) for c in project["classifiers"] if re.fullmatch(r".*Python :: 3\.\d+", c)
        )
        assert promised == list(range(floor[1], ceiling[1] + 1)), f"{pyproject.parent.name}: classifiers vs CI"


def _minor(version: str) -> int:
    return int(version.split(".")[1])


@pytest.mark.parametrize(
    ("tag", "prerelease"),
    [
        ("dlt-source-devices/v1.0.0", "false"),
        ("dlt-source-aquabyte/v1.0.0b2", "true"),
        ("dlt-source-aquabyte/v0.2.0rc1", "true"),
        ("dlt-source-aquabyte/v0.2.0", "false"),
    ],
)
def test_the_tag_decides_pypi_or_testpypi(tag: str, prerelease: str, tmp_path: Path) -> None:
    """Text matching misreads both `dlt-source-devices` (looks like .dev) and `1.0.0b2` (looks final).

    Runs the release workflow's own parsing step, as GitHub would, and reads what it decided.
    """
    script = next(s for s in _steps(RELEASE) if s.get("id") == "meta")["run"]
    output = tmp_path / "github_output"
    env = {**os.environ, "REF_NAME": tag, "GITHUB_OUTPUT": str(output)}
    subprocess.run(["bash", "-c", script], env=env, check=True, capture_output=True)
    assert f"prerelease={prerelease}" in output.read_text().splitlines()
