"""The source against `specs/openapi.json`: its routes, its decimals, and what the spec leaves out."""

import re

from dlt_source_optoscale.optoscale import DECIMALS, SERIES
from tests.conftest import PREFIX, SPEC, UNDOCUMENTED

NOT_LOADED = {
    "cages/{cage_id}/laksvel/daily": "deprecated for /health",
    "cages/{cage_id}/laksvel/status": "deprecated for /health",
    "cages/{cage_id}/welfare/daily": "deprecated for /health",
    "locations/{location_id}/welfare/daily": "deprecated for /health",
    "cages/{cage_id}/biomass/daily-estimates": "its /sync answers the same records with the whole history",
    "fish-groups/{fishGroupId}/biomass/daily": "the fields of biomass/daily-estimates, and the cage, which the stays say",
    "fish-groups/{fishGroupId}/biomass/daily-from-view": "experimental, the same records as biomass/daily",
    "cages/{cage_id}/lice-counts/weekly": "a 7-day weighted average of the daily counts",
    "locations/{location_id}/lice-counts/weekly": "a 7-day weighted average of the daily counts",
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
    "locations/{location_id}/harvest-report",
    "bioscopes",
    "bioscopes/{bioscope_id}",
}
RECORDS = (
    "CageDto",
    "CageWithAccessLevelDto",
    "LocationDto",
    "LocationResponseDto",
    "BioscopeResponseDto",
    "EstimateDataDto",
    "FishGroupEstimateDataDto",
    "DailyLiceDataDto",
    "FishGroupLiceDataDto",
    "HealthDayDataPointDto",
    "FishGroupHealthDayDto",
    "SceneLabelsDataPointDto",
    "FishGroupSceneLabelPointDto",
    "BehaviorDataPointDto",
    "EnvironmentDataPointDto",
    "WeightDistributionDayDto",
    "FishGroupWeightDistributionDayDto",
    "HarvestDataDto",
    "SmoltReportDetailDataDto",
)
"""The spec's name for a row of each table."""
WHOLE_NUMBER = re.compile(r"(^|_)(id|count|num|number)(_|$)")


def test_every_route_is_loaded_or_left_out_for_a_reason():
    routes = {path.removeprefix(PREFIX) for path, methods in SPEC["paths"].items() if "get" in methods}
    owner_in_path = {"cage": "cages/{cage_id}", "fish_group": "fish-groups/{fishGroupId}"}
    series = {f"{owner_in_path[owner]}/{one.path}" for one in SERIES for owner in one.owners}
    assert routes == LOADED | series | set(NOT_LOADED)


def test_the_undocumented_routes_still_are():
    """When one gets a schema, take it out of `UNDOCUMENTED`, and the fake is held to it."""
    without = {
        path.removeprefix(PREFIX)
        for path, methods in SPEC["paths"].items()
        if not methods["get"]["responses"]["200"].get("content")
    }
    assert without == UNDOCUMENTED


def test_every_number_of_a_row_is_a_decimal_or_named_as_a_whole_number():
    """A decimal dlt is left to infer lands in two columns. A new number in the spec has to be placed."""
    numbers = {
        name
        for record in RECORDS
        for name, declared in SPEC["components"]["schemas"][record]["properties"].items()
        if declared.get("type") == "number"
    }
    assert set(DECIMALS) <= numbers
    unplaced = {name for name in numbers - set(DECIMALS) if not WHOLE_NUMBER.search(name)}
    assert not unplaced
