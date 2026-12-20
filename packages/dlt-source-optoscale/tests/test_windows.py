"""Which days `available-data` is asked for, and which days each series then asks for."""

from datetime import date, timedelta

import pytest

from tests.conftest import TODAY, FakeOptoscale, make_pipeline, open_rows, query, run, source

HOURLY = "cage_behavior_hourly"
PATH = "cages/1/behavior"

INDEX = "access-control/available-data"
LATEST = ("2026-11-17", "2026-12-17")
SINCE = date(2025, 1, 1)
"""An `initial_date` before the fake's longest history, 716 days and so 24 windows before `TODAY`."""


def _days(windows: list[tuple[str, str]]) -> list[int]:
    return [(date.fromisoformat(last) - date.fromisoformat(first)).days + 1 for first, last in windows]


def _history(api: FakeOptoscale, pipeline_name: str, initial_date: date = SINCE):
    """A pipeline that has run once, over a history longer than `available-data` answers at a time."""
    api.first = TODAY - timedelta(days=399)
    pipeline = make_pipeline(pipeline_name)
    run(pipeline, source(initial_date=initial_date.isoformat()), "cage_health", "fish_group_health")
    return pipeline


def test_a_first_run_asks_for_every_31_days_back_to_the_initial_date(api: FakeOptoscale):
    _history(api, "first")

    windows = api.windows(INDEX)
    assert (windows[0], windows[-1][0]) == (LATEST, SINCE.isoformat())
    assert max(_days(windows)) == 31, "the API refuses more"
    assert sum(_days(windows)) == (TODAY - SINCE).days + 1, "every day is asked for once"
    for path in ("cages/1/health", "fish-groups/7/health"):
        assert api.windows(path)[0][0] == api.first.isoformat(), "read from the first day, 400 days back"


def test_the_next_run_asks_for_the_latest_31_days_and_still_reads_from_the_first_day(api: FakeOptoscale):
    pipeline = _history(api, "next")
    api.requests.clear()
    run(pipeline, source(initial_date=SINCE.isoformat()), "cage_health")

    assert api.windows(INDEX) == [LATEST]
    assert api.windows("cages/1/health")[0][0] == api.first.isoformat()


def test_a_cage_with_no_data_in_the_latest_31_days_is_still_read(api: FakeOptoscale):
    pipeline = _history(api, "fallow")
    api.today = TODAY + timedelta(days=40)
    api.requests.clear()
    run(pipeline, source(initial_date=SINCE.isoformat()), "cage_health")

    assert api.windows(INDEX) == [("2026-12-27", "2027-01-26")]
    assert api.windows("cages/1/health")[0][0] == api.first.isoformat()
    assert len(open_rows(pipeline, "cage_health", "day")) == 400


def test_a_source_run_in_a_second_pipeline_asks_again(api: FakeOptoscale):
    loaded = source(initial_date=SINCE.isoformat())
    for name in ("one", "another"):
        pipeline = make_pipeline(name)
        run(pipeline, loaded.with_resources("cage_health"))
        assert len(open_rows(pipeline, "cage_health", "day")) == 3
    assert len(api.windows(INDEX)) == 2 * 24


def test_a_cage_the_key_stops_reading_is_not_asked_for_and_its_rows_stay(api: FakeOptoscale):
    pipeline = _history(api, "lost")
    del api.cages[1]
    api.requests.clear()
    run(pipeline, source(initial_date=SINCE.isoformat()), "cage_health", "fish_group_health")

    assert not api.windows("cages/1/health")
    assert not api.windows("fish-groups/7/health"), "its fish group is named under it"
    assert len(open_rows(pipeline, "cage_health", "day")) == 400


def test_a_site_the_key_stops_reading_is_not_asked_for_and_its_rows_stay(api: FakeOptoscale):
    pipeline = make_pipeline("lost_site")
    run(pipeline, source(), "harvest_reports")
    api.cages = {}
    api.requests.clear()
    run(pipeline, source(), "harvest_reports")

    assert not api.calls("locations/10/harvest-report")
    assert len(open_rows(pipeline, "harvest_reports", "harvest_report_id")) == 1


@pytest.mark.parametrize("new", ["cage", "fish group"])
def test_a_new_cage_or_fish_group_is_looked_for_back_to_the_initial_date(api: FakeOptoscale, new: str):
    pipeline = _history(api, "new")
    if new == "cage":
        api.cages[3] = 10
        api.with_data.add(3)
    else:
        api.stays[8] = 1
    path = "cages/3/health" if new == "cage" else "fish-groups/8/health"
    api.requests.clear()
    run(pipeline, source(initial_date=SINCE.isoformat()), "cage_health", "fish_group_health")

    assert len(api.windows(INDEX)) == 24
    assert api.windows(path)[0][0] == api.first.isoformat()


def test_an_earlier_initial_date_is_looked_back_to_and_a_later_one_changes_nothing(api: FakeOptoscale):
    pipeline = _history(api, "earlier", initial_date=TODAY - timedelta(days=100))
    assert api.windows("cages/1/health")[0][0] == "2026-09-08", "the initial date, 100 days back"

    api.requests.clear()
    run(pipeline, source(initial_date=SINCE.isoformat()), "cage_health")
    assert api.windows(INDEX)[-1][0] == SINCE.isoformat()
    assert api.windows("cages/1/health")[0][0] == api.first.isoformat()

    api.requests.clear()
    run(pipeline, source(initial_date=(TODAY - timedelta(days=50)).isoformat()), "cage_health")
    assert api.windows(INDEX) == [LATEST]
    assert api.windows("cages/1/health")[0][0] == api.first.isoformat()


def test_a_long_history_is_split_at_what_the_api_answers(api: FakeOptoscale):
    api.first = TODAY - timedelta(days=399)
    pipeline = make_pipeline("long")
    run(pipeline, source(), "cage_health", "cage_weight_distributions", HOURLY)

    assert len(api.calls("cages/1/health")) == 2
    assert len(api.calls("cages/1/weight-distributions")) == 14
    assert len(api.calls(PATH)) == 29
    for table in ("cage_health", "cage_weight_distributions", HOURLY):
        assert len(open_rows(pipeline, table, "cage_id")) == 400, table


def test_the_next_days_run_of_a_windowed_series_takes_one_request(api: FakeOptoscale):
    api.first, api.last = TODAY - timedelta(days=100), TODAY - timedelta(days=1)
    pipeline = make_pipeline("resumes")
    run(pipeline, source(), HOURLY)
    api.last = TODAY
    api.requests.clear()
    run(pipeline, source(), HOURLY)
    assert api.windows(PATH) == [("2026-12-04", "2026-12-17")]


def test_days_missed_are_caught_up(api: FakeOptoscale):
    api.first = TODAY - timedelta(days=100)
    pipeline = make_pipeline("catches_up")
    api.last = TODAY - timedelta(days=30)
    run(pipeline, source(), HOURLY)
    api.last = TODAY
    run(pipeline, source(), HOURLY)
    assert len(open_rows(pipeline, HOURLY, "timestamp")) == 101


def test_a_licence_extended_backwards_is_read_from_its_new_start_inside_the_latest_31_days(api: FakeOptoscale):
    pipeline = make_pipeline("backwards")
    run(pipeline, source(), HOURLY)
    api.first = TODAY - timedelta(days=50)
    run(pipeline, source(), HOURLY)
    assert len(open_rows(pipeline, HOURLY, "timestamp")) == 31, "the days before are not asked about"


def test_a_correction_inside_the_window_gets_a_version_and_closes_only_its_own_day(api: FakeOptoscale):
    api.first = TODAY - timedelta(days=40)
    pipeline = make_pipeline("window_version")
    run(pipeline, source(), HOURLY)
    api.changes = {TODAY - timedelta(days=3): {"fish_group_name": "Renamed"}}
    run(pipeline, source(), HOURLY)
    assert len(open_rows(pipeline, HOURLY, "timestamp")) == 41
    assert query(pipeline, f"SELECT COUNT(*) FROM {HOURLY}") == [(42,)]


def test_a_bound_window_is_sent_as_given_and_leaves_the_stored_days_alone(api: FakeOptoscale):
    api.first = TODAY - timedelta(days=100)
    pipeline = make_pipeline("bound")
    backfill = source()
    backfill.resources[HOURLY].bind(from_date="2026-11-01", to_date="2026-11-10")
    run(pipeline, backfill, HOURLY)
    assert api.windows(PATH) == [("2026-11-01", "2026-11-10")]

    api.requests.clear()
    run(pipeline, source(), HOURLY)
    assert api.windows(PATH)[0][0] == api.first.isoformat(), "a bound run is not a first contact"


def test_a_bound_window_wider_than_the_data_is_cut_to_the_days_there_are(api: FakeOptoscale):
    api.first = TODAY - timedelta(days=20)
    backfill = source()
    backfill.resources[HOURLY].bind(from_date="2026-01-01", to_date="2027-12-31")
    run(make_pipeline("cut"), backfill, HOURLY)
    windows = api.windows(PATH)
    assert (windows[0][0], windows[-1][1]) == (api.first.isoformat(), TODAY.isoformat())


def test_a_fish_groups_stays_are_joined(api: FakeOptoscale):
    """A group that moved is listed under both cages, and is still asked for once per window."""
    api.cages, api.with_data = {1: 10, 3: 10}, {1, 3}
    original = api._available_data

    def moved(params: dict[str, str]) -> dict:
        answer = original(params)
        first, second = answer["locations"][0]["cages"]
        second["fish_groups"] = [{**group, "from_date": "2026-12-16"} for group in first["fish_groups"]]
        return answer

    api._available_data = moved  # type: ignore[method-assign]
    run(make_pipeline("moved"), source(), "fish_group_health")
    assert api.windows("fish-groups/7/health") == [("2026-12-15", "2026-12-17")]


def test_weekly_lice_include_the_current_week(api: FakeOptoscale):
    """`to_week` is exclusive. The week after 25 December 2026 is week 53 of 2026, which starts in 2026 and ends in 2027."""
    api.today = api.last = date(2026, 12, 25)
    run(make_pipeline("weekly"), source(), "lice_counts_weekly")
    (call,) = api.calls("locations/10/lice-counts/weekly")
    assert (call.params["from_week"], call.params["to_week"]) == ("2026-W51", "2026-W53")
