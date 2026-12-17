"""What lands, and what a second run does to it."""

from datetime import timedelta

import pytest

from dlt_source_optoscale import NoCagesError
from dlt_source_optoscale.optoscale import WHOLE_SERIES, WINDOWED_SERIES
from tests.conftest import TODAY, FakeOptoscale, make_pipeline, open_rows, query, run, source

SERIES = [*WHOLE_SERIES, *WINDOWED_SERIES]


def test_a_run_fills_every_table(api: FakeOptoscale):
    pipeline = make_pipeline("all")
    run(pipeline, source())

    loaded = {table: query(pipeline, f"SELECT COUNT(*) FROM {table}")[0][0] for table in source().resources}
    assert all(loaded.values()), loaded
    assert len(open_rows(pipeline, "cages", "id")) == 2
    for series in SERIES:
        expected = 3 * len(series.variants)
        assert loaded[series.table] == expected, series.table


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


def test_a_key_that_reads_no_cages_fails_before_it_closes_anything(api: FakeOptoscale):
    pipeline = make_pipeline("lost_access")
    run(pipeline, source(), "cages")
    api.cages = {}
    with pytest.raises(Exception, match="names no cages") as failure:
        run(pipeline, source(), "cages")
    assert _caused_by(failure.value, NoCagesError)
    assert len(open_rows(pipeline, "cages", "id")) == 2


def _caused_by(error: BaseException | None, kind: type[BaseException]) -> bool:
    while error is not None:
        if isinstance(error, kind):
            return True
        error = error.__cause__ or error.__context__
    return False


def test_an_unchanged_run_adds_no_version(api: FakeOptoscale):
    pipeline = make_pipeline("unchanged")
    run(pipeline, source())
    tables = [name for name in source().resources if name not in {"access_info", "available_data"}]
    before = {table: query(pipeline, f"SELECT COUNT(*) FROM {table}") for table in tables}
    run(pipeline, source())
    assert {table: query(pipeline, f"SELECT COUNT(*) FROM {table}") for table in tables} == before


@pytest.mark.parametrize("table", ["cage_biomass_daily_estimates", "fish_group_biomass_daily_estimates"])
def test_a_corrected_weight_keeps_the_old_one_as_a_closed_version(api: FakeOptoscale, table: str):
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


@pytest.mark.parametrize("series", WHOLE_SERIES, ids=lambda series: series.table)
def test_a_day_optoscale_takes_away_is_closed(api: FakeOptoscale, series):
    pipeline = make_pipeline("taken_away")
    run(pipeline, source(), series.table)
    api.removed_days = {api.first}
    run(pipeline, source(), series.table)
    assert len(open_rows(pipeline, series.table, series.owner_id)) == 2 * len(series.variants)
    assert query(pipeline, f"SELECT COUNT(*) FROM {series.table}") == [(3 * len(series.variants),)]
