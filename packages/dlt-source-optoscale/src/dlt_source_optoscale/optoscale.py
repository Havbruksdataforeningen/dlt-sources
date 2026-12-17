"""dlt source for the Optoscale External API v3.

Endpoints, params and record shapes: https://api.optoscale.no/external-api/docs, committed as
`specs/openapi.json`. Only `GET` is ever sent.

`GET /access-control/available-data` is asked once per run. It names every cage and fish group the key
reads and the days each has data for, and every other request follows from it: nothing is asked for a cage
without a licence, and no start date has to be configured.

Optoscale rewrites the past when a camera is moved or data is corrected, so every table is SCD2. A series
is read from its first day in every run and merged on its cage or fish group: a changed day gets a new
version, and a day Optoscale has taken away is closed. A series with a `key` takes too many requests for
that. It re-reads its latest days and is merged on the key, so a day taken away stays open.
"""

from collections.abc import Iterator
from datetime import date, timedelta
from functools import cache
from typing import Any, NamedTuple

import dlt
from dlt.common.schema.typing import TScd2StrategyDict, TSimpleRegex
from dlt.common.typing import TDataItems
from dlt.sources import DltResource
from dlt.sources.helpers.requests import Client
from dlt.sources.helpers.rest_client.auth import HttpBasicAuth
from dlt.sources.helpers.rest_client.client import RESTClient
from requests import HTTPError

SCD2: TScd2StrategyDict = {"disposition": "merge", "strategy": "scd2"}
ROUTES = {"cage": "cages", "fish_group": "fish-groups"}

DECIMALS = """
    temperature growth weight_estimated weight confidence_weight relative_growth_index specific_growth_rate
    condition_factor coefficient_variation adult_female mobile caligus_elongatus min_depth max_depth average_depth
    roll_last pitch_last depth_last bleeding_loss gutting_waste starvation_loss harvested_weight round_weight
    starvation_weight living_weight cv gutting_waste_percentage superior_harvested_weight downgraded_harvested_weight
    superior_share_percentage estimated_downgrade_percentage estimated_wound_downgrade_percentage
    estimated_maturity_downgrade_percentage estimated_spine_deformity_downgrade_percentage
""".split()  # noqa: SIM905 — a list literal is a line per name
"""The only types dlt is not left to infer. JSON has one number type, and dlt types a column by the first
value it sees: after a weight of `8`, every `8.2` would land in a second column."""


class _Series(NamedTuple):
    """One measurement route of a cage and a fish group."""

    name: str
    path: str
    module: str  # its name in `available-data`
    records: str = "data"  # the key of the response that holds the records
    variants: tuple[dict[str, str], ...] = ({},)  # the query params of each request a window takes
    tag: bool = False  # the API leaves the variant on the envelope, so each record gets it added
    key: tuple[str, ...] = ()  # what identifies a record of one owner, for a series that re-reads its latest days
    days_per_request: int = 365  # the widest window of each route is in specs/README.md
    owners: tuple[str, ...] = tuple(ROUTES)


LICE = tuple(
    {"count_type": count_type, "reporting_type": reporting_type}
    for count_type in ("automatic", "estimated")
    for reporting_type in ("standard", "reporting")
)
DAYPARTS = ({"daypart": "day"}, {"daypart": "night"})
DAILY, HOURLY = ({"granularity": "daily"},), ({"granularity": "hourly"},)

SERIES = (
    _Series("biomass_daily_estimates", "biomass/daily-estimates", "biomass", "estimates_data", owners=("fish_group",)),
    _Series("biomass_daily", "biomass/daily", "biomass", "biomass_data", owners=("fish_group",)),
    _Series("lice_counts_daily", "lice-counts/daily", "lice", "lice_data", LICE),
    _Series("health", "health", "health"),
    _Series("scene_labels", "scene-labels", "scene_labels", variants=DAYPARTS, tag=True),
    _Series("behavior_daily", "behavior", "behavior", variants=DAILY),
    _Series("environment_daily", "environment", "environment", variants=DAILY),
    _Series("behavior_hourly", "behavior", "behavior", variants=HOURLY, key=("timestamp",), days_per_request=14),
    _Series(
        "environment_hourly", "environment", "environment", variants=HOURLY, key=("timestamp",), days_per_request=14
    ),
    _Series(
        "weight_distributions",
        "weight-distributions",
        "weight_distribution",
        "weight_distribution_data",
        key=("day", "daypart_tag"),
        days_per_request=30,
    ),
)


def _iso_week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02}"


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
    dlt.current.source_schema().update_preferred_types({TSimpleRegex(name): "double" for name in DECIMALS})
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
    def sites() -> list[dict[str, Any]]:
        params = {"from_date": initial_date, "include_fish_groups": "true"}
        return get("access-control/available-data", params)["locations"]

    @cache
    def available_days(owner: str, module: str) -> dict[int, tuple[date, date]]:
        """First and last day with data, per cage or fish group that has any. A fish group's stays are joined."""
        days: dict[int, tuple[date, date]] = {}
        for site in sites():
            for cage in site["cages"]:
                for one in [cage] if owner == "cage" else cage.get("fish_groups", []):
                    for span in one["available_data"][module]["query_ranges"]:
                        first, last = date.fromisoformat(span["from_date"]), date.fromisoformat(span["to_date"])
                        known = days.get(one[f"{owner}_id"], (first, last))
                        days[one[f"{owner}_id"]] = (min(first, known[0]), max(last, known[1]))
        return days

    def read(owner: str, series: _Series, owner_id: int, first: date, last: date) -> Iterator[TDataItems]:
        path = f"{ROUTES[owner]}/{owner_id}/{series.path}"
        while first <= last:
            to = min(first + timedelta(days=series.days_per_request - 1), last)
            for variant in series.variants:
                answer = get(path, {"from_date": first.isoformat(), "to_date": to.isoformat(), **variant})
                tags = variant if series.tag else {}
                yield [{f"{owner}_id": owner_id, **record, **tags} for record in answer[series.records]]
            first = to + timedelta(days=1)

    def measurements(owner: str, series: _Series) -> DltResource:
        def whole() -> Iterator[TDataItems]:
            for owner_id, (first, last) in available_days(owner, series.module).items():
                yield from read(owner, series, owner_id, first, last)

        def latest(
            from_date: str | None = None,
            to_date: str | None = None,
            lookback_days: int = series.days_per_request - 1,
        ) -> Iterator[TDataItems]:
            days_read = dlt.current.resource_state().setdefault("days_read", {})
            for owner_id, (first, last) in available_days(owner, series.module).items():
                if from_date or to_date:
                    start = max(first, date.fromisoformat(from_date)) if from_date else first
                    end = min(last, date.fromisoformat(to_date)) if to_date else last
                    yield from read(owner, series, owner_id, start, end)
                    continue
                # A first contact reads every day, and so does a first day that has moved backwards.
                start, stored = first, days_read.get(str(owner_id))
                if stored and first >= date.fromisoformat(stored["from"]):
                    start = max(first, min(date.fromisoformat(stored["to"]), last) - timedelta(days=lookback_days))
                yield from read(owner, series, owner_id, start, last)
                days_read[str(owner_id)] = {"from": first.isoformat(), "to": last.isoformat()}

        return dlt.resource(
            latest if series.key else whole,
            name=f"{owner}_{series.name}",
            write_disposition=SCD2,
            merge_key=[f"{owner}_id", *series.key],
        )

    def register(listing: str, record_id: str = "id") -> DltResource:
        """Every record of a list route, with what its own route adds."""

        def rows() -> Iterator[TDataItems]:
            for listed in get(listing)[listing]:
                detail = get(f"{listing}/{listed[record_id]}")
                # The access level is the key's, not the record's.
                yield {**listed, **{k: v for k, v in detail.items() if k not in {"accessLevel", "access_level"}}}

        return dlt.resource(rows, name=listing, write_disposition=SCD2)

    @dlt.resource(write_disposition="replace")
    def access_info() -> Iterator[TDataItems]:
        """What the key may read, from `GET /access-control/my-access-info`."""
        yield get("access-control/my-access-info")

    @dlt.resource(write_disposition="replace")
    def available_data() -> Iterator[TDataItems]:
        """One row per cage from `GET /access-control/available-data`: its days with data, per kind of data."""
        for site in sites():
            location = {key: value for key, value in site.items() if key not in {"cages", "name"}}
            yield [{**location, "location_name": site["name"], **cage} for cage in site["cages"]]

    @dlt.resource(write_disposition=SCD2, merge_key="cage_id")
    def cage_fish_groups() -> Iterator[TDataItems]:
        """Every stay of a fish group in a cage, from `GET /cages/{id}/fish-groups`."""
        for site in sites():
            for cage in site["cages"]:
                stays = get(f"cages/{cage['cage_id']}/fish-groups")
                if isinstance(stays, dict):  # the spec gives no shape: a list, or an envelope around one
                    (stays,) = (value for value in stays.values() if isinstance(value, list))
                yield [{"cage_id": cage["cage_id"], **stay} for stay in stays]

    @dlt.resource(write_disposition=SCD2, merge_key="cage_id")
    def cage_biomass_daily_estimates() -> Iterator[TDataItems]:
        """Daily biomass estimates from `GET /cages/{cage_id}/biomass/daily-estimates/sync`.

        Asked without `since`, the route answers a cage's whole history in one response.
        """
        for cage_id in available_days("cage", "biomass"):
            yield get(f"cages/{cage_id}/biomass/daily-estimates/sync")["estimates_data"]

    @dlt.resource(write_disposition=SCD2, merge_key=["location_id", "cage_id"])
    def lice_counts_weekly() -> Iterator[TDataItems]:
        """Weekly lice counts of every cage at a site, from `GET /locations/{location_id}/lice-counts/weekly`."""
        days = available_days("cage", "lice")
        for site in sites():
            spans = [days[cage["cage_id"]] for cage in site["cages"] if cage["cage_id"] in days]
            if not spans:
                continue
            location_id = site["location_id"]
            first, last = min(span[0] for span in spans), max(span[1] for span in spans)
            weeks = {"from_week": _iso_week(first), "to_week": _iso_week(last + timedelta(weeks=1))}
            for cage in get(f"locations/{location_id}/lice-counts/weekly", weeks)["cages"]:
                yield [{"location_id": location_id, "cage_id": cage["cage_id"], **one} for one in cage["lice_data"]]

    @dlt.resource(write_disposition=SCD2, merge_key="location_id")
    def harvest_reports() -> Iterator[TDataItems]:
        """Every harvest report of a site, from `GET /locations/{location_id}/harvest-report`."""
        for site in sites():
            location_id = site["location_id"]
            for one in get(f"locations/{location_id}/harvest-report")["cages"]:
                ids = {"location_id": location_id, "cage_id": one["cage"]["id"]}
                yield [{**ids, **report} for report in one["harvest_data"]]

    @dlt.resource(write_disposition=SCD2, merge_key="cage_id")
    def smolt_reports() -> Iterator[TDataItems]:
        """Every smolt report of a cage, from `GET /cages/{cage_id}/smolt-reports` and each report's own route."""
        for cage_id in available_days("cage", "smolt_reports"):
            path = f"cages/{cage_id}/smolt-reports"
            yield [get(f"{path}/{listed['id']}")["report"] for listed in get(path)["reports"]]

    return (
        access_info,
        available_data,
        register("cages"),
        register("locations"),
        register("bioscopes", "bioscope_id"),
        cage_fish_groups,
        cage_biomass_daily_estimates,
        *(measurements(owner, series) for series in SERIES for owner in series.owners),
        lice_counts_weekly,
        harvest_reports,
        smolt_reports,
    )
