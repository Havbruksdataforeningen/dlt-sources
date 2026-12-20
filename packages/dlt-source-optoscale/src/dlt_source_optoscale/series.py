"""The measurement routes under `/cages/{id}/` and `/fish-groups/{id}/`, most of them under both.

What a route takes and answers is in `specs/openapi.json`, and its widest window in `specs/README.md`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import product

from dlt_source_optoscale.availability import Owner

Values = Sequence[str] | None
"""The value or values to ask a route for, each in a request of its own. Left out: the API's own default.

dlt reads a value from config as this type says, so `str` is not named here: a configured list would arrive as
its text.
"""

DAYPART = {"daypart": "day"}
LICE = {"count_type": "estimated", "reporting_type": "reporting"}


def combinations(options: dict[str, str], **chosen: Values) -> list[dict[str, str]]:
    """The query params of each request: every combination of the values chosen, or of the API's defaults."""
    if misplaced := sorted(name for name, values in chosen.items() if values is not None and name not in options):
        raise ValueError(f"This table takes no {' or '.join(misplaced)}, only {sorted(options) or 'no options'}.")
    values = [chosen.get(name) or default for name, default in options.items()]
    values = [[one] if isinstance(one, str) else one for one in values]
    return [dict(zip(options, combination, strict=True)) for combination in product(*values)]


@dataclass(frozen=True)
class Series:
    """One route, and the table of it that a cage, a fish group or both get."""

    name: str  # the tables are `cage_<name>` and `fish_group_<name>`
    path: str
    module: str  # what `available-data` calls this kind of data
    key: tuple[str, ...]  # with the owner's id and the options, what identifies a record
    records: str = "data"  # the field of an answer that holds the records
    options: dict[str, str] = field(default_factory=dict)  # what a consumer can choose, with the API's defaults
    granularity: str | None = None
    days_per_request: int = 365
    owners: tuple[Owner, ...] = ("cage", "fish_group")


# fmt: off
READ_WHOLE = (
    Series("biomass_daily_estimates", "biomass/daily-estimates", "biomass", ("day",), records="estimates_data", options=DAYPART, owners=("fish_group",)),
    Series("biomass_daily", "biomass/daily", "biomass", ("cage_id", "day"), records="biomass_data", options=DAYPART, owners=("fish_group",)),
    Series("lice_counts_daily", "lice-counts/daily", "lice", ("date",), records="lice_data", options=LICE),
    Series("health", "health", "health", ("day",)),
    Series("scene_labels", "scene-labels", "scene_labels", ("date",), options={"daypart": "all"}),
    Series("behavior_daily", "behavior", "behavior", ("timestamp",), granularity="daily"),
    Series("environment_daily", "environment", "environment", ("timestamp",), granularity="daily"),
)
"""Read whole in every run."""

READ_LATEST = (
    Series("behavior_hourly", "behavior", "behavior", ("timestamp",), granularity="hourly", days_per_request=14),
    Series("environment_hourly", "environment", "environment", ("timestamp",), granularity="hourly", days_per_request=14),
    Series("weight_distributions", "weight-distributions", "weight_distribution", ("day", "daypart_tag"), records="weight_distribution_data", days_per_request=30),
)
"""Too many requests to read whole, so a run reads the latest days again. None of these routes has options."""
# fmt: on
