"""Column hints: the API's own field names, typed per `specs/openapi.json`.

Every top-level number is hinted. JSON has one number type, so a weight that arrives as `8` one day and
`8.2` the next would otherwise split into two columns. Dates and timestamps stay text, as the API sends
them: their offset is the site's own.
"""

from collections.abc import Iterable

from dlt.common.schema.typing import TColumnSchema, TTableSchemaColumns


def _columns(
    key: Iterable[str] = (), text: Iterable[str] = (), bigint: Iterable[str] = (), double: Iterable[str] = ()
) -> TTableSchemaColumns:
    columns: TTableSchemaColumns = {
        **{name: TColumnSchema(name=name, data_type="text") for name in text},
        **{name: TColumnSchema(name=name, data_type="bigint") for name in bigint},
        **{name: TColumnSchema(name=name, data_type="double") for name in double},
    }
    for name in key:
        columns[name] = {**columns[name], "nullable": False}
    return columns


_ESTIMATE = {
    "bigint": ("measurement_count", "measurement_count_20day"),
    "double": (
        "temperature",
        "growth",
        "weight_estimated",
        "weight",
        "confidence_weight",
        "relative_growth_index",
        "specific_growth_rate",
        "condition_factor",
        "coefficient_variation",
    ),
}
_LICE = ("adult_female", "mobile", "caligus_elongatus", "min_depth", "max_depth", "average_depth")

CAGE_COLUMNS = _columns(key=["id"], bigint=["id", "cage_id"])
LOCATION_COLUMNS = _columns(key=["id"], bigint=["id", "location_id", "aquaculture_site_id"])
BIOSCOPE_COLUMNS = _columns(
    key=["bioscope_id"],
    text=["last_alive", "timestamp_last"],
    bigint=["bioscope_id"],
    double=["roll_last", "pitch_last", "depth_last"],
)
CAGE_FISH_GROUP_COLUMNS = _columns(key=["cage_id"], bigint=["cage_id"])

CAGE_BIOMASS_DAILY_ESTIMATES_COLUMNS = _columns(
    key=["cage_id", "day", "daypart"],
    text=["day", "daypart", "updated_at"],
    bigint=["cage_id", "fish_group_id", *_ESTIMATE["bigint"]],
    double=_ESTIMATE["double"],
)
FISH_GROUP_BIOMASS_DAILY_ESTIMATES_COLUMNS = _columns(
    key=["fish_group_id", "day", "daypart"],
    text=["day", "daypart", "updated_at"],
    bigint=["fish_group_id", *_ESTIMATE["bigint"]],
    double=_ESTIMATE["double"],
)
FISH_GROUP_BIOMASS_DAILY_COLUMNS = _columns(
    key=["fish_group_id", "cage_id", "day", "daypart"],
    text=["day", "daypart"],
    bigint=["fish_group_id", "cage_id", "measurement_count"],
    double=["condition_factor", "coefficient_variation", "temperature"],
)
CAGE_LICE_COUNTS_DAILY_COLUMNS = _columns(
    key=["cage_id", "date", "count_type", "reporting_type"],
    text=["date", "week", "count_type", "reporting_type"],
    bigint=["cage_id", "fish_group_id", "fish_count"],
    double=_LICE,
)
FISH_GROUP_LICE_COUNTS_DAILY_COLUMNS = _columns(
    key=["fish_group_id", "date", "count_type", "reporting_type"],
    text=["date", "week", "count_type", "reporting_type"],
    bigint=["fish_group_id", "fish_count"],
    double=_LICE,
)
LICE_COUNTS_WEEKLY_COLUMNS = _columns(
    key=["location_id", "cage_id", "date"],
    text=["date", "week", "count_type", "reporting_type"],
    bigint=["location_id", "cage_id", "fish_group_id", "fish_count"],
    double=_LICE,
)
CAGE_HEALTH_COLUMNS = _columns(
    key=["cage_id", "day"], text=["day"], bigint=["cage_id", "fish_group_id"], double=["temperature"]
)
FISH_GROUP_HEALTH_COLUMNS = _columns(
    key=["fish_group_id", "day"], text=["day"], bigint=["fish_group_id"], double=["temperature"]
)
CAGE_SCENE_LABELS_COLUMNS = _columns(
    key=["cage_id", "date", "daypart"],
    text=["date", "daypart"],
    bigint=["cage_id", "fish_group_id", "total_count"],
)
FISH_GROUP_SCENE_LABELS_COLUMNS = _columns(
    key=["fish_group_id", "date", "daypart"], text=["date", "daypart"], bigint=["fish_group_id", "total_count"]
)
CAGE_TIMESTAMP_COLUMNS = _columns(key=["cage_id", "timestamp"], text=["timestamp"], bigint=["cage_id", "fish_group_id"])
FISH_GROUP_TIMESTAMP_COLUMNS = _columns(
    key=["fish_group_id", "timestamp"], text=["timestamp"], bigint=["fish_group_id"]
)
CAGE_WEIGHT_DISTRIBUTION_COLUMNS = _columns(
    key=["cage_id", "day", "daypart_tag"], text=["day", "daypart_tag"], bigint=["cage_id", "fish_group_id"]
)
FISH_GROUP_WEIGHT_DISTRIBUTION_COLUMNS = _columns(
    key=["fish_group_id", "day", "daypart_tag"], text=["day", "daypart_tag"], bigint=["fish_group_id"]
)

HARVEST_REPORT_COLUMNS = _columns(
    key=["location_id", "cage_id", "harvest_report_id"],
    text=["created_at", "harvest_day", "last_feeding_day", "start_time", "stop_time"],
    bigint=[
        "location_id",
        "cage_id",
        "harvest_report_id",
        "fish_group_id",
        "num_measurements",
        "num_days_with_measurements",
        "number_quality_measurements",
    ],
    double=[
        "bleeding_loss",
        "gutting_waste",
        "starvation_loss",
        "harvested_weight",
        "round_weight",
        "starvation_weight",
        "living_weight",
        "cv",
        "gutting_waste_percentage",
        "temperature",
        "superior_harvested_weight",
        "downgraded_harvested_weight",
        "superior_share_percentage",
        "estimated_downgrade_percentage",
        "estimated_wound_downgrade_percentage",
        "estimated_maturity_downgrade_percentage",
        "estimated_spine_deformity_downgrade_percentage",
    ],
)
SMOLT_REPORT_COLUMNS = _columns(
    key=["cage_id", "id"],
    text=["created_at", "stocking_date", "last_feeding_date", "delivery_date"],
    bigint=["cage_id", "id"],
)
