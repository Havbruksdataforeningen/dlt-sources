"""dlt source for the Optoscale External API v3.

Endpoints, params and record shapes: https://api.optoscale.no/external-api/docs, committed as
`specs/openapi.json`. Only `GET` is ever sent.

`GET /access-control/available-data` names every cage and fish group the key reads and the days each has
data for, and every other request follows from it: nothing is asked for a cage without a licence, and no
start date has to be configured. It answers 31 days at a time, so a run asks for the latest 31 and adds them
to the days the source state holds. The days before are asked for once, and again when there is reason to.

Optoscale rewrites the past when a camera is moved or data is corrected, so every table is SCD2. A series
is read whole in every run and merged on its cage or fish group, and on the options it was asked with: a
changed day gets a new version, a day Optoscale has taken away is closed, and what another choice of
options loaded is left alone. A series that is not read whole takes too many requests for that. It re-reads
its latest days and is merged on what identifies a record, so a day taken away stays open.
"""

from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from itertools import product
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


DAYPART = {"daypart": "day"}
LICE = {"count_type": "estimated", "reporting_type": "reporting"}

Options = Sequence[str] | None
"""The values to ask a route for, each in a request of its own. Left out: the API's own default."""


class _Series(NamedTuple):
    """One measurement route of a cage and a fish group."""

    name: str
    path: str
    module: str  # its name in `available-data`
    records: str  # the key of the response that holds the records
    key: tuple[str, ...]  # with the owner's id and the options, what identifies a record
    options: dict[str, str]  # the query params a consumer can choose, with the API's own default
    granularity: str | None = None
    whole: bool = True
    days_per_request: int = 365  # the widest window of each route is in specs/README.md
    owners: tuple[str, ...] = tuple(ROUTES)


# fmt: off
SERIES = (
    _Series("biomass_daily_estimates", "biomass/daily-estimates", "biomass", "estimates_data", ("day",), DAYPART, owners=("fish_group",)),
    _Series("biomass_daily", "biomass/daily", "biomass", "biomass_data", ("cage_id", "day"), DAYPART, owners=("fish_group",)),
    _Series("lice_counts_daily", "lice-counts/daily", "lice", "lice_data", ("date",), LICE),
    _Series("health", "health", "health", "data", ("day",), {}),
    _Series("scene_labels", "scene-labels", "scene_labels", "data", ("date",), {"daypart": "all"}),
    _Series("behavior_daily", "behavior", "behavior", "data", ("timestamp",), {}, "daily"),
    _Series("environment_daily", "environment", "environment", "data", ("timestamp",), {}, "daily"),
    _Series("behavior_hourly", "behavior", "behavior", "data", ("timestamp",), {}, "hourly", whole=False, days_per_request=14),
    _Series("environment_hourly", "environment", "environment", "data", ("timestamp",), {}, "hourly", whole=False, days_per_request=14),
    _Series("weight_distributions", "weight-distributions", "weight_distribution", "weight_distribution_data", ("day", "daypart_tag"), {}, whole=False, days_per_request=30),
)
# fmt: on


def _today() -> date:
    """The last day `available-data` answers for: today in UTC."""
    return datetime.now(UTC).date()


def _requests(options: dict[str, str], **chosen: Options) -> list[dict[str, str]]:
    """The query params of each request: every combination of the values chosen."""
    if misplaced := sorted(name for name, values in chosen.items() if values is not None and name not in options):
        raise ValueError(f"This table takes no {' or '.join(misplaced)}, only {sorted(options) or 'no options'}.")
    values = [chosen.get(name) or default for name, default in options.items()]
    values = [[one] if isinstance(one, str) else one for one in values]
    return [dict(zip(options, combination, strict=True)) for combination in product(*values)]


@dlt.source(max_table_nesting=0)
def optoscale_source(  # noqa: C901, PLR0915 — each resource is a closure over the one client, and counts here
    api_user_id: str = dlt.secrets.value,
    api_password: str = dlt.secrets.value,
    base_url: str = "https://api.optoscale.no/external-api/v3/",
    initial_date: str = "2015-01-01",
    request_max_attempts: int = 8,
    request_max_retry_delay: float = 900,
    *,
    close_unlisted: bool = False,
) -> tuple[DltResource, ...]:
    """Optoscale External API v3 dlt source. All resources share one client and one `available-data` answer.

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
    initial = date.fromisoformat(initial_date)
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

    asked: dict[str, Any] = {}  # the source state of the run under way, its sites, and what its answers named

    def sites() -> list[dict[str, Any]]:
        """The sites, cages and fish groups of the latest 31 days, the widest range `available-data` answers.

        Asked once per run. The days of every answer are added to those in the source state. The 31 days
        before, and so on back to `initial_date`, are asked for on a first run, after `initial_date` is moved
        earlier, and when the latest days name a cage or fish group for the first time.
        """
        state = dlt.current.source_state()
        if asked.get("state") is state:
            return asked["sites"]
        stored = state.setdefault("available_days", {owner: {} for owner in ROUTES})
        named: dict[str, set[str]] = {owner: set() for owner in ROUTES}

        def ask(first: date, last: date) -> list[dict[str, Any]]:
            params = {"from_date": first.isoformat(), "to_date": last.isoformat(), "include_fish_groups": "true"}
            answer = get("access-control/available-data", params)["locations"]
            for cage in [cage for site in answer for cage in site["cages"]]:
                for owner, one in [("cage", cage), *(("fish_group", group) for group in cage.get("fish_groups", []))]:
                    named[owner].add(str(one[f"{owner}_id"]))
                    days = stored[owner].setdefault(str(one[f"{owner}_id"]), {})
                    for module, available in one["available_data"].items():
                        for span in available["query_ranges"]:
                            first, last = days.get(module, (span["from_date"], span["to_date"]))
                            days[module] = [min(first, span["from_date"]), max(last, span["to_date"])]
            return answer

        known = sum(map(len, stored.values()))
        last = _today()
        first = max(last - timedelta(days=30), initial)
        latest = ask(first, last)
        looked_from = state.get("available_days_from", date.max.isoformat())
        if sum(map(len, stored.values())) > known or initial.isoformat() < looked_from:
            while first > initial:
                first, last = max(first - timedelta(days=31), initial), first - timedelta(days=1)
                ask(first, last)
            state["available_days_from"] = initial.isoformat()
        asked.update(state=state, sites=latest, named=named)
        return latest

    def available_days(owner: str, module: str) -> dict[int, tuple[date, date]]:
        """First and last day with data, in this run or an earlier one, per cage or fish group this run's answers name.

        One no answer names, as a cage the key no longer reads, is not asked for, and its rows stay as they are.
        """
        sites()
        return {
            int(owner_id): (date.fromisoformat(days[module][0]), date.fromisoformat(days[module][1]))
            for owner_id, days in dlt.current.source_state()["available_days"][owner].items()
            if module in days and owner_id in asked["named"][owner]
        }

    def read(
        owner: str, series: _Series, owner_id: int, first: date, last: date, requests: Sequence[dict[str, str]] = ({},)
    ) -> Iterator[TDataItems]:
        """A record says what it was asked with, also where the API leaves that on the envelope."""
        path = f"{ROUTES[owner]}/{owner_id}/{series.path}"
        granularity = {"granularity": series.granularity} if series.granularity else {}
        while first <= last:
            to = min(first + timedelta(days=series.days_per_request - 1), last)
            for options in requests:
                window = {"from_date": first.isoformat(), "to_date": to.isoformat()}
                answer = get(path, {**window, **granularity, **options})
                yield [{f"{owner}_id": owner_id, **record, **options} for record in answer[series.records]]
            first = to + timedelta(days=1)

    def measurements(owner: str, series: _Series) -> DltResource:
        def whole(
            count_type: Options = None, reporting_type: Options = None, daypart: Options = None
        ) -> Iterator[TDataItems]:
            requests = _requests(series.options, count_type=count_type, reporting_type=reporting_type, daypart=daypart)
            for owner_id, (first, last) in available_days(owner, series.module).items():
                yield from read(owner, series, owner_id, first, last, requests)

        def latest(
            from_date: str | None = None,
            to_date: str | None = None,
            lookback_days: int = series.days_per_request - 2,  # with the day that is new, one request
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

        key = [f"{owner}_id", *series.key, *series.options]
        return dlt.resource(
            whole if series.whole else latest,
            name=f"{owner}_{series.name}",
            write_disposition=SCD2,
            primary_key=key,
            merge_key=[f"{owner}_id", *series.options] if series.whole else key,
        )

    def register(listing: str, key: str, *, detail: bool = False) -> DltResource:
        """Every record of a list route, with what its own route adds when it adds something (`detail`).

        Merged on its id, a changed record gets a new version and one Optoscale no longer lists stays open.
        Merged as a whole table, that one is closed.
        """

        def rows() -> Iterator[TDataItems]:
            for listed in get(listing)[listing]:
                if not detail:
                    yield listed
                    continue
                more = get(f"{listing}/{listed[key]}")
                # The access level is the key's, not the record's.
                yield {**listed, **{k: v for k, v in more.items() if k not in {"accessLevel", "access_level"}}}

        merge_key = [] if close_unlisted else key
        return dlt.resource(rows, name=listing, write_disposition=SCD2, primary_key=key, merge_key=merge_key)

    @dlt.resource(write_disposition="replace")
    def access_info() -> Iterator[TDataItems]:
        """What the key may read, from `GET /access-control/my-access-info`."""
        yield get("access-control/my-access-info")

    @dlt.resource(write_disposition="replace", primary_key="cage_id")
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

    @dlt.resource(write_disposition=SCD2, primary_key=["cage_id", "day", "daypart"], merge_key=["cage_id", "daypart"])
    def cage_biomass_daily_estimates(daypart: Options = None) -> Iterator[TDataItems]:
        """Daily biomass estimates from `GET /cages/{cage_id}/biomass/daily-estimates/sync`.

        Asked without `since`, the route answers a cage's whole history in one response.
        """
        for cage_id in available_days("cage", "biomass"):
            for options in _requests(DAYPART, daypart=daypart):
                answer = get(f"cages/{cage_id}/biomass/daily-estimates/sync", options)
                yield [{**record, **options} for record in answer["estimates_data"]]

    @dlt.resource(
        write_disposition=SCD2, primary_key=["location_id", "cage_id", "week"], merge_key=["location_id", "cage_id"]
    )
    def lice_counts_weekly() -> Iterator[TDataItems]:
        """Weekly lice counts of every cage at a site, from `GET /locations/{location_id}/lice-counts/weekly`."""
        days = available_days("cage", "lice")
        for site in sites():
            spans = [days[cage["cage_id"]] for cage in site["cages"] if cage["cage_id"] in days]
            if not spans:
                continue
            location_id = site["location_id"]
            first, last = min(span[0] for span in spans), max(span[1] for span in spans) + timedelta(weeks=1)
            weeks = {
                "from_week": first.strftime("%G-W%V"),
                "to_week": last.strftime("%G-W%V"),
            }  # `to_week` is exclusive
            for cage in get(f"locations/{location_id}/lice-counts/weekly", weeks)["cages"]:
                yield [{"location_id": location_id, "cage_id": cage["cage_id"], **one} for one in cage["lice_data"]]

    @dlt.resource(
        write_disposition=SCD2, primary_key=["location_id", "cage_id", "harvest_report_id"], merge_key="location_id"
    )
    def harvest_reports() -> Iterator[TDataItems]:
        """Every harvest report of a site, from `GET /locations/{location_id}/harvest-report`."""
        for site in sites():
            location_id = site["location_id"]
            for one in get(f"locations/{location_id}/harvest-report")["cages"]:
                ids = {"location_id": location_id, "cage_id": one["cage"]["id"]}
                yield [{**ids, **report} for report in one["harvest_data"]]

    @dlt.resource(write_disposition=SCD2, primary_key=["cage_id", "id"], merge_key="cage_id")
    def smolt_reports() -> Iterator[TDataItems]:
        """Every smolt report of a cage, from `GET /cages/{cage_id}/smolt-reports` and each report's own route."""
        for cage_id in available_days("cage", "smolt_reports"):
            path = f"cages/{cage_id}/smolt-reports"
            yield [get(f"{path}/{listed['id']}")["report"] for listed in get(path)["reports"]]

    return (
        access_info,
        available_data,
        register("cages", "cage_id"),
        register("locations", "location_id"),
        register("bioscopes", "bioscope_id", detail=True),
        cage_fish_groups,
        cage_biomass_daily_estimates,
        *(measurements(owner, series) for series in SERIES for owner in series.owners),
        lice_counts_weekly,
        harvest_reports,
        smolt_reports,
    )
