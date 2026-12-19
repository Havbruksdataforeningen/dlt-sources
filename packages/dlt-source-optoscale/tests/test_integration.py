"""Against the real Optoscale API: `uv run pytest -m integration -s`. Only reads.

Credentials come from dlt's config: `[sources.optoscale]` in `.dlt/secrets.toml`, or
`SOURCES__OPTOSCALE__API_USER_ID` and `SOURCES__OPTOSCALE__API_PASSWORD`. Missing credentials fail, not skip.
It prints counts and field names, never values, so its output can be pasted into an issue.
"""

import time

import dlt
import pytest

from dlt_source_optoscale import optoscale_source
from tests.conftest import UNDOCUMENTED, make_pipeline, query

pytestmark = [pytest.mark.integration]


@pytest.fixture(scope="module", autouse=True)
def require_credentials():
    for name in ("api_user_id", "api_password"):
        try:
            value = dlt.secrets.get(f"sources.optoscale.{name}", str)
        except KeyError:
            value = None
        if not value:
            pytest.fail(f"No sources.optoscale.{name}. See .dlt/secrets.toml.example, or set it in the environment.")


def _report(pipeline, resource: str, seconds: float) -> None:
    for table in pipeline.default_schema.data_tables(include_incomplete=False):
        if table.get("resource") != resource:
            continue
        name = table["name"]
        fields = sorted(column for column in table["columns"] if not column.startswith("_dlt"))
        rows = query(pipeline, f"SELECT COUNT(*) FROM {name}")[0][0]
        print(f"{name}: {rows} rows in {seconds:.0f} s, fields {fields}")  # noqa: T201


def test_every_table_loads_for_the_days_there_are():
    """Every request the source makes, a table at a time, so that one table's failure hides no other's.

    One pipeline, so the first table that needs `available-data` walks back to `initial_date`, and the rest
    use what its state holds. It also shows the shape of the undocumented routes, once a cage has data.
    """
    source = optoscale_source()
    pipeline = make_pipeline("integ_tables")
    failed = {}
    for name in list(source.resources):
        started = time.monotonic()
        try:
            pipeline.run(source.with_resources(name)).raise_on_failed_jobs()
        except Exception as error:  # noqa: BLE001 — every table is tried, and all failures are reported below
            pipeline.abort_packages()
            while error.__cause__ is not None:
                error = error.__cause__
            failed[name] = f"{type(error).__name__}: {str(error)[:400]}"
            continue
        _report(pipeline, name, time.monotonic() - started)
    print(f"The spec does not describe {sorted(UNDOCUMENTED)}: compare their fields above.")  # noqa: T201
    for name, error in failed.items():
        print(f"FAILED {name}: {error}")  # noqa: T201
    assert not failed, sorted(failed)
