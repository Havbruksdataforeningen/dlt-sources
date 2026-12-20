"""The packaged `.dlt/*.example` files and the README's quick start are checked by using them."""

import logging
import re
import runpy
import sys
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import dlt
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
        runpy.run_path(str(PACKAGE / "examples" / "backfill.py"))
    for path in ("cages/1/behavior", "fish-groups/7/environment"):
        windows = api.windows(path)
        assert (windows[0][0], windows[-1][1]) == ("2026-01-01", "2026-06-30"), path


def test_the_trial_run_asks_once_which_days_there_are_and_loads_its_three_tables(
    api: FakeOptoscale, tmp_path: Path, monkeypatch
):
    api.today = api.last = datetime.now(UTC).date()  # the script reads the clock
    api.first = api.today - timedelta(days=2)
    _use(tmp_path, CONFIG)
    monkeypatch.chdir(tmp_path)
    with dlt_project(tmp_path, monkeypatch):
        runpy.run_path(str(PACKAGE / "examples" / "trial_run.py"))
    assert len(api.calls("access-control/available-data")) == 1
    assert {one.path for one in api.requests if one.path.startswith("cages/")} == {
        "cages/1/health",
        "cages/1/lice-counts/daily",
    }


def test_the_current_rows_example_tells_a_corrected_day_from_what_it_was(
    api: FakeOptoscale, tmp_path: Path, monkeypatch
):
    """A day is loaded, and corrected in a later load. The first load is then dated to November."""
    _use(tmp_path, CONFIG)
    monkeypatch.chdir(tmp_path)
    with dlt_project(tmp_path, monkeypatch):
        pipeline = dlt.pipeline(pipeline_name="optoscale", destination="duckdb", dataset_name="optoscale_data")
        run(pipeline, optoscale_source(), "cage_health")
        api.changes = {api.last: {"temperature": 9.5}}
        run(pipeline, optoscale_source(), "cage_health")
        with pipeline.sql_client() as client:
            client.execute_sql(
                "UPDATE cage_health SET _dlt_valid_from = '2026-11-30'"
                " WHERE _dlt_valid_from = (SELECT MIN(_dlt_valid_from) FROM cage_health)"
            )
            columns = [column[0] for column in client.execute_sql("DESCRIBE cage_health") or []]
        made = runpy.run_path(str(PACKAGE / "examples" / "current_rows.py"))

    temperature = columns.index("temperature")
    now, on_a_day = ([row[temperature] for row in made[name]] for name in ("now", "on_a_day"))
    assert (len(now), now.count(9.5)) == (3, 1)
    assert (len(on_a_day), on_a_day.count(9.5)) == (3, 0)


def _readme_example(containing: str) -> str:
    blocks = re.findall(r"```python\n(.*?)```", (PACKAGE / "README.md").read_text(), re.DOTALL)
    return next(block for block in blocks if containing in block)


def _stand_in(monkeypatch, module: str, **names: Any) -> None:
    """A library a script in the README imports and this environment does not have, with only the names the example uses."""
    parts = module.split(".")
    for end in range(1, len(parts) + 1):
        monkeypatch.setitem(sys.modules, ".".join(parts[:end]), SimpleNamespace(**names))


def test_the_readmes_prefect_script_serves_a_flow_that_loads(api: FakeOptoscale, tmp_path: Path, monkeypatch):
    def flow(**options: Any):
        """Prefect's decorator. Serving the flow runs it once, as its schedule would."""
        return lambda load: SimpleNamespace(serve=lambda **schedule: load())

    _stand_in(monkeypatch, "prefect", flow=flow)
    _use(tmp_path, CONFIG)
    monkeypatch.chdir(tmp_path)
    with dlt_project(tmp_path, monkeypatch):
        exec(_readme_example("from prefect import"), {"__name__": "__main__"})  # noqa: S102
    assert api.calls("cages/1/health")


def _sent_to_azure(tmp_path: Path, monkeypatch) -> list[logging.LogRecord]:
    """Stands in for Azure's library: what the logger it is told of gets, ends up in the list."""
    sent: list[logging.LogRecord] = []
    to_azure = logging.Handler()
    to_azure.emit = sent.append  # type: ignore[method-assign]
    monkeypatch.setattr(logging.getLogger("optoscale"), "handlers", [])

    def configure_azure_monitor(logger_name: str) -> None:
        logging.getLogger(logger_name).addHandler(to_azure)

    _stand_in(monkeypatch, "azure.monitor.opentelemetry", configure_azure_monitor=configure_azure_monitor)
    _use(tmp_path, CONFIG)
    monkeypatch.chdir(tmp_path)
    return sent


def test_the_readmes_application_insights_script_sends_the_rows_of_each_table(
    api: FakeOptoscale, tmp_path: Path, monkeypatch
):
    sent = _sent_to_azure(tmp_path, monkeypatch)
    with dlt_project(tmp_path, monkeypatch):
        exec(_readme_example("configure_azure_monitor"), {})  # noqa: S102
    (line,) = sent
    assert (line.getMessage(), line.cages, line.cage_health) == ("Optoscale load finished", 2, 3)  # type: ignore[attr-defined]


def test_the_readmes_application_insights_script_sends_a_failed_run_with_its_traceback(
    api: FakeOptoscale, tmp_path: Path, monkeypatch
):
    sent = _sent_to_azure(tmp_path, monkeypatch)
    api.refusals = [(401, {})]
    with dlt_project(tmp_path, monkeypatch), pytest.raises(Exception, match="401"):
        exec(_readme_example("configure_azure_monitor"), {})  # noqa: S102
    (line,) = sent
    assert (line.getMessage(), bool(line.exc_info)) == ("Optoscale load failed", True)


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
    script = PACKAGE / "examples" / "daily_load.py"
    assert _readme_example("LEFT_OUT") == script.read_text()

    _use(tmp_path, CONFIG)
    monkeypatch.chdir(tmp_path)
    with dlt_project(tmp_path, monkeypatch):
        runpy.run_path(str(script))
    assert not api.calls("locations/10/lice-counts/weekly")
    assert not api.calls("fish-groups/7/biomass/daily")
    assert {one.params.get("granularity") for one in api.calls("cages/1/behavior")} == {"hourly"}
    assert {one.params["count_type"] for one in api.calls("cages/1/lice-counts/daily")} == {"automatic"}
