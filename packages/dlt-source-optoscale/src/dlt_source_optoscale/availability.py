"""Which sites, cages and fish groups the key reads, and the days each has data for.

`GET /access-control/available-data` says both, 31 days at a time. So a run asks about the latest 31 days and
adds them to the days the source state holds. The days before, back to `initial_date`, are asked about only when
there is reason to: on a first run, after `initial_date` is moved earlier, and when the latest days name a site,
a cage or a fish group for the first time.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from dlt_source_optoscale.client import Api
from dlt_source_optoscale.windows import back_from

MAX_DAYS = 31
"""The widest range the route answers, both days included. Its description does not say so."""

Days = dict[str, list[str]]
"""First and last day with data, per kind of data, as `available-data` names the kinds: `biomass`, `lice`, …"""


def today() -> date:
    """The last day the route answers for: today in UTC."""
    return datetime.now(UTC).date()


@dataclass(frozen=True)
class Available:
    """What the answers of one run name. A cage the key no longer reads is not among them, so nothing is asked for it."""

    sites: list[dict[str, Any]]  # of the latest days, as answered
    days: dict[str, dict[str, Days]]  # per `location`, `cage` and `fish_group`, and then per id

    def ids(self, owner: str, module: str | None = None) -> list[int]:
        """Every site, cage or fish group named. With `module`, only those that have that kind of data."""
        return [int(owner_id) for owner_id, days in self.days[owner].items() if module is None or module in days]

    def spans(self, owner: str, module: str) -> dict[int, tuple[date, date]]:
        """First and last day with `module` data, in this run or an earlier one, per site, cage or fish group."""
        return {
            int(owner_id): (date.fromisoformat(days[module][0]), date.fromisoformat(days[module][1]))
            for owner_id, days in self.days[owner].items()
            if module in days
        }


def ask_available_data(api: Api, initial: date, state: dict[str, Any]) -> Available:
    """Asks about the latest days, and about the days before when there is reason to. `state` is the source's."""
    stored: dict[str, dict[str, Days]] = state.setdefault("available_days", {})
    named: dict[str, dict[str, Days]] = {"location": {}, "cage": {}, "fish_group": {}}

    def ask(first: date, last: date) -> list[dict[str, Any]]:
        params = {"from_date": first.isoformat(), "to_date": last.isoformat(), "include_fish_groups": "true"}
        sites = api.get("access-control/available-data", params)["locations"]
        for owner, owner_id, available in _named(sites):
            days = named[owner][str(owner_id)] = stored.setdefault(owner, {}).setdefault(str(owner_id), {})
            _add(days, available)
        return sites

    known = sum(map(len, stored.values()))
    windows = back_from(today(), initial, MAX_DAYS)
    latest = ask(*next(windows))
    names_something_new = sum(map(len, stored.values())) > known
    looked_back_to = state.get("available_days_from", date.max.isoformat())
    if names_something_new or initial.isoformat() < looked_back_to:
        for window in windows:
            ask(*window)
        state["available_days_from"] = initial.isoformat()
    return Available(latest, named)


def _named(sites: list[dict[str, Any]]) -> Iterator[tuple[str, int, dict[str, Any]]]:
    """Every site, cage and fish group of an answer, with what it has data for. A site has what its cages have."""
    for site in sites:
        for cage in site["cages"]:
            yield "location", site["location_id"], cage["available_data"]
            yield "cage", cage["cage_id"], cage["available_data"]
            for group in cage.get("fish_groups", []):
                yield "fish_group", group["fish_group_id"], group["available_data"]


def _add(days: Days, available: dict[str, Any]) -> None:
    for module, data in available.items():
        for span in data["query_ranges"]:
            first, last = days.get(module, (span["from_date"], span["to_date"]))
            days[module] = [min(first, span["from_date"]), max(last, span["to_date"])]
