"""Credentials, refusals and the rate limit."""

from base64 import b64encode

import pytest

from tests.conftest import PASSWORD, FakeOptoscale, make_pipeline, run, source


def test_the_rate_limit_is_waited_out_for_as_long_as_the_api_says(api: FakeOptoscale):
    api.refusals = [(429, {"Retry-After": "840"})]
    run(make_pipeline("limited"), source(), "access_info")
    assert api.slept == [840]


def test_a_refused_request_says_why_and_not_the_password(api: FakeOptoscale):
    with pytest.raises(Exception, match="401 Unauthorized from Optoscale") as failure:
        run(make_pipeline("refused"), source(api_user_id="999"), "access_info")
    for secret in (PASSWORD, b64encode(f"999:{PASSWORD}".encode()).decode()):
        assert secret not in str(failure.value), "as text, or as the request's Authorization header carries it"
