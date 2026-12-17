"""The source against `specs/openapi.json`: its routes, its column hints, and what the spec leaves out."""

import pytest

from dlt_source_optoscale.optoscale import CAGE, WHOLE_SERIES, WINDOWED_SERIES
from tests.conftest import PREFIX, SPEC, UNDOCUMENTED, resolve, source

SERIES = [*WHOLE_SERIES, *WINDOWED_SERIES]
DLT_TYPES = {"number": {"bigint", "double"}, "string": {"text"}, "boolean": {"bool"}}

NOT_LOADED = {
    "cages/{cage_id}/laksvel/daily": "deprecated for /health",
    "cages/{cage_id}/laksvel/status": "deprecated for /health",
    "cages/{cage_id}/welfare/daily": "deprecated for /health",
    "locations/{location_id}/welfare/daily": "deprecated for /health",
    "cages/{cage_id}/biomass/daily-estimates": "its /sync answers the same records with the whole history",
    "fish-groups/{fishGroupId}/biomass/daily-from-view": "experimental, the same records as biomass/daily",
    "cages/{cage_id}/lice-counts/weekly": "the site's route answers every cage at once",
    "cages/{cage_id}/harvest-report": "the site's route answers every cage at once",
}
LOADED = {
    "access-control/my-access-info",
    "access-control/available-data",
    "cages",
    "cages/{id}",
    "cages/{id}/fish-groups",
    "cages/{cage_id}/biomass/daily-estimates/sync",
    "cages/{cage_id}/smolt-reports",
    "cages/{cage_id}/smolt-reports/{report_id}",
    "locations",
    "locations/{id}",
    "locations/{location_id}/lice-counts/weekly",
    "locations/{location_id}/harvest-report",
    "bioscopes",
    "bioscopes/{bioscope_id}",
}
RECORDS = {
    "cages": ("CageDto", "CageWithAccessLevelDto"),
    "locations": ("LocationDto", "LocationResponseDto"),
    "bioscopes": ("BioscopeResponseDto",),
    "cage_biomass_daily_estimates": ("EstimateDataDto",),
    "lice_counts_weekly": ("DailyLiceDataDto",),
    "harvest_reports": ("HarvestDataDto",),
    "smolt_reports": ("SmoltReportDetailDataDto",),
}


def _path(series) -> str:
    return f"cages/{{cage_id}}/{series.path}" if series.owner == CAGE else f"fish-groups/{{fishGroupId}}/{series.path}"


def test_every_route_is_loaded_or_left_out_for_a_reason():
    routes = {path.removeprefix(PREFIX) for path, methods in SPEC["paths"].items() if "get" in methods}
    assert routes == LOADED | {_path(series) for series in SERIES} | set(NOT_LOADED)


def test_the_undocumented_routes_still_are():
    """When one gets a schema, take it out of `UNDOCUMENTED`, and the fake is held to it."""
    without = {
        path.removeprefix(PREFIX)
        for path, methods in SPEC["paths"].items()
        if not methods["get"]["responses"]["200"].get("content")
    }
    assert without == UNDOCUMENTED


def _record_properties(table: str) -> dict:
    if table in RECORDS:
        return {k: v for name in RECORDS[table] for k, v in SPEC["components"]["schemas"][name]["properties"].items()}
    (series,) = [one for one in SERIES if one.table == table]
    path = _path(series) if _path(series) not in UNDOCUMENTED else f"cages/{{cage_id}}/{series.path}"
    body = SPEC["paths"][f"{PREFIX}{path}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    return resolve(resolve(body)["properties"][series.records]["items"])["properties"]


@pytest.mark.parametrize("table", [*RECORDS, *(series.table for series in SERIES)])
def test_column_hints_match_the_spec(table: str):
    """Every hint is on a field the API sends or an id the source adds, and no top-level number is missed."""
    added = {"cage_id", "fish_group_id", "location_id", "daypart"}
    declared = _record_properties(table)
    hinted = {
        name: column["data_type"]
        for name, column in source().resources[table].compute_table_schema()["columns"].items()
        if "data_type" in column and not name.startswith("_dlt")
    }
    assert set(hinted) <= set(declared) | added

    for name, data_type in hinted.items():
        if name in declared:
            assert data_type in DLT_TYPES[declared[name]["type"]], name
    numbers = {name for name, one in declared.items() if one.get("type") == "number"}
    if _is_borrowed(table):
        numbers -= added
    assert numbers <= set(hinted), f"{table}: no type for {numbers - set(hinted)}"


def _is_borrowed(table: str) -> bool:
    """A fish group's behaviour and environment are checked against the cage's records, which carry both ids."""
    return any(one.table == table and _path(one) in UNDOCUMENTED for one in SERIES)
