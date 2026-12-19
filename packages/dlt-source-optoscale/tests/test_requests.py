"""Credentials, refusals and the rate limit."""

import pytest

from tests.conftest import PASSWORD, FakeOptoscale, make_pipeline, open_rows, run, source


def test_the_rate_limit_is_waited_out_for_as_long_as_the_api_says(api: FakeOptoscale):
    api.refusals = [(429, {"Retry-After": "840"})]
    run(make_pipeline("limited"), source(), "access_info")
    assert api.slept == [840]


def test_a_refused_request_says_why_and_not_the_password(api: FakeOptoscale):
    with pytest.raises(Exception, match="401 Unauthorized from Optoscale") as failure:
        run(make_pipeline("refused"), source(api_user_id="999"), "access_info")
    assert PASSWORD not in str(failure.value)


def test_a_numeric_user_id_from_the_environment_is_used_as_text(api: FakeOptoscale, monkeypatch):
    from dlt_source_optoscale import optoscale_source  # noqa: PLC0415

    monkeypatch.setenv("SOURCES__OPTOSCALE__API_USER_ID", "1234")
    monkeypatch.setenv("SOURCES__OPTOSCALE__API_PASSWORD", PASSWORD)
    run(make_pipeline("from_env"), optoscale_source(), "access_info")


def test_stays_are_read_from_a_list_or_from_an_envelope_around_one(api: FakeOptoscale):
    """The spec does not say which `GET /cages/{id}/fish-groups` answers."""
    stays = api._stays
    api._stays = lambda cage, params: {"cage_id": cage, "fish_groups": stays(cage, params)}  # type: ignore[method-assign,assignment]
    pipeline = make_pipeline("envelope")
    run(pipeline, source(), "cage_fish_groups")
    assert open_rows(pipeline, "cage_fish_groups", "cage_id", "fish_group_id") == [(1, 7)]
