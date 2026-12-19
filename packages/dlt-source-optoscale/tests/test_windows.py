"""Which days each series asks for."""

from datetime import date, timedelta

import pytest

from tests.conftest import TODAY, FakeOptoscale, make_pipeline, open_rows, query, run, source

HOURLY = "cage_behavior_hourly"
PATH = "cages/1/behavior"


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


def test_a_licence_extended_backwards_is_read_from_its_new_start(api: FakeOptoscale):
    pipeline = make_pipeline("backwards")
    run(pipeline, source(), HOURLY)
    api.first = TODAY - timedelta(days=50)
    run(pipeline, source(), HOURLY)
    assert len(open_rows(pipeline, HOURLY, "timestamp")) == 51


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


def test_a_fish_groups_stays_are_joined(api: FakeOptoscale):
    """A group that moved is listed under both cages, and is still asked for once per window."""
    api.cages, api.with_data = {1: 10, 3: 10}, {1, 3}
    original = api._available_data

    def moved(params: dict[str, str]) -> dict:
        answer = original(params)
        first, second = answer["locations"][0]["cages"]
        second["fish_groups"] = [{**first["fish_groups"][0], "from_date": "2026-12-16"}]
        return answer

    api._available_data = moved  # type: ignore[method-assign]
    run(make_pipeline("moved"), source(), "fish_group_health")
    assert api.windows("fish-groups/7/health") == [("2026-12-15", "2026-12-17")]


@pytest.mark.parametrize(
    ("last", "weeks"),
    [(date(2026, 12, 17), ("2026-W51", "2026-W52")), (date(2026, 12, 31), ("2026-W51", "2027-W01"))],
)
def test_weekly_lice_include_the_current_week(api: FakeOptoscale, last: date, weeks: tuple[str, str]):
    """`to_week` is exclusive, and 2026 has a week 53."""
    api.last = last
    run(make_pipeline("weekly"), source(), "lice_counts_weekly")
    (call,) = api.calls("locations/10/lice-counts/weekly")
    assert (call.params["from_week"], call.params["to_week"]) == weeks
