"""Credentials, refusals and the rate limit."""

import pytest

from tests.conftest import PASSWORD, FakeOptoscale, make_pipeline, run, source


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


def test_a_response_without_its_records_fails_and_names_what_it_held(api: FakeOptoscale):
    api._stays = lambda cage, params: {"message": "moved"}  # type: ignore[method-assign,assignment]
    with pytest.raises(Exception, match=r"cages/1/fish-groups: no single list in the response"):
        run(make_pipeline("no_records"), source(), "cage_fish_groups")
