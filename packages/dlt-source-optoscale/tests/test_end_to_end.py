"""What lands, and what a second run does to it."""

from datetime import timedelta

import pytest

from dlt_source_optoscale.optoscale import SERIES
from tests.conftest import TODAY, FakeOptoscale, make_pipeline, open_rows, query, run, source

MEASUREMENTS = [f"{owner}_{series.name}" for series in SERIES for owner in series.owners]
READ_WHOLE = [f"{owner}_{series.name}" for series in SERIES for owner in series.owners if series.whole]


def test_a_run_fills_every_table(api: FakeOptoscale):
    pipeline = make_pipeline("all")
    run(pipeline, source())

    loaded = {table: query(pipeline, f"SELECT COUNT(*) FROM {table}")[0][0] for table in source().resources}
    assert all(loaded.values()), loaded
    assert len(open_rows(pipeline, "cages", "id")) == 2
    for table in MEASUREMENTS:
        assert loaded[table] == 3, f"{table}: a row per day until a consumer asks for more"


def test_the_primary_key_of_a_table_identifies_a_row(api: FakeOptoscale):
    pipeline = make_pipeline("keys")
    run(pipeline, source())
    for name, resource in source().resources.items():
        columns = resource.compute_table_schema()["columns"]
        key = ", ".join(column for column, hints in columns.items() if hints.get("primary_key"))
        if key:
            assert query(pipeline, f"SELECT COUNT(*) FROM {name} GROUP BY {key} HAVING COUNT(*) > 1") == [], name
        else:
            assert name in {"access_info", "cage_fish_groups"}, "the spec gives a stay no shape, so no key to name"


def test_nothing_but_get_is_sent(api: FakeOptoscale):
    run(make_pipeline("reads_only"), source())
    assert {one.method for one in api.requests} == {"GET"}


def test_a_cage_without_data_costs_no_measurement_request(api: FakeOptoscale):
    run(make_pipeline("no_fish_yet"), source())
    asked = {one.path for one in api.requests if one.path.startswith("cages/2")}
    assert asked == {"cages/2", "cages/2/fish-groups"}


def test_available_data_is_asked_once(api: FakeOptoscale):
    run(make_pipeline("one_question"), source())
    assert len(api.calls("access-control/available-data")) == 1


def test_cameras_before_fish_load_the_registers_and_nothing_else(api: FakeOptoscale):
    api.with_data, api.stays = set(), {}
    pipeline = make_pipeline("before_stocking")
    run(pipeline, source())
    assert len(open_rows(pipeline, "bioscopes", "bioscope_id")) == 1


def test_a_key_that_reads_no_cages_closes_nothing(api: FakeOptoscale):
    pipeline = make_pipeline("lost_access")
    run(pipeline, source(), "cages", "cage_health")
    api.cages = {}
    run(pipeline, source(), "cages", "cage_health")
    assert len(open_rows(pipeline, "cages", "id")) == 2
    assert len(open_rows(pipeline, "cage_health", "day")) == 3


def test_a_cage_optoscale_stops_listing_stays_open_and_a_changed_one_gets_a_version(api: FakeOptoscale):
    pipeline = make_pipeline("registers")
    run(pipeline, source(), "cages")
    listed = api._cage
    api.cages = {1: 10}
    api._cage = lambda cage, params: {**listed(cage, params), "name": "Renamed"}  # type: ignore[method-assign]
    run(pipeline, source(), "cages")

    versions = query(
        pipeline, "SELECT cage_id, name, _dlt_valid_to IS NULL FROM cages ORDER BY cage_id, _dlt_valid_from"
    )
    assert versions == [(1, "Pen 1", False), (1, "Renamed", True), (2, "Pen 2", True)]


def test_a_cage_optoscale_stops_listing_is_closed_where_configuration_says_so(api: FakeOptoscale, monkeypatch):
    monkeypatch.setenv("SOURCES__OPTOSCALE__CLOSE_UNLISTED", "true")
    pipeline = make_pipeline("authority")
    run(pipeline, source(), "cages")
    api.cages = {1: 10}
    run(pipeline, source(), "cages")
    assert query(pipeline, "SELECT cage_id, _dlt_valid_to IS NULL FROM cages ORDER BY cage_id") == [
        (1, True),
        (2, False),
    ]


def test_an_unchanged_run_adds_no_version(api: FakeOptoscale):
    pipeline = make_pipeline("unchanged")
    run(pipeline, source())
    tables = [name for name in source().resources if name not in {"access_info", "available_data"}]
    before = {table: query(pipeline, f"SELECT COUNT(*) FROM {table}") for table in tables}
    run(pipeline, source())
    assert {table: query(pipeline, f"SELECT COUNT(*) FROM {table}") for table in tables} == before


@pytest.mark.parametrize("table", ["cage_biomass_daily_estimates", "fish_group_biomass_daily_estimates"])
def test_a_whole_number_corrected_to_a_decimal_stays_in_its_column(api: FakeOptoscale, table: str):
    pipeline = make_pipeline("corrected")
    day = TODAY - timedelta(days=1)
    api.changes = {day: {"weight_estimated": 4000}}
    run(pipeline, source(), table)
    api.changes = {day: {"weight_estimated": 4100.5}}
    run(pipeline, source(), table)

    versions = query(
        pipeline,
        f"SELECT weight_estimated, _dlt_valid_to IS NULL FROM {table} WHERE day = '{day}' ORDER BY _dlt_valid_from",
    )
    assert versions == [(4000.0, False), (4100.5, True)]


@pytest.mark.parametrize("table", READ_WHOLE)
def test_a_day_optoscale_takes_away_is_closed(api: FakeOptoscale, table: str):
    pipeline = make_pipeline("taken_away")
    run(pipeline, source(), table)
    api.removed_days = {api.first}
    run(pipeline, source(), table)
    assert query(pipeline, f"SELECT COUNT(*), COUNT(_dlt_valid_to) FROM {table}") == [(3, 1)]


@pytest.mark.parametrize("table", ["cage_biomass_daily_estimates", "fish_group_biomass_daily", "cage_scene_labels"])
def test_narrowing_an_option_closes_the_days_taken_away_and_leaves_the_other_choices_alone(
    api: FakeOptoscale, table: str
):
    pipeline = make_pipeline("narrowed")
    every = source()
    every.resources[table].bind(daypart=["day", "night", "all"])
    run(pipeline, every, table)
    api.removed_days = {api.first}
    narrowed = source()
    narrowed.resources[table].bind(daypart=["day"])
    run(pipeline, narrowed, table)

    versions = query(pipeline, f"SELECT daypart, COUNT(*), COUNT(_dlt_valid_to) FROM {table} GROUP BY 1 ORDER BY 1")
    assert versions == [("all", 3, 0), ("day", 3, 1), ("night", 3, 0)]


def test_an_option_takes_one_value_as_it_takes_several(api: FakeOptoscale):
    lice = source()
    lice.resources["cage_lice_counts_daily"].bind(count_type="automatic", reporting_type=["standard", "reporting"])
    run(make_pipeline("lice"), lice, "cage_lice_counts_daily")
    asked = {(one.params["count_type"], one.params["reporting_type"]) for one in api.calls("cages/1/lice-counts/daily")}
    assert asked == {("automatic", "standard"), ("automatic", "reporting")}


def test_an_option_its_table_does_not_have_is_refused(api: FakeOptoscale):
    health = source()
    health.resources["cage_health"].bind(daypart=["day"])
    with pytest.raises(Exception, match="takes no daypart"):
        run(make_pipeline("misplaced"), health, "cage_health")
