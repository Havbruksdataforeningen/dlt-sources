"""The source against `specs/openapi.json`: its routes, its decimals, and what the spec leaves out."""

import re

from dlt_source_optoscale.columns import DECIMALS
from dlt_source_optoscale.series import READ_LATEST, READ_WHOLE
from tests.conftest import PREFIX, SPEC, FakeOptoscale, make_pipeline, run, source

NOT_LOADED = {
    "cages/{cage_id}/laksvel/daily": "deprecated for /health",
    "cages/{cage_id}/laksvel/status": "deprecated for /health",
    "cages/{cage_id}/welfare/daily": "deprecated for /health",
    "locations/{location_id}/welfare/daily": "deprecated for /health",
    "cages/{cage_id}/biomass/daily-estimates": "its /sync answers the same records with the whole history",
    "fish-groups/{fishGroupId}/biomass/daily-from-view": "experimental, the same records as biomass/daily",
    "cages/{cage_id}/lice-counts/weekly": "the site's route answers every cage at once",
    "cages/{cage_id}/harvest-report": "the site's route answers every cage at once",
    "cages/{id}": "the list answers the same record, live",
    "locations/{id}": "the list answers the same record, live",
}
RECORDS = (
    "CageWithAccessLevelDto",
    "LocationResponseDto",
    "BioscopeResponseDto",
    "EstimateDataDto",
    "FishGroupEstimateDataDto",
    "BiomassDataDto",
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
OWNER_IN_PATH = {"cage": "cages/{cage_id}", "fish_group": "fish-groups/{fishGroupId}"}
NOT_AN_OPTION = {"from_date", "to_date", "since", "granularity"}


def test_a_run_asks_every_route_but_those_left_out_for_a_reason(api: FakeOptoscale):
    """The reasons there are: the API has deprecated the route, or it answers the records of one that is asked."""
    run(make_pipeline("routes"), source())
    routes = {path.removeprefix(PREFIX) for path, methods in SPEC["paths"].items() if "get" in methods}
    assert set(NOT_LOADED) <= routes, "a reason for a route the API no longer has"
    assert api.routes == routes - set(NOT_LOADED)


def test_a_series_has_every_option_of_its_route_and_starts_at_the_apis_default():
    for one in READ_WHOLE + READ_LATEST:
        for owner in one.owners:
            operation = SPEC["paths"][f"{PREFIX}{OWNER_IN_PATH[owner]}/{one.path}"]["get"]
            documented = {
                param["name"]: param["schema"]["default"]
                for param in operation["parameters"]
                if param["in"] == "query" and param["name"] not in NOT_AN_OPTION
            }
            assert documented == one.options, (owner, one.name)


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
