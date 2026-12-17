"""dlt source for the Optoscale External API v3.

Endpoints, params and record shapes: https://api.optoscale.no/external-api/docs, committed as
`specs/openapi.json`. Only `GET` is ever sent.

`GET /access-control/available-data` is asked once per run. It names every cage and fish group the key
reads and the days each has data for, and every other request follows from it: nothing is asked for a cage
without a licence, and no start date has to be configured.

Optoscale rewrites the past when a camera is moved or data is corrected, so every table is SCD2:

- A *whole series* is read from its first day in every run, and merged on its cage or fish group. A changed
  day gets a new version, and a day Optoscale has taken away is closed.
- A *windowed series* is too many requests for that. It re-reads its latest days and is merged on the day,
  so a changed day gets a new version, and a day taken away stays open.
"""

import logging
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from typing import Any

import dlt
from dlt.common.schema.typing import TScd2StrategyDict, TTableSchemaColumns
from dlt.common.typing import TDataItems
from dlt.sources import DltResource
from dlt.sources.helpers.requests import Client
from dlt.sources.helpers.rest_client.auth import HttpBasicAuth
from dlt.sources.helpers.rest_client.client import RESTClient
from requests import HTTPError

from dlt_source_optoscale import columns

logger = logging.getLogger(__name__)

SCD2: TScd2StrategyDict = {"disposition": "merge", "strategy": "scd2"}

CAGE = "cage"
FISH_GROUP = "fish_group"
ROUTES = {CAGE: "cages", FISH_GROUP: "fish-groups"}

DAYS_PER_REQUEST = 365
"""The most the daily routes that document a limit answer."""
HOURLY_DAYS_PER_REQUEST = 14
"""The most an hourly route answers."""
WEIGHT_DISTRIBUTION_DAYS_PER_REQUEST = 30
"""The most Optoscale recommends for the histograms."""

LICE_VARIANTS = tuple(
    {"count_type": count_type, "reporting_type": reporting_type}
    for count_type in ("automatic", "estimated")
    for reporting_type in ("standard", "reporting")
)
DAYPARTS = ({"daypart": "day"}, {"daypart": "night"})

Days = tuple[date, date]
"""A first and a last day, both included, as the API counts them."""


class NoCagesError(RuntimeError):
    """The key reads no cages. Loading that would close every row of every register."""


@dataclass(frozen=True)
class _Series:
    """One measurement route of a cage or a fish group."""

    owner: str
    name: str
    path: str
    module: str
    """Its name in `available-data`."""
    records: str
    """The key of the response that holds the records."""
    columns: TTableSchemaColumns
    variants: Sequence[dict[str, str]] = ({},)
    """The query params of each request a window takes."""
    tag: bool = False
    """Whether a record needs the variant added, because the API leaves it on the envelope."""
    days_per_request: int = DAYS_PER_REQUEST

    @property
    def table(self) -> str:
        return f"{self.owner}_{self.name}"

    @property
    def owner_id(self) -> str:
        return f"{self.owner}_id"


WHOLE_SERIES = (
    _Series(
        FISH_GROUP,
        "biomass_daily_estimates",
        "biomass/daily-estimates",
        "biomass",
        "estimates_data",
        columns.FISH_GROUP_BIOMASS_DAILY_ESTIMATES_COLUMNS,
    ),
    _Series(
        FISH_GROUP,
        "biomass_daily",
        "biomass/daily",
        "biomass",
        "biomass_data",
        columns.FISH_GROUP_BIOMASS_DAILY_COLUMNS,
    ),
    _Series(
        CAGE,
        "lice_counts_daily",
        "lice-counts/daily",
        "lice",
        "lice_data",
        columns.CAGE_LICE_COUNTS_DAILY_COLUMNS,
        LICE_VARIANTS,
    ),
    _Series(
        FISH_GROUP,
        "lice_counts_daily",
        "lice-counts/daily",
        "lice",
        "lice_data",
        columns.FISH_GROUP_LICE_COUNTS_DAILY_COLUMNS,
        LICE_VARIANTS,
    ),
    _Series(CAGE, "health", "health", "health", "data", columns.CAGE_HEALTH_COLUMNS),
    _Series(FISH_GROUP, "health", "health", "health", "data", columns.FISH_GROUP_HEALTH_COLUMNS),
    _Series(
        CAGE,
        "scene_labels",
        "scene-labels",
        "scene_labels",
        "data",
        columns.CAGE_SCENE_LABELS_COLUMNS,
        DAYPARTS,
        tag=True,
    ),
    _Series(
        FISH_GROUP,
        "scene_labels",
        "scene-labels",
        "scene_labels",
        "data",
        columns.FISH_GROUP_SCENE_LABELS_COLUMNS,
        DAYPARTS,
        tag=True,
    ),
    *(
        _Series(owner, f"{route}_daily", route, route, "data", hints, ({"granularity": "daily"},))
        for route in ("behavior", "environment")
        for owner, hints in (
            (CAGE, columns.CAGE_TIMESTAMP_COLUMNS),
            (FISH_GROUP, columns.FISH_GROUP_TIMESTAMP_COLUMNS),
        )
    ),
)

WINDOWED_SERIES = (
    *(
        _Series(
            owner,
            f"{route}_hourly",
            route,
            route,
            "data",
            hints,
            ({"granularity": "hourly"},),
            days_per_request=HOURLY_DAYS_PER_REQUEST,
        )
        for route in ("behavior", "environment")
        for owner, hints in (
            (CAGE, columns.CAGE_TIMESTAMP_COLUMNS),
            (FISH_GROUP, columns.FISH_GROUP_TIMESTAMP_COLUMNS),
        )
    ),
    *(
        _Series(
            owner,
            "weight_distributions",
            "weight-distributions",
            "weight_distribution",
            "weight_distribution_data",
            hints,
            days_per_request=WEIGHT_DISTRIBUTION_DAYS_PER_REQUEST,
        )
        for owner, hints in (
            (CAGE, columns.CAGE_WEIGHT_DISTRIBUTION_COLUMNS),
            (FISH_GROUP, columns.FISH_GROUP_WEIGHT_DISTRIBUTION_COLUMNS),
        )
    ),
)


def _key(hints: TTableSchemaColumns) -> list[str]:
    return [name for name, hint in hints.items() if hint.get("nullable") is False]


def _requests(days: Days, days_per_request: int) -> Iterator[dict[str, str]]:
    """The `from_date` and `to_date` of each request that covers `days`, oldest first."""
    start, end = days
    while start <= end:
        last = min(start + timedelta(days=days_per_request - 1), end)
        yield {"from_date": start.isoformat(), "to_date": last.isoformat()}
        start = last + timedelta(days=1)


def _iso_week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02}"


def _records(payload: Any, key: str | None, path: str) -> list[dict[str, Any]]:
    """The records of a response: under `key`, or without one the response's only list.

    The second is for a route whose response the API does not document.
    """
    if key is None:
        lists = [payload] if isinstance(payload, list) else [v for v in payload.values() if isinstance(v, list)]
        if len(lists) == 1:
            return lists[0]
    elif key in payload:
        return payload[key]
    found = sorted(payload) if isinstance(payload, dict) else type(payload).__name__
    raise ValueError(f"{path}: no {key or 'single list'} in the response, which holds {found}")


def _first_day_to_read(stored: dict[str, str] | None, available: Days, lookback_days: int) -> date:
    """Where a windowed series resumes: `lookback_days` before the last day it has read.

    A first contact starts at the first available day, and so does a series that turns out to have older days
    than it had, as when a licence is extended backwards.
    """
    first, last = available
    if stored is None or first < date.fromisoformat(stored["from"]):
        return first
    return max(first, min(date.fromisoformat(stored["to"]), last) - timedelta(days=lookback_days))


@dlt.source(max_table_nesting=0)
def optoscale_source(  # noqa: C901, PLR0915 — each resource is a closure over the one client, and counts here
    api_user_id: str = dlt.secrets.value,
    api_password: str = dlt.secrets.value,
    base_url: str = "https://api.optoscale.no/external-api/v3/",
    initial_date: str = "2015-01-01",
    request_max_attempts: int = 8,
    request_max_retry_delay: float = 900,
) -> tuple[DltResource, ...]:
    """Optoscale External API v3 dlt source. All resources share one client and one `available-data` answer.

    Args:
        api_user_id: The numeric API user ID, the username of the API's basic authentication.
        api_password: The API password, which Optoscale also calls the access key.
        base_url: The API root.
        initial_date: The earliest day to look for data (YYYY-MM-DD). What is read starts where
            `available-data` says each cage's data does, so this only has to be early enough.
        request_max_attempts: Attempts per request before a `429`, a `5xx` or no answer is raised.
        request_max_retry_delay: Longest wait between attempts, in seconds. A `429` says how long to
            wait in `Retry-After`; a delay shorter than that asks again too early.
    """
    client = RESTClient(
        base_url=base_url,
        auth=HttpBasicAuth(str(api_user_id), api_password),
        session=Client(
            raise_for_status=False,
            request_max_attempts=request_max_attempts,
            request_max_retry_delay=request_max_retry_delay,
        ).session,
    )

    def get(path: str, params: dict[str, Any] | None = None) -> Any:
        response = client.get(path, params=params)
        if not response.ok:
            raise HTTPError(
                f"{response.status_code} {response.reason} from Optoscale for {path}: {response.text}",
                response=response,
            )
        return response.json()

    @cache
    def availability() -> dict[str, Any]:
        answer = get("access-control/available-data", {"from_date": initial_date, "include_fish_groups": "true"})
        if not any(location["cages"] for location in answer["locations"]):
            raise NoCagesError("Optoscale's available-data names no cages: has the key lost its access?")
        return answer

    @cache
    def available_days(owner: str, module: str) -> dict[int, Days]:
        """First and last day with data, per cage or fish group that has any. A fish group's stays are joined."""
        days: dict[int, Days] = {}
        for location in availability()["locations"]:
            for cage in location["cages"]:
                for one in [cage] if owner == CAGE else cage.get("fish_groups", []):
                    for span in one["available_data"][module]["query_ranges"]:
                        first, last = date.fromisoformat(span["from_date"]), date.fromisoformat(span["to_date"])
                        known = days.get(one[f"{owner}_id"], (first, last))
                        days[one[f"{owner}_id"]] = (min(first, known[0]), max(last, known[1]))
        return days

    def read(series: _Series, owner_id: int, days: Days) -> Iterator[TDataItems]:
        path = f"{ROUTES[series.owner]}/{owner_id}/{series.path}"
        for window in _requests(days, series.days_per_request):
            for variant in series.variants:
                records = _records(get(path, {**window, **variant}), series.records, path)
                tags = variant if series.tag else {}
                yield [{series.owner_id: owner_id, **record, **tags} for record in records]

    def whole(series: _Series) -> DltResource:
        def rows() -> Iterator[TDataItems]:
            for owner_id, days in available_days(series.owner, series.module).items():
                yield from read(series, owner_id, days)

        return dlt.resource(
            rows, name=series.table, write_disposition=SCD2, merge_key=series.owner_id, columns=series.columns
        )

    def windowed(series: _Series) -> DltResource:
        def rows(
            from_date: str | None = None,
            to_date: str | None = None,
            lookback_days: int = series.days_per_request - 1,
        ) -> Iterator[TDataItems]:
            stored = dlt.current.resource_state().setdefault("days_read", {})
            for owner_id, available in available_days(series.owner, series.module).items():
                if from_date or to_date:
                    first = max(available[0], date.fromisoformat(from_date)) if from_date else available[0]
                    last = min(available[1], date.fromisoformat(to_date)) if to_date else available[1]
                    yield from read(series, owner_id, (first, last))
                    continue
                first = _first_day_to_read(stored.get(str(owner_id)), available, lookback_days)
                yield from read(series, owner_id, (first, available[1]))
                stored[str(owner_id)] = {"from": available[0].isoformat(), "to": available[1].isoformat()}

        return dlt.resource(
            rows,
            name=series.table,
            write_disposition=SCD2,
            merge_key=_key(series.columns),
            columns=series.columns,
        )

    def register(listing: str, records: str, record_id: str) -> Callable[[], Iterator[TDataItems]]:
        """Every record of a list route, with what its own route adds."""

        def rows() -> Iterator[TDataItems]:
            for listed in get(listing)[records]:
                detail = get(f"{listing}/{listed[record_id]}")
                yield {**listed, **{k: v for k, v in detail.items() if k not in {"accessLevel", "access_level"}}}

        return rows

    @dlt.resource(write_disposition="replace")
    def access_info() -> Iterator[TDataItems]:
        """What the key may read, from `GET /access-control/my-access-info`."""
        yield get("access-control/my-access-info")

    @dlt.resource(write_disposition="replace")
    def available_data() -> Iterator[TDataItems]:
        """One row per cage from `GET /access-control/available-data`: its days with data, per kind of data."""
        for location in availability()["locations"]:
            site = {key: value for key, value in location.items() if key not in {"cages", "name"}}
            yield [{**site, "location_name": location["name"], **cage} for cage in location["cages"]]

    @dlt.resource(write_disposition=SCD2, columns=columns.CAGE_COLUMNS)
    def cages() -> Iterator[TDataItems]:
        """Every cage, from `GET /cages` and `GET /cages/{id}`."""
        availability()
        yield from register("cages", "cages", "id")()

    locations = dlt.resource(
        register("locations", "locations", "id"),
        name="locations",
        write_disposition=SCD2,
        columns=columns.LOCATION_COLUMNS,
    )
    bioscopes = dlt.resource(
        register("bioscopes", "bioscopes", "bioscope_id"),
        name="bioscopes",
        write_disposition=SCD2,
        columns=columns.BIOSCOPE_COLUMNS,
    )

    @dlt.resource(write_disposition=SCD2, merge_key="cage_id", columns=columns.CAGE_FISH_GROUP_COLUMNS)
    def cage_fish_groups() -> Iterator[TDataItems]:
        """Every stay of a fish group in a cage, from `GET /cages/{id}/fish-groups`."""
        for location in availability()["locations"]:
            for cage in location["cages"]:
                path = f"cages/{cage['cage_id']}/fish-groups"
                yield [{"cage_id": cage["cage_id"], **stay} for stay in _records(get(path), None, path)]

    @dlt.resource(write_disposition=SCD2, merge_key="cage_id", columns=columns.CAGE_BIOMASS_DAILY_ESTIMATES_COLUMNS)
    def cage_biomass_daily_estimates(daypart: str | None = None) -> Iterator[TDataItems]:
        """Daily biomass estimates from `GET /cages/{cage_id}/biomass/daily-estimates/sync`.

        Asked without `since`, the route answers a cage's whole history in one response.
        """
        for cage_id in available_days(CAGE, "biomass"):
            path = f"cages/{cage_id}/biomass/daily-estimates/sync"
            yield _records(get(path, {"daypart": daypart} if daypart else None), "estimates_data", path)

    @dlt.resource(
        write_disposition=SCD2, merge_key=["location_id", "cage_id"], columns=columns.LICE_COUNTS_WEEKLY_COLUMNS
    )
    def lice_counts_weekly() -> Iterator[TDataItems]:
        """Weekly lice counts of every cage at a site, from `GET /locations/{location_id}/lice-counts/weekly`."""
        days = available_days(CAGE, "lice")
        for location in availability()["locations"]:
            spans = [days[cage["cage_id"]] for cage in location["cages"] if cage["cage_id"] in days]
            if not spans:
                continue
            location_id = location["location_id"]
            first, last = min(span[0] for span in spans), max(span[1] for span in spans)
            weeks = {"from_week": _iso_week(first), "to_week": _iso_week(last + timedelta(weeks=1))}
            for cage in get(f"locations/{location_id}/lice-counts/weekly", weeks)["cages"]:
                yield [{"location_id": location_id, "cage_id": cage["cage_id"], **one} for one in cage["lice_data"]]

    @dlt.resource(write_disposition=SCD2, merge_key="location_id", columns=columns.HARVEST_REPORT_COLUMNS)
    def harvest_reports() -> Iterator[TDataItems]:
        """Every harvest report of a site, from `GET /locations/{location_id}/harvest-report`."""
        for location in availability()["locations"]:
            location_id = location["location_id"]
            for one in get(f"locations/{location_id}/harvest-report")["cages"]:
                ids = {"location_id": location_id, "cage_id": one["cage"]["id"]}
                yield [{**ids, **report} for report in one["harvest_data"]]

    @dlt.resource(write_disposition=SCD2, merge_key="cage_id", columns=columns.SMOLT_REPORT_COLUMNS)
    def smolt_reports() -> Iterator[TDataItems]:
        """Every smolt report of a cage, from `GET /cages/{cage_id}/smolt-reports` and each report's own route."""
        for cage_id in available_days(CAGE, "smolt_reports"):
            path = f"cages/{cage_id}/smolt-reports"
            yield [get(f"{path}/{listed['id']}")["report"] for listed in get(path)["reports"]]

    return (
        access_info,
        available_data,
        cages,
        locations,
        bioscopes,
        cage_fish_groups,
        cage_biomass_daily_estimates,
        *(whole(series) for series in WHOLE_SERIES),
        *(windowed(series) for series in WINDOWED_SERIES),
        lice_counts_weekly,
        harvest_reports,
        smolt_reports,
    )
