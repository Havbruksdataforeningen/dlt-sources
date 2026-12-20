"""Shared fixtures: a fake Optoscale under `requests`, so the whole real stack runs and only the socket is gone.

It holds a small world (cages, fish groups, the days each has data for) and builds each record from the
examples in `specs/openapi.json`. Every body it sends is validated against that spec, and it refuses what the
spec says the API refuses, so a request or a record the API could not produce fails the test.
"""

import copy
import json
import os
import re
import time
from base64 import b64encode
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import dlt
import pytest
from dlt.common.configuration.container import Container
from dlt.common.configuration.specs.pluggable_run_context import PluggableRunContext
from jsonschema import Draft202012Validator
from requests.adapters import HTTPAdapter
from requests.models import PreparedRequest, Response

from dlt_source_optoscale import availability, optoscale_source

SPEC = json.loads((Path(__file__).parent.parent / "specs" / "openapi.json").read_text())
PREFIX = "/external-api/v3/"
USER_ID, PASSWORD = "1234", "not-a-real-password"

UNDOCUMENTED = {
    path.removeprefix(PREFIX)
    for path, methods in SPEC["paths"].items()
    if not methods["get"]["responses"]["200"].get("content")
}
"""Routes whose response the spec does not describe: the stays of a cage, and a fish group's behaviour and
environment. The fake answers them as seen live, and is held to a schema the day the spec gets one."""

MODULES = tuple(SPEC["components"]["schemas"]["AvailableDataModulesDto"]["properties"])
NOT_FOR_FISH_GROUPS = {"laksvel", "welfare", "harvest_reports", "smolt_reports"}

TODAY = date(2026, 12, 17)


def _as_json_schema(node: Any) -> Any:
    """OpenAPI 3.0 as JSON Schema: `nullable` becomes a type, and an undeclared field is an error."""
    if isinstance(node, list):
        return [_as_json_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    schema = {key: _as_json_schema(value) for key, value in node.items() if key not in {"nullable", "example"}}
    if isinstance(schema.get("required"), bool):
        del schema["required"]
    if isinstance(schema.get("properties"), dict) and "type" in schema:
        schema["additionalProperties"] = False
    if node.get("nullable") is True:
        return {"anyOf": [schema, {"type": "null"}]}
    return schema


def _corrected(spec: dict[str, Any]) -> dict[str, Any]:
    """The spec where it contradicts its own descriptions and examples (`specs/README.md`)."""
    spec = copy.deepcopy(spec)
    schemas = spec["components"]["schemas"]
    groups = schemas["AvailableDataCageDto"]["properties"]["fish_groups"]
    groups["items"] = groups["items"]["items"]
    reports = schemas["HarvestReportByCageResponseDto"]["properties"]["harvest_data"]
    reports["items"] = {"$ref": "#/components/schemas/HarvestDataDto"}
    for listing, name, single in (
        ("CagesListResponseDto", "cages", "CageWithAccessLevelDto"),
        ("LocationsListResponseDto", "locations", "LocationResponseDto"),
    ):
        record = copy.deepcopy(schemas[single])
        del record["properties"]["accessLevel"]
        record["required"] = [field for field in record.get("required", []) if field != "accessLevel"]
        schemas[listing]["properties"][name]["items"] = record
    weekly = copy.deepcopy(schemas["DailyLiceDataDto"])
    weekly["properties"]["date"]["nullable"] = True
    weekly["required"].remove("date")
    schemas["Cages"]["properties"]["lice_data"]["items"] = weekly
    return spec


JSON_SCHEMA = _as_json_schema(_corrected(SPEC))


def resolve(schema: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema or "allOf" in schema:
        ref = schema["$ref"] if "$ref" in schema else schema["allOf"][0]["$ref"]
        schema = SPEC["components"]["schemas"][ref.rsplit("/", 1)[-1]]
    return schema


def _listed(record: dict[str, Any]) -> dict[str, Any]:
    """A list route's record, live: its own route's record without the access level."""
    return {key: value for key, value in record.items() if key != "accessLevel"}


def example(name: str, /, **values: Any) -> dict[str, Any]:
    """A record of the spec's schema `name`, from the spec's own examples, with `values` set."""
    return {**_example({"$ref": f"#/components/schemas/{name}"}), **values}


def _example(schema: dict[str, Any]) -> Any:
    schema = resolve(schema) if "example" not in schema else schema
    if "properties" in schema:
        return {key: _example(value) for key, value in schema["properties"].items()}
    if "example" in schema:
        return schema["example"]
    if "enum" in schema:
        return schema["enum"][0]
    if schema.get("type") == "array":
        return [_example(schema["items"])]
    if schema.get("nullable"):
        return None
    return {"number": 1, "integer": 1, "string": "text", "boolean": False, "object": {}}[schema["type"]]


def days_between(first: date, last: date) -> list[date]:
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


@dataclass(frozen=True)
class Recorded:
    """One request as it left the session."""

    method: str
    path: str
    params: dict[str, str]


@dataclass
class FakeOptoscale:
    """A world of cages 1 and 2 at site 10. Fish group 7 is in cage 1; cage 2 has a camera and no fish yet."""

    today: date = TODAY
    first: date = TODAY - timedelta(days=2)
    last: date = TODAY
    cages: dict[int, int] = field(default_factory=lambda: {1: 10, 2: 10})
    """Cage to site."""
    stays: dict[int, int] = field(default_factory=lambda: {7: 1})
    """Fish group to cage."""
    with_data: set[int] = field(default_factory=lambda: {1})
    """The cages that have data."""
    removed_days: set[date] = field(default_factory=set)
    changes: dict[date, dict[str, Any]] = field(default_factory=dict)
    """Values that replace a record's own, per day, in every series whose records have the field."""
    requests: list[Recorded] = field(default_factory=list)
    refusals: list[tuple[int, dict[str, str]]] = field(default_factory=list)
    """Statuses and headers to answer the next requests with."""
    slept: list[float] = field(default_factory=list)
    routes: set[str] = field(default_factory=set)
    """The spec's path of every request answered. A route's first body is held to the spec's schema."""

    def calls(self, path: str) -> list[Recorded]:
        return [one for one in self.requests if one.path == path]

    def windows(self, path: str) -> list[tuple[str, str]]:
        return [(one.params["from_date"], one.params["to_date"]) for one in self.calls(path)]

    # Answers, by route.

    def answer(self, path: str, params: dict[str, str]) -> tuple[str, Any]:
        """The spec's path for the request, and the body."""
        fixed = {
            "access-control/my-access-info": self._access_info,
            "access-control/available-data": self._available_data,
            "cages": self._cages,
            "locations": self._locations,
            "bioscopes": self._bioscopes,
        }
        if path in fixed:
            return path, fixed[path](params)
        for pattern, template, respond in (
            (r"cages/(\d+)/fish-groups", "cages/{id}/fish-groups", self._stays),
            (r"cages/(\d+)/smolt-reports", "cages/{cage_id}/smolt-reports", self._smolt_reports),
            (r"cages/(\d+)/smolt-reports/5", "cages/{cage_id}/smolt-reports/{report_id}", self._smolt_report),
            (r"locations/(\d+)/harvest-report", "locations/{location_id}/harvest-report", self._harvest),
            (r"locations/(\d+)/lice-counts/weekly", "locations/{location_id}/lice-counts/weekly", self._weekly),
            (r"bioscopes/(\d+)", "bioscopes/{bioscope_id}", self._bioscope),
        ):
            if match := re.fullmatch(pattern, path):
                return template, respond(int(match[1]), params)
        if match := re.fullmatch(r"(cages|fish-groups)/(\d+)/(.+)", path):
            kind, owner, rest = match[1], int(match[2]), match[3]
            template = f"{kind}/{'{cage_id}' if kind == 'cages' else '{fishGroupId}'}/{rest}"
            if f"{PREFIX}{template}" in SPEC["paths"]:
                return template, self._series(kind, owner, rest, params)
        raise AssertionError(f"the source asked for {path}, which the API does not have")

    def _access_info(self, params: dict[str, str]) -> dict[str, Any]:
        info = {"accessLevel": "client", "clientId": 3, "allowedLocationIds": [], "allowedCageIds": []}
        return {"accessLevel": "client", "clientId": 3, "accessControlInfo": info}

    def _modules(self, cage: int, left_out: set[str], window: tuple[date, date]) -> dict[str, Any]:
        """The days with data, live: only those of the window asked for."""
        first, last = max(self.first, window[0]), min(self.last, window[1])
        span = {"from_date": first.isoformat(), "to_date": last.isoformat()}
        return {
            module: {"available": True, "query_ranges": [span]}
            if cage in self.with_data and first <= last and module not in left_out
            else {
                "available": False,
                "query_ranges": [],
                "unavailable_reason": "not_applicable" if module in left_out else "no_data",
            }
            for module in MODULES
        }

    def _available_data(self, params: dict[str, str]) -> dict[str, Any]:
        assert params["include_fish_groups"] == "true"
        window = date.fromisoformat(params["from_date"]), date.fromisoformat(params["to_date"])
        cages = [
            {
                "cage_id": cage,
                "name": f"Pen {cage}",
                "external_id": None,
                "external_name": None,
                "available_data": self._modules(cage, set(), window),
                "fish_groups": [
                    {
                        "fish_group_id": group,
                        "name": f"Group {group}",
                        "status": "active",
                        "from_date": self.first.isoformat(),
                        "to_date": None,
                        "available_data": self._modules(cage, NOT_FOR_FISH_GROUPS, window),
                    }
                    for group, home in self.stays.items()
                    if home == cage and self.first <= window[1]  # a stay that overlaps the window
                ],
            }
            for cage in self.cages
        ]
        site = {"location_id": 10, "name": "Site A", "aquaculture_site_id": 1001, "cages": cages}
        return {
            "access_level": "client",
            "date_range": {"from": params["from_date"], "to": params["to_date"]},
            "locations": [site],
        }

    def _cages(self, params: dict[str, str]) -> dict[str, Any]:
        cages = [_listed(self._cage(cage, params)) for cage in self.cages]
        return {"accessLevel": "client", "totalCages": len(cages), "cages": cages}

    def _cage(self, cage: int, params: dict[str, str]) -> dict[str, Any]:
        return example("CageWithAccessLevelDto", cage_id=cage, name=f"Pen {cage}")

    def _locations(self, params: dict[str, str]) -> dict[str, Any]:
        return {"accessLevel": "client", "totalLocations": 1, "locations": [_listed(self._location(10, params))]}

    def _location(self, location: int, params: dict[str, str]) -> dict[str, Any]:
        return example("LocationResponseDto", location_id=location)

    def _bioscopes(self, params: dict[str, str]) -> dict[str, Any]:
        return {"access_level": "client", "total_bioscopes": 1, "bioscopes": [example("BioscopeDto", bioscope_id=1501)]}

    def _bioscope(self, bioscope: int, params: dict[str, str]) -> dict[str, Any]:
        return example("BioscopeResponseDto", bioscope_id=bioscope)

    def _stays(self, cage: int, params: dict[str, str]) -> dict[str, Any]:
        stays = [
            {"fish_group_id": group, "name": f"Group {group}", "from_date": self.first.isoformat(), "to_date": None}
            for group, home in self.stays.items()
            if home == cage
        ]
        return {"cage_id": cage, "fish_groups": stays}  # live

    def _smolt_reports(self, cage: int, params: dict[str, str]) -> dict[str, Any]:
        return example("SmoltReportListResponseDto", reports=[example("SmoltReportListItemDto", id=5, cage_id=cage)])

    def _smolt_report(self, cage: int, params: dict[str, str]) -> dict[str, Any]:
        report = example("SmoltReportDetailDataDto", id=5, cage_id=cage)
        return example("SmoltReportDetailResponseDto", report=report)

    def _harvest(self, location: int, params: dict[str, str]) -> dict[str, Any]:
        cages = [
            example(
                "HarvestReportByCageResponseDto",
                cage=example("CageMetadataDto", id=cage),
                harvest_data=[example("HarvestDataDto", harvest_report_id=100 + cage)],
            )
            for cage in sorted(self.with_data)
        ]
        for one in cages:
            one.pop("access_level", None)
        return {"access_level": "client", "location_id": location, "location_name": "Site A", "cages": cages}

    def _weekly(self, location: int, params: dict[str, str]) -> dict[str, Any]:
        assert params["from_week"] < params["to_week"], "to_week is exclusive"
        cages = [
            {
                "cage_id": cage,
                "cage_name": f"Pen {cage}",
                "cage_external_id": None,
                "cage_external_name": None,
                "total_records": 1,
                "lice_data": [
                    example("DailyLiceDataDto", date=None, week=self.last.strftime("%G-W%V"), cage_id=cage)
                ],  # live
            }
            for cage in sorted(self.with_data)
        ]
        return {"location_id": location, "location_name": "Site A", "access_level": "client", "cages": cages}

    def _series(self, kind: str, owner: int, rest: str, params: dict[str, str]) -> dict[str, Any]:
        envelope_name, records_key, record_name = self._series_schemas(kind, rest)
        if rest == "biomass/daily-estimates/sync":
            first, last = self.first, self.last
        else:
            first, last = date.fromisoformat(params["from_date"]), date.fromisoformat(params["to_date"])
            limit = 14 if params.get("granularity") == "hourly" else 365
            assert first <= last, f"{rest}: from_date is after to_date"
            assert (last - first).days < limit, f"{rest}: the range exceeds {limit} days"
        records = [
            self._record(record_name, owner if kind == "cages" else None, day, params)
            for day in days_between(max(first, self.first), min(last, self.last))
            if day not in self.removed_days
        ]
        envelope = example(envelope_name, **{records_key: records})
        if "total_records" in envelope:
            envelope["total_records"] = len(records)
        return envelope

    @staticmethod
    def _series_schemas(kind: str, rest: str) -> tuple[str, str, str]:
        """The envelope, the key of its records and their schema. An undocumented route borrows the cage's."""
        template = f"{kind}/{'{cage_id}' if kind == 'cages' else '{fishGroupId}'}/{rest}"
        if template in UNDOCUMENTED:
            template = f"cages/{{cage_id}}/{rest}"
        body = SPEC["paths"][f"{PREFIX}{template}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        envelope = body["$ref"].rsplit("/", 1)[-1]
        properties = resolve(body)["properties"]
        (key,) = [name for name in properties if name == "data" or name.endswith("_data")]
        return envelope, key, properties[key]["items"]["$ref"].rsplit("/", 1)[-1]

    def _record(self, name: str, cage: int | None, day: date, params: dict[str, str]) -> dict[str, Any]:
        record = example(name)
        for field_name, value in {
            "cage_id": cage or 1,
            "day": day.isoformat(),
            "date": day.isoformat(),
            "timestamp": f"{day.isoformat()}T00:00:00+01:00",
            "daypart": params.get("daypart", "day"),
            "count_type": params.get("count_type"),
            "reporting_type": params.get("reporting_type"),
            **self.changes.get(day, {}),
        }.items():
            if field_name in record:
                record[field_name] = value
        return record

    # The transport.

    def send(self, prepared: PreparedRequest) -> Response:
        parts = urlsplit(prepared.url or "")
        path = parts.path.removeprefix(PREFIX)
        params = {key: value[0] for key, value in parse_qs(parts.query).items()}
        self.requests.append(Recorded(prepared.method or "GET", path, params))
        if self.refusals:
            status, headers = self.refusals.pop(0)
            return _response(prepared, status, {"message": HTTPStatus(status).phrase, "statusCode": status}, headers)
        credentials = b64encode(f"{USER_ID}:{PASSWORD}".encode()).decode()
        if prepared.headers.get("Authorization") != f"Basic {credentials}":
            return _response(prepared, 401, {"message": "Unauthorized", "statusCode": 401})
        if path == "access-control/available-data":  # live: 31 days at most, both counted
            first, last = (
                date.fromisoformat(params["from_date"]),
                date.fromisoformat(params.get("to_date", "9999-12-31")),
            )
            if (last - first).days >= 31:
                return _response(prepared, 400, {"message": "Date range exceeds maximum of 31 days", "statusCode": 400})
        template, body = self.answer(path, params)
        _validate(template, params, body, with_body=template not in self.routes)
        self.routes.add(template)
        return _response(prepared, 200, body)


def _validate(template: str, params: dict[str, str], body: Any, *, with_body: bool) -> None:
    """Every request's params against the spec, and the body too where asked: that is most of a test's time."""
    operation = SPEC["paths"][f"{PREFIX}{template}"]["get"]
    documented = {one["name"] for one in operation["parameters"] if one["in"] == "query"}
    assert set(params) <= documented, f"{template} does not take {set(params) - documented}"
    if template in UNDOCUMENTED or not with_body:
        return
    schema = JSON_SCHEMA["paths"][f"{PREFIX}{template}"]["get"]["responses"]["200"]["content"]["application/json"]
    validator = Draft202012Validator({"components": JSON_SCHEMA["components"], **schema["schema"]})
    problems = [f"{template}{error.json_path[1:]}: {error.message[:300]}" for error in validator.iter_errors(body)]
    assert not problems, "\n".join(problems[:5])


def _response(prepared: PreparedRequest, status: int, payload: Any, headers: dict[str, str] | None = None) -> Response:
    response = Response()
    response.status_code = status
    response.reason = HTTPStatus(status).phrase
    response._content = json.dumps(payload).encode()
    response.headers.update({"Content-Type": "application/json", **(headers or {})})
    response.encoding = "utf-8"
    response.url = prepared.url or ""
    response.request = prepared
    return response


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> FakeOptoscale:
    """The fake, for every `requests` session in the process. Sleeping is recorded, never done, and today is its."""
    fake = FakeOptoscale()
    monkeypatch.setattr(availability, "today", lambda: fake.today)
    monkeypatch.setattr(HTTPAdapter, "send", lambda self, request, **kwargs: fake.send(request))
    monkeypatch.setattr(time, "sleep", fake.slept.append)
    return fake


@pytest.fixture(autouse=True)
def dlt_writes_to_tmp_path(tmp_path, monkeypatch):
    """Each test's DuckDB file and dlt pipeline state land in its own `tmp_path`."""
    monkeypatch.setenv("DLT_LOCAL_DIR", str(tmp_path))
    monkeypatch.setenv("DLT_DATA_DIR", str(tmp_path / "dlt"))
    monkeypatch.setenv("RUNTIME__DLTHUB_TELEMETRY", "false")


@contextmanager
def dlt_project(run_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The `.dlt/` files in `run_dir` as dlt's only config: no other project, no `SOURCES__*` variables."""
    for name in [name for name in os.environ if name.startswith("SOURCES__")]:
        monkeypatch.delenv(name, raising=False)

    run_context = Container()[PluggableRunContext]
    original_run_dir = run_context.context.run_dir
    try:
        run_context.reload(str(run_dir))
        yield
    finally:
        run_context.reload(original_run_dir)


def source(**kwargs: Any) -> Any:
    """The source with test credentials, so no `.dlt/` or environment is consulted."""
    return optoscale_source(**{"api_user_id": USER_ID, "api_password": PASSWORD, **kwargs})


def make_pipeline(pipeline_name: str) -> Any:
    """A DuckDB pipeline in a throwaway dataset."""
    return dlt.pipeline(
        pipeline_name=pipeline_name, destination="duckdb", dataset_name=f"{pipeline_name}_data", dev_mode=True
    )


def run(pipeline: Any, source_: Any, *resources: str) -> Any:
    selected = source_.with_resources(*resources) if resources else source_
    load_info = pipeline.run(selected)
    load_info.raise_on_failed_jobs()
    return load_info


def query(pipeline: Any, sql: str) -> list[tuple]:
    with pipeline.sql_client() as client:
        result = client.execute_sql(sql)
        assert result is not None
        return result


def open_rows(pipeline: Any, table: str, *columns: str) -> list[tuple]:
    """The current version of every row."""
    return query(
        pipeline, f"SELECT {', '.join(columns)} FROM {table} WHERE _dlt_valid_to IS NULL ORDER BY {', '.join(columns)}"
    )
