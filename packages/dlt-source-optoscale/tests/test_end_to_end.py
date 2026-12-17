"""What lands, and what a second run does to it."""

from datetime import timedelta

import pytest

from dlt_source_optoscale.optoscale import SERIES
from tests.conftest import TODAY, FakeOptoscale, make_pipeline, open_rows, query, run, source

REQUESTS_PER_WINDOW = {f"{owner}_{series.name}": len(series.variants) for series in SERIES for owner in series.owners}
READ_WHOLE = [f"{owner}_{series.name}" for series in SERIES for owner in series.owners if not series.key]


def test_a_run_fills_every_table(api: FakeOptoscale):
    pipeline = make_pipeline("all")
    run(pipeline, source())

    loaded = {table: query(pipeline, f"SELECT COUNT(*) FROM {table}")[0][0] for table in source().resources}
    assert all(loaded.values()), loaded
    assert len(open_rows(pipeline, "cages", "id")) == 2
    for table, requests in REQUESTS_PER_WINDOW.items():
        assert loaded[table] == 3 * requests, table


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


def test_lice_are_asked_as_each_days_own_count_by_both_methods(api: FakeOptoscale):
    run(make_pipeline("lice"), source(), "cage_lice_counts_daily")
    asked = {(one.params["count_type"], one.params["reporting_type"]) for one in api.calls("cages/1/lice-counts/daily")}
    assert asked == {("automatic", "standard"), ("automatic", "reporting")}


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
    rows_per_day = REQUESTS_PER_WINDOW[table]
    assert query(pipeline, f"SELECT COUNT(*), COUNT(_dlt_valid_to) FROM {table}") == [(3 * rows_per_day, rows_per_day)]
