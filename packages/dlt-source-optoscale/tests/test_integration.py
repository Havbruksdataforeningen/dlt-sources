"""Against the real Optoscale API: `uv run pytest -m integration -s`. Only reads.

Credentials come from dlt's config: `[sources.optoscale]` in `.dlt/secrets.toml`, or
`SOURCES__OPTOSCALE__API_USER_ID` and `SOURCES__OPTOSCALE__API_PASSWORD`. Missing credentials fail, not skip.
It prints counts and field names, never values, so its output can be pasted into an issue.
"""

import dlt
import pytest

from dlt_source_optoscale import optoscale_source
from tests.conftest import UNDOCUMENTED, make_pipeline, query

pytestmark = [pytest.mark.integration]

REGISTERS = ("access_info", "available_data", "cages", "locations", "bioscopes", "cage_fish_groups")


@pytest.fixture(scope="module", autouse=True)
def require_credentials():
    for name in ("api_user_id", "api_password"):
        try:
            value = dlt.secrets.get(f"sources.optoscale.{name}", str)
        except KeyError:
            value = None
        if not value:
            pytest.fail(f"No sources.optoscale.{name}. See .dlt/secrets.toml.example, or set it in the environment.")


def _report(pipeline) -> None:
    schema = pipeline.default_schema
    for table in schema.data_tables(include_incomplete=False):
        name = table["name"]
        fields = sorted(column for column in table["columns"] if not column.startswith("_dlt"))
        print(f"{name}: {query(pipeline, f'SELECT COUNT(*) FROM {name}')[0][0]} rows, fields {fields}")  # noqa: T201


def test_the_registers_load():
    pipeline = make_pipeline("integ_registers")
    pipeline.run(optoscale_source().with_resources(*REGISTERS)).raise_on_failed_jobs()
    _report(pipeline)
    assert query(pipeline, "SELECT COUNT(*) FROM cages")[0][0] > 0


def test_everything_loads_for_the_days_there_are():
    """Every request the source makes. It also shows the shape of the undocumented routes, once a cage has data."""
    pipeline = make_pipeline("integ_all")
    pipeline.run(optoscale_source()).raise_on_failed_jobs()
    _report(pipeline)
    print(f"The spec does not describe {sorted(UNDOCUMENTED)}: compare their fields above.")  # noqa: T201
