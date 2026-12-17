"""The packaged `.dlt/*.example` files and the README's quick start are checked by using them."""

import re
import tomllib
from pathlib import Path

import pytest

from dlt_source_optoscale import optoscale_source
from tests.conftest import PASSWORD, USER_ID, FakeOptoscale, dlt_project, make_pipeline, run, source

PACKAGE = Path(__file__).parent.parent
CONFIG = (PACKAGE / ".dlt" / "config.toml.example").read_text()
SECRETS = (PACKAGE / ".dlt" / "secrets.toml.example").read_text()


def _use(tmp_path: Path, config: str) -> None:
    settings = tmp_path / ".dlt"
    settings.mkdir()
    (settings / "config.toml").write_text(config)
    (settings / "secrets.toml").write_text(
        SECRETS.replace("12345", USER_ID).replace("your-api-password-here", PASSWORD)
    )


def test_the_examples_supply_everything_the_source_needs(api: FakeOptoscale, tmp_path: Path, monkeypatch):
    _use(tmp_path, CONFIG)
    with dlt_project(tmp_path, monkeypatch):
        run(make_pipeline("from_examples"), optoscale_source(), "access_info", "available_data")
    (call,) = api.calls("access-control/available-data")
    assert call.params["from_date"] == "2015-01-01"


def test_the_commented_settings_reach_their_resources(api: FakeOptoscale, tmp_path: Path, monkeypatch):
    """Uncommented, every documented setting is one the source reads."""
    _use(tmp_path, re.sub(r"^# (\[|\w+ = )", r"\1", CONFIG, flags=re.MULTILINE))
    api.first = api.first.replace(month=10)
    with dlt_project(tmp_path, monkeypatch):
        loaded = optoscale_source()
        run(make_pipeline("commented"), loaded, "cage_behavior_hourly", "cage_biomass_daily_estimates")
    windows = api.windows("cages/1/behavior")
    assert (windows[0][0], windows[-1][1]) == ("2026-11-01", "2026-11-30")
    assert api.calls("cages/1/biomass/daily-estimates/sync")[0].params == {"daypart": "day"}


def test_the_readme_shows_the_packaged_secrets():
    blocks = re.findall(r"```toml\n(.*?)```", (PACKAGE / "README.md").read_text(), re.DOTALL)
    assert tomllib.loads(blocks[0]) == tomllib.loads(SECRETS)


@pytest.mark.parametrize("example", sorted((PACKAGE / "examples").glob("*.py")), ids=lambda path: path.name)
def test_an_example_runs(api: FakeOptoscale, example: Path, tmp_path: Path, monkeypatch):
    api.first = api.first.replace(month=10)
    _use(tmp_path, CONFIG)
    monkeypatch.chdir(tmp_path)
    with dlt_project(tmp_path, monkeypatch):
        exec(compile(example.read_text(), str(example), "exec"), {"__name__": "__main__"})  # noqa: S102


def test_every_table_is_in_the_readme():
    readme = (PACKAGE / "README.md").read_text()
    missing = [name for name in source().resources if f"`{name}`" not in readme]
    assert not missing


def test_the_readmes_json_recipe_keeps_one_column_per_key_and_the_record(api: FakeOptoscale):
    recipe = next(
        block
        for block in re.findall(r"```python\n(.*?)```", (PACKAGE / "README.md").read_text(), re.DOTALL)
        if "add_map" in block
    )
    made: dict = {"optoscale_source": source}
    exec(recipe, made)  # noqa: S102
    pipeline = make_pipeline("recipe")
    pipeline.run(made["table"]).raise_on_failed_jobs()
    columns = set(pipeline.default_schema.tables["cage_health"]["columns"])
    assert {name for name in columns if not name.startswith("_dlt")} == {"cage_id", "day", "payload"}
