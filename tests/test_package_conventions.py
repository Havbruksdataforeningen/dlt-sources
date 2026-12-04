"""What every source package must agree on, checked so that nobody has to remember it.

A new package starts as a copy of an existing one (`docs/new-package.md`), and a copy keeps
the old supplier's name in places that fail quietly: a `package-data` key that matches no
package drops `py.typed` from the wheel, and a stale isort setting sorts the package's own
imports as third-party. These tests name each such place, so the failure says what to change.
"""

from __future__ import annotations

import ast
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGES = sorted(path for path in (REPO_ROOT / "packages").iterdir() if (path / "pyproject.toml").is_file())
TEMPLATE = REPO_ROOT / "packages" / "dlt-source-aquabyte"


def _pyproject(package: Path) -> dict:
    return tomllib.loads((package / "pyproject.toml").read_text(encoding="utf-8"))


def _import_name(package: Path) -> str:
    return package.name.replace("-", "_")


def _supplier(package: Path) -> str:
    return package.name.removeprefix("dlt-source-")


def _tracked(package: Path) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "--", str(package.relative_to(REPO_ROOT))],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return out.splitlines()


@pytest.fixture(params=PACKAGES, ids=lambda p: p.name)
def package(request: pytest.FixtureRequest) -> Path:
    return request.param


def test_folder_is_the_distribution_name(package: Path) -> None:
    # CI builds with `uv build --package "$(basename "$d")"`, which takes a distribution name.
    assert re.fullmatch(r"dlt-source-[a-z0-9]+", package.name)
    assert _pyproject(package)["project"]["name"] == package.name


def test_import_package_matches_the_distribution(package: Path) -> None:
    src = package / "src" / _import_name(package)
    assert (src / "__init__.py").is_file(), f"src/{_import_name(package)}/ is the import name"
    assert (src / "py.typed").is_file()


def test_metadata_names_this_package(package: Path) -> None:
    meta = _pyproject(package)
    import_name = _import_name(package)
    assert meta["tool"]["setuptools"]["package-data"] == {import_name: ["py.typed"]}, (
        "the package-data key is the import name; one that matches nothing drops py.typed from the wheel"
    )
    assert meta["tool"]["ruff"]["lint"]["isort"]["known-first-party"] == [import_name]
    urls = meta["project"]["urls"]
    for key in ("Homepage", "Changelog"):
        assert f"/packages/{package.name}" in urls[key], f"[project.urls] {key} still names another package"


def test_dunder_version_reads_this_distribution(package: Path) -> None:
    init = package / "src" / _import_name(package) / "__init__.py"
    calls = [
        node.args[0].value
        for node in ast.walk(ast.parse(init.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", None) == "version"
        and node.args
        and isinstance(node.args[0], ast.Constant)
    ]
    assert calls == [package.name], 'version("...") takes the distribution name, or import raises PackageNotFoundError'


def test_no_other_supplier_is_named(package: Path) -> None:
    """A copied package that still says `aquabyte` somewhere is a copy not finished."""
    others = {_supplier(p) for p in PACKAGES} - {_supplier(package)}
    scanned = [package / "pyproject.toml", *(package / "src").rglob("*.py")]
    for path in scanned:
        text = path.read_text(encoding="utf-8").lower()
        for other in others:
            assert other not in text, f"{path.relative_to(REPO_ROOT)} names {other}"


def test_tool_config_is_the_templates(package: Path) -> None:
    """Same formatter, linter, type checker and pytest defaults everywhere, so one command means one thing."""
    mine, template = _pyproject(package)["tool"], _pyproject(TEMPLATE)["tool"]
    for section in ("ruff", "pyright"):
        a, b = dict(mine[section]), dict(template[section])
        if section == "ruff":
            a["lint"] = {k: v for k, v in a["lint"].items() if k != "isort"}
            b["lint"] = {k: v for k, v in b["lint"].items() if k != "isort"}
        assert a == b, f"[tool.{section}] differs from {TEMPLATE.name}"
    assert mine["pytest"]["ini_options"]["addopts"] == template["pytest"]["ini_options"]["addopts"]
    assert _pyproject(package)["project"]["requires-python"] == _pyproject(TEMPLATE)["project"]["requires-python"]


def test_every_runtime_dependency_says_why(package: Path) -> None:
    """A consumer inherits every runtime dependency, so each one carries its reason as a comment."""
    text = (package / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(r"^dependencies = \[\n(.*?)^\]", text, re.MULTILINE | re.DOTALL)
    assert block, "no [project] dependencies list"
    previous = ""
    for line in block.group(1).splitlines():
        stripped = line.strip()
        if stripped.startswith('"'):
            assert previous.startswith("#"), f"{stripped} has no comment above it saying why it is needed"
        previous = stripped


def test_ships_the_files_a_consumer_reads(package: Path) -> None:
    assert (package / "LICENSE").read_bytes() == (REPO_ROOT / "LICENSE").read_bytes()
    assert (package / "GLOSSARY.md").is_file()
    assert re.search(r"^## Compatibility$", (package / "README.md").read_text(encoding="utf-8"), re.MULTILINE), (
        "README needs a ## Compatibility table: it is how a consumer knows which API version is targeted"
    )
    assert re.search(r"^## \[", (package / "CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE)


def test_only_example_dlt_config_is_tracked(package: Path) -> None:
    dlt_files = [f for f in _tracked(package) if "/.dlt/" in f]
    assert all(f.endswith(".example") for f in dlt_files), f"real .dlt config is tracked: {dlt_files}"


def test_test_folder_is_a_package(package: Path) -> None:
    # Two packages with a bare tests/test_sites.py collide under pytest's default import mode.
    assert (package / "tests" / "__init__.py").is_file()


def test_listed_where_a_reader_starts(package: Path) -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    glossary_map = (REPO_ROOT / "GLOSSARY-MAP.md").read_text(encoding="utf-8")
    assert f"(packages/{package.name}/)" in readme, "add a row to the table in the root README.md"
    assert f"(./packages/{package.name}/GLOSSARY.md)" in glossary_map, "add an entry to GLOSSARY-MAP.md"


def test_source_package_does_not_configure_logging(package: Path) -> None:
    """Handlers, levels and log routing are the consumer's; a source only emits on its named logger."""
    forbidden = re.compile(r"\b(basicConfig|addHandler|setLevel|dictConfig|fileConfig)\(")
    for path in (package / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not forbidden.search(text), f"{path.relative_to(REPO_ROOT)} configures logging"
