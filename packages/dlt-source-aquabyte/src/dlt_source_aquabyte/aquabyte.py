"""dlt source for the Aquabyte API v3.

Endpoints, params and record shapes: https://api.aquabyte.ai/v3/docs, committed as
`specs/openapi.json`.

Each resource takes its endpoint's params in snake_case, plus a `params` escape hatch
merged into the query string last. Bind them per resource or set them in config under
`[sources.aquabyte.<resource>]`; see the README. The window params are the exception:
they come from the resource's incremental, which is where a caller sets a window. A
windowed resource also takes `max_window_days`, the width its window is split at.
"""

from collections.abc import Iterator
from typing import Any

import dlt
from dlt.common.schema.typing import TScd2StrategyDict
from dlt.common.typing import TDataItems
from dlt.sources import DltResource
from dlt.sources.helpers.rest_client.auth import APIKeyAuth
from dlt.sources.helpers.rest_client.client import RESTClient
from dlt.sources.helpers.rest_client.paginators import (
    JSONResponseCursorPaginator,
    SinglePagePaginator,
)

from dlt_source_aquabyte.columns import (
    BIOMASS_COLUMNS,
    BREATHING_INDEX_COLUMNS,
    ENVIRONMENTAL_COLUMNS,
    ENVIRONMENTAL_LATEST_COLUMNS,
    HARVEST_REPORT_COLUMNS,
    LICE_COUNT_COLUMNS,
    SITE_COLUMNS,
    SWIM_SPEED_COLUMNS,
    WELFARE_SCORES_COLUMNS,
)
from dlt_source_aquabyte.windows import DATE_PARAMS, TIME_PARAMS, WindowParams, windows_to_request

SCD2: TScd2StrategyDict = {"disposition": "merge", "strategy": "scd2"}
"""Registry tables are versioned, never replaced. Why, and how to take the other side:
`REFERENCE.md#the-site-registry-is-versioned`."""


def _query(extra: dict[str, Any] | None = None, **named: Any) -> dict[str, Any]:
    params = {key: value for key, value in named.items() if value is not None}
    if extra:
        params.update(extra)
    return params


def _windowed_queries(
    resource: str,
    window_params: WindowParams,
    incremental: dlt.sources.incremental[str] | None,
    params: dict[str, Any] | None,
    max_window_days: int | None,
    **named: Any,
) -> list[dict[str, Any]]:
    """The query params of every request a windowed resource makes, oldest window first.

    A window start is the one thing a request may not go out without: the API would answer
    with a default window of its own, which nothing here chose.
    """
    spans = windows_to_request(resource, window_params, incremental, params, named.get("period"), max_window_days)
    queries = [_query(params, **named, **{window_params.start: start, window_params.end: end}) for start, end in spans]
    if any(query.get(window_params.start) is None for query in queries):
        raise ValueError(
            f"{resource}: the request carries no {window_params.start}. Set {window_params.config_key} under "
            f"[sources.aquabyte] to start the cursor, bind a window on the resource's incremental_* argument "
            f"to backfill (see REFERENCE.md), or send {window_params.start} yourself through params."
        )
    return queries


@dlt.source(max_table_nesting=0)
def aquabyte_source(  # noqa: C901 — each resource is a closure over the one client, and counts here
    base_url: str = dlt.config.value,
    api_key: str = dlt.secrets.value,
    initial_date: str | None = None,
    initial_time: str | None = None,
) -> tuple[DltResource, ...]:
    """Aquabyte API v3 dlt source. All resources share one RESTClient.

    Args:
        base_url: The API root, e.g. `https://api.aquabyte.ai/v3/`.
        api_key: Sent as the `apikey` header.
        initial_date: Cursor start for the date-based resources (YYYY-MM-DD). Needed only
            when such a resource runs without a bound window; erroring then, not before.
        initial_time: As `initial_date`, for the time-based resources (ISO 8601).
    """
    client = RESTClient(
        base_url=base_url,
        auth=APIKeyAuth(name="apikey", api_key=api_key, location="header"),
        paginator=JSONResponseCursorPaginator(cursor_path="nextToken", cursor_param="nextToken"),
    )

    @dlt.resource(write_disposition=SCD2, merge_key="id", columns=SITE_COLUMNS)
    def sites(site_id: str | None = None, params: dict[str, Any] | None = None) -> Iterator[TDataItems]:
        """Every site from `GET /sites`, or one from `GET /sites/{siteId}` when `site_id` is bound.

        Both endpoints write the same table.
        """
        pages = client.paginate(
            f"/sites/{site_id}" if site_id is not None else "/sites",
            params=_query(params),
            data_selector="sites",
            paginator=SinglePagePaginator(),
        )
        yield from pages

    @dlt.resource(write_disposition="merge", primary_key=["penId", "fromTime", "toTime"], columns=ENVIRONMENTAL_COLUMNS)
    def environmental(
        pen_id: str = "all",
        period: str | None = None,
        params: dict[str, Any] | None = None,
        max_window_days: int | None = None,
        incremental_from_time: dlt.sources.incremental[str] | None = dlt.sources.incremental(
            "fromTime", initial_value=initial_time
        ),
    ) -> Iterator[TDataItems]:
        """Environmental readings from `GET /environmental`."""
        for query in _windowed_queries(
            "environmental", TIME_PARAMS, incremental_from_time, params, max_window_days, penId=pen_id, period=period
        ):
            yield from client.paginate("/environmental", params=query, data_selector="data")

    @dlt.resource(write_disposition="replace", columns=ENVIRONMENTAL_LATEST_COLUMNS)
    def environmental_latest(pen_id: str = "all", params: dict[str, Any] | None = None) -> Iterator[TDataItems]:
        """The latest environmental reading per pen from `GET /environmental/latest`."""
        yield from client.paginate(
            "/environmental/latest",
            params=_query(params, penId=pen_id),
            data_selector="data",
            paginator=SinglePagePaginator(),
        )

    @dlt.resource(write_disposition="merge", primary_key=["penId", "date"], columns=BIOMASS_COLUMNS)
    def biomass(
        pen_id: str = "all",
        bucket_size: int | None = None,
        params: dict[str, Any] | None = None,
        max_window_days: int | None = None,
        incremental_date: dlt.sources.incremental[str] | None = dlt.sources.incremental(
            "date", initial_value=initial_date
        ),
    ) -> Iterator[TDataItems]:
        """Daily biomass from `GET /biomass`."""
        for query in _windowed_queries(
            "biomass", DATE_PARAMS, incremental_date, params, max_window_days, penId=pen_id, bucketSize=bucket_size
        ):
            yield from client.paginate("/biomass", params=query, data_selector="biomass")

    @dlt.resource(
        write_disposition="merge",
        primary_key=["penId", "slaughterStartDate", "mainReport", "asOfDate"],
        columns=HARVEST_REPORT_COLUMNS,
    )
    def harvest_report(
        pen_id: str = "all",
        params: dict[str, Any] | None = None,
        max_window_days: int | None = None,
        incremental_slaughter_start_date: dlt.sources.incremental[str] | None = dlt.sources.incremental(
            "slaughterStartDate", initial_value=initial_date
        ),
    ) -> Iterator[TDataItems]:
        """Harvest reports from `GET /biomass/harvestReport`."""
        for query in _windowed_queries(
            "harvest_report", DATE_PARAMS, incremental_slaughter_start_date, params, max_window_days, penId=pen_id
        ):
            yield from client.paginate(
                "/biomass/harvestReport",
                params=query,
                data_selector="reports",
                paginator=SinglePagePaginator(),
            )

    @dlt.resource(write_disposition="merge", primary_key=["penId", "date"], columns=LICE_COUNT_COLUMNS)
    def lice_count(
        pen_id: str = "all",
        params: dict[str, Any] | None = None,
        max_window_days: int | None = None,
        incremental_date: dlt.sources.incremental[str] | None = dlt.sources.incremental(
            "date", initial_value=initial_date
        ),
    ) -> Iterator[TDataItems]:
        """Lice counts from `GET /liceCount`."""
        for query in _windowed_queries(
            "lice_count", DATE_PARAMS, incremental_date, params, max_window_days, penId=pen_id
        ):
            yield from client.paginate("/liceCount", params=query, data_selector="liceCount")

    @dlt.resource(write_disposition="merge", primary_key=["penId", "fromTime", "toTime"], columns=SWIM_SPEED_COLUMNS)
    def behaviour_swim_speed(
        pen_id: str = "all",
        period: str | None = None,
        params: dict[str, Any] | None = None,
        max_window_days: int | None = None,
        incremental_from_time: dlt.sources.incremental[str] | None = dlt.sources.incremental(
            "fromTime", initial_value=initial_time
        ),
    ) -> Iterator[TDataItems]:
        """Swim speed and tilt from `GET /behaviour/swimSpeed`."""
        for query in _windowed_queries(
            "behaviour_swim_speed",
            TIME_PARAMS,
            incremental_from_time,
            params,
            max_window_days,
            penId=pen_id,
            period=period,
        ):
            yield from client.paginate("/behaviour/swimSpeed", params=query, data_selector="swimSpeed")

    @dlt.resource(write_disposition="merge", primary_key=["penId", "fromTime"], columns=BREATHING_INDEX_COLUMNS)
    def behaviour_breathing_index(
        pen_id: str = "all",
        params: dict[str, Any] | None = None,
        max_window_days: int | None = None,
        incremental_from_time: dlt.sources.incremental[str] | None = dlt.sources.incremental(
            "fromTime", initial_value=initial_time
        ),
    ) -> Iterator[TDataItems]:
        """Breathing index from `GET /behaviour/breathingIndex`, which documents no `period`."""
        for query in _windowed_queries(
            "behaviour_breathing_index", TIME_PARAMS, incremental_from_time, params, max_window_days, penId=pen_id
        ):
            yield from client.paginate("/behaviour/breathingIndex", params=query, data_selector="breathingIndex")

    @dlt.resource(write_disposition="merge", primary_key=["penId", "date"], columns=WELFARE_SCORES_COLUMNS)
    def welfare_scores(
        pen_id: str = "all",
        params: dict[str, Any] | None = None,
        max_window_days: int | None = None,
        incremental_date: dlt.sources.incremental[str] | None = dlt.sources.incremental(
            "date", initial_value=initial_date
        ),
    ) -> Iterator[TDataItems]:
        """Welfare scores from `GET /welfareScores` — one row per pen and date, categories nested."""
        for query in _windowed_queries(
            "welfare_scores", DATE_PARAMS, incremental_date, params, max_window_days, penId=pen_id
        ):
            yield from client.paginate("/welfareScores", params=query, data_selector="welfareScores")

    return (
        sites,
        environmental,
        environmental_latest,
        biomass,
        harvest_report,
        lice_count,
        behaviour_swim_speed,
        behaviour_breathing_index,
        welfare_scores,
    )
