"""dlt source for the Optoscale External API v3.

Endpoints, params and record shapes: https://api.optoscale.no/external-api/docs, committed as
`specs/openapi.json`. Only `GET` is ever sent.

`available-data` is the index: it names every site, cage and fish group the key reads, and the days each has
data for (`availability.py`). A table that is asked for per site, cage or fish group is a transformer of it,
so nothing is asked for a cage without a licence, and no start date has to be configured. dlt runs a parent
once per run however many transformers share it, so the index is asked once.

Optoscale rewrites the past when a camera is moved or data is corrected. So the tables are SCD2, all but the
two that say what the key reads, and a changed record gets a new version. A series that is read whole is also
merged on what it was asked for, so a day Optoscale has taken away is closed.
"""

from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from typing import Any

import dlt
from dlt.common.schema.typing import TSimpleRegex
from dlt.common.typing import TDataItems
from dlt.sources import DltResource

from dlt_source_optoscale.availability import Available, ask_available_data
from dlt_source_optoscale.client import Api
from dlt_source_optoscale.columns import DECIMALS
from dlt_source_optoscale.series import DAYPART, READ_LATEST, READ_WHOLE, Series, Values, combinations
from dlt_source_optoscale.windows import clip, first_day_to_read, split

SCD2: Any = {"disposition": "merge", "strategy": "scd2"}
"""`Any`, because until dlt 1.33 the annotation of `dlt.transformer` allows only a disposition's name. It takes
this at run time."""

ROUTES = {"cage": "cages", "fish_group": "fish-groups"}


def _read(
    api: Api,
    owner: str,
    series: Series,
    owner_id: int,
    first: date,
    last: date,
    queries: Sequence[dict[str, str]] = ({},),
) -> Iterator[TDataItems]:
    """The records of one cage or fish group: a request per window and per choice of options.

    A record says whose it is and what it was asked with, also where the API leaves that on the envelope.
    """
    path = f"{ROUTES[owner]}/{owner_id}/{series.path}"
    granularity = {"granularity": series.granularity} if series.granularity else {}
    for from_date, to_date in split(first, last, series.days_per_request):
        for query in queries:
            window = {"from_date": from_date.isoformat(), "to_date": to_date.isoformat()}
            answer = api.get(path, {**window, **granularity, **query})
            yield [{f"{owner}_id": owner_id, **record, **query} for record in answer[series.records]]


def _table_read_whole(api: Api, index: DltResource, owner: str, series: Series) -> DltResource:
    """The table of a series that is read whole in every run.

    It is merged on its cage or fish group and the options it was asked with: a changed day gets a new version,
    a day Optoscale has taken away is closed, and what another choice of options loaded is left alone.
    """

    @dlt.transformer(
        data_from=index,
        name=f"{owner}_{series.name}",
        write_disposition=SCD2,
        primary_key=[f"{owner}_id", *series.key, *series.options],
        merge_key=[f"{owner}_id", *series.options],
    )
    def rows(
        available: Available, count_type: Values = None, reporting_type: Values = None, daypart: Values = None
    ) -> Iterator[TDataItems]:
        queries = combinations(series.options, count_type=count_type, reporting_type=reporting_type, daypart=daypart)
        for owner_id, (first, last) in available.spans(owner, series.module).items():
            yield from _read(api, owner, series, owner_id, first, last, queries)

    return rows


def _table_read_latest(api: Api, index: DltResource, owner: str, series: Series) -> DltResource:
    """The table of a series that takes too many requests to read whole: a run reads its latest days again.

    It is merged on what identifies a record, so a changed day gets a new version and a day Optoscale has taken
    away stays open. Which days it has read is kept per cage or fish group, in the resource state.
    """
    key = [f"{owner}_id", *series.key]

    @dlt.transformer(
        data_from=index, name=f"{owner}_{series.name}", write_disposition=SCD2, primary_key=key, merge_key=key
    )
    def rows(
        available: Available,
        from_date: str | None = None,
        to_date: str | None = None,
        lookback_days: int = series.days_per_request - 2,  # with the day that is new, one request
    ) -> Iterator[TDataItems]:
        days_read = dlt.current.resource_state().setdefault("days_read", {})
        for owner_id, (first, last) in available.spans(owner, series.module).items():
            if from_date or to_date:  # a window the caller chose: read as given, and `days_read` is left alone
                yield from _read(api, owner, series, owner_id, *clip(first, last, from_date, to_date))
                continue
            start = first_day_to_read(first, last, days_read.get(str(owner_id)), lookback_days)
            yield from _read(api, owner, series, owner_id, start, last)
            days_read[str(owner_id)] = {"from": first.isoformat(), "to": last.isoformat()}

    return rows


@dlt.source(max_table_nesting=0)
def optoscale_source(  # noqa: C901 — the nested resources count here
    api_user_id: str = dlt.secrets.value,
    api_password: str = dlt.secrets.value,
    base_url: str = "https://api.optoscale.no/external-api/v3/",
    initial_date: str = "2015-01-01",
    request_max_attempts: int = 8,
    request_max_retry_delay: float = 900,
    *,
    close_unlisted: bool = False,
) -> tuple[DltResource, ...]:
    """Optoscale External API v3 dlt source. All resources share one session and one `available-data` answer.

    Args:
        api_user_id: The numeric API user ID, the username of the API's basic authentication.
        api_password: The API password, which Optoscale also calls the access key.
        base_url: The API root.
        initial_date: The earliest day to look for data (YYYY-MM-DD). What is read starts where
            `available-data` says each cage's data does, so this only has to be early enough. The first run
            asks for every 31 days back to it, and so does the first run after it is moved earlier.
        request_max_attempts: Attempts per request before a `429`, a `5xx` or no answer is raised.
        request_max_retry_delay: Longest wait between attempts, in seconds. A `429` says how long to
            wait in `Retry-After`; a delay shorter than that asks again too early.
        close_unlisted: Close the last version of a cage, a site or a camera that Optoscale no longer
            lists, for when its list is your authority on what exists. Left out, that version stays open.
    """
    dlt.current.source_schema().update_preferred_types({TSimpleRegex(name): "double" for name in DECIMALS})
    api = Api(base_url, api_user_id, api_password, request_max_attempts, request_max_retry_delay)
    initial = date.fromisoformat(initial_date)

    @dlt.resource
    def index() -> Iterator[Available]:
        """What `available-data` names. It is no table: the source does not return it, so it only feeds the
        transformers below.
        """
        yield ask_available_data(api, initial, dlt.current.source_state())

    @dlt.resource(write_disposition="replace")
    def access_info() -> Iterator[TDataItems]:
        """What the key may read, from `GET /access-control/my-access-info`."""
        yield api.get("access-control/my-access-info")

    @dlt.transformer(data_from=index, write_disposition="replace", primary_key="cage_id")
    def available_data(available: Available) -> Iterator[TDataItems]:
        """One row per cage from `GET /access-control/available-data`: its days with data, per kind of data."""
        for site in available.sites:
            location = {key: value for key, value in site.items() if key not in {"cages", "name"}}
            yield [{**location, "location_name": site["name"], **cage} for cage in site["cages"]]

    def listed(key: str) -> str | list[str]:
        """The merge key of a list route's table. Merged on its id, a changed record gets a new version and one
        Optoscale no longer lists stays open. Merged as a whole table (`close_unlisted`), that one is closed.
        """
        return [] if close_unlisted else key

    @dlt.resource(write_disposition=SCD2, primary_key="cage_id", merge_key=listed("cage_id"))
    def cages() -> Iterator[TDataItems]:
        """Every cage, from `GET /cages`."""
        yield api.get("cages")["cages"]

    @dlt.resource(write_disposition=SCD2, primary_key="location_id", merge_key=listed("location_id"))
    def locations() -> Iterator[TDataItems]:
        """Every site, from `GET /locations`."""
        yield api.get("locations")["locations"]

    @dlt.resource(write_disposition=SCD2, primary_key="bioscope_id", merge_key=listed("bioscope_id"))
    def bioscopes() -> Iterator[TDataItems]:
        """Every camera, from `GET /bioscopes`, with what `GET /bioscopes/{id}` adds."""
        for camera in api.get("bioscopes")["bioscopes"]:
            more = api.get(f"bioscopes/{camera['bioscope_id']}")
            # The access level is the key's, not the camera's.
            yield {**camera, **{k: v for k, v in more.items() if k not in {"accessLevel", "access_level"}}}

    @dlt.transformer(data_from=index, write_disposition=SCD2, merge_key="cage_id")
    def cage_fish_groups(available: Available) -> Iterator[TDataItems]:
        """Every stay of a fish group in a cage, from `GET /cages/{id}/fish-groups`."""
        for cage_id in available.ids("cage"):
            stays = api.get(f"cages/{cage_id}/fish-groups")
            if isinstance(stays, dict):  # the spec gives no shape: a list, or an envelope around one
                (stays,) = (value for value in stays.values() if isinstance(value, list))
            yield [{"cage_id": cage_id, **stay} for stay in stays]

    @dlt.transformer(
        data_from=index,
        write_disposition=SCD2,
        primary_key=["cage_id", "day", "daypart"],
        merge_key=["cage_id", "daypart"],
    )
    def cage_biomass_daily_estimates(available: Available, daypart: Values = None) -> Iterator[TDataItems]:
        """Daily biomass estimates from `GET /cages/{cage_id}/biomass/daily-estimates/sync`.

        Asked without `since`, the route answers a cage's whole history in one response.
        """
        for cage_id in available.ids("cage", "biomass"):
            for query in combinations(DAYPART, daypart=daypart):
                answer = api.get(f"cages/{cage_id}/biomass/daily-estimates/sync", query)
                yield [{**record, **query} for record in answer["estimates_data"]]

    @dlt.transformer(
        data_from=index,
        write_disposition=SCD2,
        primary_key=["location_id", "cage_id", "week"],
        merge_key=["location_id", "cage_id"],
    )
    def lice_counts_weekly(available: Available) -> Iterator[TDataItems]:
        """Weekly lice counts of every cage at a site, from `GET /locations/{location_id}/lice-counts/weekly`."""
        for location_id, (first, last) in available.spans("location", "lice").items():
            # `to_week` is exclusive
            weeks = {"from_week": f"{first:%G-W%V}", "to_week": f"{last + timedelta(weeks=1):%G-W%V}"}
            for cage in api.get(f"locations/{location_id}/lice-counts/weekly", weeks)["cages"]:
                yield [{"location_id": location_id, "cage_id": cage["cage_id"], **one} for one in cage["lice_data"]]

    @dlt.transformer(
        data_from=index,
        write_disposition=SCD2,
        primary_key=["location_id", "cage_id", "harvest_report_id"],
        merge_key="location_id",
    )
    def harvest_reports(available: Available) -> Iterator[TDataItems]:
        """Every harvest report of a site, from `GET /locations/{location_id}/harvest-report`."""
        for location_id in available.ids("location"):
            for one in api.get(f"locations/{location_id}/harvest-report")["cages"]:
                ids = {"location_id": location_id, "cage_id": one["cage"]["id"]}
                yield [{**ids, **report} for report in one["harvest_data"]]

    @dlt.transformer(data_from=index, write_disposition=SCD2, primary_key=["cage_id", "id"], merge_key="cage_id")
    def smolt_reports(available: Available) -> Iterator[TDataItems]:
        """Every smolt report of a cage, from `GET /cages/{cage_id}/smolt-reports` and each report's own route."""
        for cage_id in available.ids("cage", "smolt_reports"):
            path = f"cages/{cage_id}/smolt-reports"
            yield [api.get(f"{path}/{report['id']}")["report"] for report in api.get(path)["reports"]]

    return (
        access_info,
        available_data,
        cages,
        locations,
        bioscopes,
        cage_fish_groups,
        cage_biomass_daily_estimates,
        *(_table_read_whole(api, index, owner, series) for series in READ_WHOLE for owner in series.owners),
        *(_table_read_latest(api, index, owner, series) for series in READ_LATEST for owner in series.owners),
        lice_counts_weekly,
        harvest_reports,
        smolt_reports,
    )
