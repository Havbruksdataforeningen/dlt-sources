"""The packaged `.dlt/*.example` files and the README's quick start are checked by using them."""

import re
import tomllib
from pathlib import Path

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
    asked = api.windows("access-control/available-data")
    assert (len(asked), asked[-1][0]) == (141, "2015-01-01"), "a first run, 31 days at a time"


def test_the_commented_settings_reach_their_resources(api: FakeOptoscale, tmp_path: Path, monkeypatch):
    """Uncommented, every documented setting is one the source reads."""
    _use(tmp_path, re.sub(r"^# (\[|\w+ = )", r"\1", CONFIG, flags=re.MULTILINE))
    api.first = api.first.replace(month=10)
    with dlt_project(tmp_path, monkeypatch):
        loaded = optoscale_source()
        run(make_pipeline("commented"), loaded, "cage_behavior_hourly", "cage_lice_counts_daily")
    windows = api.windows("cages/1/behavior")
    assert (windows[0][0], windows[-1][1]) == ("2026-11-01", "2026-11-30")
    assert {one.params["count_type"] for one in api.calls("cages/1/lice-counts/daily")} == {"automatic"}


def test_the_readme_shows_the_packaged_secrets():
    blocks = re.findall(r"```toml\n(.*?)```", (PACKAGE / "README.md").read_text(), re.DOTALL)
    assert tomllib.loads(blocks[0]) == tomllib.loads(SECRETS)


def test_the_backfill_example_reads_a_period_longer_than_a_request_takes(
    api: FakeOptoscale, tmp_path: Path, monkeypatch
):
    """The fake refuses, as the API does, a request for more days than its route answers."""
    api.first = api.first.replace(year=2025)
    _use(tmp_path, CONFIG)
    monkeypatch.chdir(tmp_path)
    with dlt_project(tmp_path, monkeypatch):
        exec((PACKAGE / "examples" / "backfill.py").read_text(), {})  # noqa: S102
    for path in ("cages/1/behavior", "fish-groups/7/environment"):
        windows = api.windows(path)
        assert (windows[0][0], windows[-1][1]) == ("2026-01-01", "2026-06-30"), path


def test_the_readme_lists_the_tables_there_are():
    what_it_loads = (PACKAGE / "README.md").read_text().split("## What it loads")[1].split("\n## ")[0]
    rows = [line.split("|")[1] for line in what_it_loads.splitlines() if line.startswith("| `")]
    assert {name for row in rows for name in re.findall(r"`(\w+)`", row)} == set(source().resources)


def _readme_example(containing: str) -> str:
    blocks = re.findall(r"```python\n(.*?)```", (PACKAGE / "README.md").read_text(), re.DOTALL)
    return next(block for block in blocks if containing in block)


def test_the_readmes_json_recipe_keeps_the_key_columns_and_the_record(api: FakeOptoscale):
    made: dict = {"optoscale_source": source}
    exec(_readme_example("add_map"), made)  # noqa: S102
    pipeline = make_pipeline("recipe")
    run(pipeline, made["source"])
    for table, key in (("cage_health", {"cage_id", "day"}), ("cage_fish_groups", {"cage_id"}), ("access_info", set())):
        columns = set(pipeline.default_schema.tables[table]["columns"])
        assert {name for name in columns if not name.startswith("_dlt")} == key | {"payload"}, table


def test_the_readmes_variants_are_the_ones_asked_for(api: FakeOptoscale):
    chosen = source()
    exec(_readme_example("reporting_type="), {"source": chosen})  # noqa: S102
    run(make_pipeline("variants"), chosen, "cage_lice_counts_daily", "cage_scene_labels")
    lice = [(one.params["count_type"], one.params["reporting_type"]) for one in api.calls("cages/1/lice-counts/daily")]
    assert lice == [("automatic", "standard"), ("automatic", "reporting")]
    assert [one.params["daypart"] for one in api.calls("cages/1/scene-labels")] == ["day", "night"]


def test_the_script_to_copy_is_the_packaged_one_and_fetches_nothing_it_leaves_out(
    api: FakeOptoscale, tmp_path: Path, monkeypatch
):
    script = (PACKAGE / "examples" / "daily_load.py").read_text()
    assert _readme_example("LEFT_OUT") == script

    _use(tmp_path, CONFIG)
    monkeypatch.chdir(tmp_path)
    made: dict = {}
    with dlt_project(tmp_path, monkeypatch):
        exec(script, made)  # noqa: S102
    assert made["LEFT_OUT"] <= set(source().resources), "a misspelled table is loaded"
    assert not api.calls("locations/10/lice-counts/weekly")
    assert not api.calls("fish-groups/7/biomass/daily")
    assert {one.params.get("granularity") for one in api.calls("cages/1/behavior")} == {"hourly"}
    assert {one.params["count_type"] for one in api.calls("cages/1/lice-counts/daily")} == {"automatic"}
