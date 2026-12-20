# dlt-source-optoscale

[![PyPI](https://img.shields.io/pypi/v/dlt-source-optoscale.svg)](https://pypi.org/project/dlt-source-optoscale/)

A [dlt](https://dlthub.com/) source for the [Optoscale External API](https://api.optoscale.no/external-api/docs): what Optoscale's cameras measure in your cages, into any dlt destination.

**Records land as the API returns them**, with nothing renamed. The only thing added is what the API leaves on the envelope or in the request: the id of the cage, the fish group or the site, and the option a record was asked with. Reshaping belongs in your transform layer, where you can change it without waiting for a release.

**Every table the API has is here, and you choose.** `optoscale_source()` on its own loads them all, with the API's own defaults. The script below is the one to copy: it leaves out what can be calculated from the rest, and says why.

The package handles the login, the rate limit, the window each route answers, and which cages and fish groups have data for which days. It depends on dlt alone, and only ever reads.

## How to start

You need an API user ID, which is a number, and a password. Both come from Optoscale, who also call the password an access key.

```bash
uv add dlt-source-optoscale "dlt[duckdb]"   # any dlt destination works; DuckDB is the one below
```

`.dlt/secrets.toml`, beside your script:

```toml
[sources.optoscale]
api_user_id = "12345"
api_password = "your-api-password-here"
```

Then one script, [`daily_load.py`](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/examples/daily_load.py), on a timer:

```python
"""Load what Optoscale measures in your cages into a local DuckDB file, today and every day after."""

import dlt

from dlt_source_optoscale import optoscale_source

# Left out, because the numbers can be calculated from tables that are loaded. Delete a line to load it after all.
LEFT_OUT = {
    "cage_behavior_daily",  # the average of a day in cage_behavior_hourly
    "cage_environment_daily",  # the average of a day in cage_environment_hourly
    "fish_group_behavior_daily",  # the same, from fish_group_behavior_hourly
    "fish_group_environment_daily",  # the same, from fish_group_environment_hourly
    "fish_group_biomass_daily",  # its figures are in fish_group_biomass_daily_estimates too
    "lice_counts_weekly",  # the average of seven days of lice counts, weighted
}

source = optoscale_source()
for name in LEFT_OUT:
    source.resources[name].selected = False
# Each day's own lice count. The API's default is a rolling average, which can be calculated from these.
source.resources["cage_lice_counts_daily"].bind(count_type="automatic")
source.resources["fish_group_lice_counts_daily"].bind(count_type="automatic")

# The first run reads all history, and every later run brings it up to date. Any dlt destination works.
pipeline = dlt.pipeline(pipeline_name="optoscale", destination="duckdb", dataset_name="optoscale_data")
print(pipeline.run(source))
```

The first run loads everything there is. No start date is needed: the API says where each cage's data begins., and the pipeline remembers it.

## The API's limits

The source works around each of them, so a script of yours never has to. They decide how many requests a run takes.

| The API | The source |
|---|---|
| **Says which days a cage has data for only 31 days at a time.** `available-data` refuses a longer range, which its description does not say. | Asks about the latest 31 days in every run and remembers the answers. A first run asks about every 31 days back to `initial_date`: some 140 requests back to 2015. |
| Answers the hourly tables 14 days at a time, weight distributions 30 and the daily tables 365. | Splits a period of any length into the requests it takes, also in a [backfill](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/examples/backfill.py). |
| Limits requests per IP address, and says how long to wait. | Waits that long and asks again, up to 15 minutes at a time. |

To shorten a first run, set `initial_date` to a day before your first camera went in: back to the start of last year takes 12 to 24 requests.

After the first, a run that loads every table makes about 12 requests per cage with data and 10 per fish group, and one to ask which days there are. A run that meets a cage or fish group for the first time asks about every 31 days again. With many cages a run spends most of its time waiting, so give it an hour before you call it stuck.

## What it loads

Every table but the first two is [SCD2](https://dlthub.com/docs/general-usage/merge-loading#scd2-strategy): Optoscale rewrites past values when a camera is moved or data is corrected, and a changed row then gets a new version beside the old one. **The current rows are the ones where `_dlt_valid_to` is null.** What identifies a row is the table's primary key, which the versions of a row share.

| Table | One row per | Read each run |
|---|---|---|
| `access_info` | key: what it may read. Replaced | whole |
| `available_data` | cage: the days it has data for in the latest 31 days, per kind of data, beside its site, whose `name` is `location_name` here. Replaced | whole |
| `cages` | cage | whole |
| `locations` | site | whole |
| `bioscopes` | camera, with where it has been | whole |
| `cage_fish_groups` | stay of a fish group in a cage | whole |
| `cage_biomass_daily_estimates`, `fish_group_biomass_daily_estimates` | day and daypart: weight, growth, condition factor | whole |
| `fish_group_biomass_daily` | cage, day and daypart: condition factor, variation, temperature, depth | whole |
| `cage_lice_counts_daily`, `fish_group_lice_counts_daily` | day, count type and reporting type | whole |
| `lice_counts_weekly` | cage and week | whole |
| `cage_health`, `fish_group_health` | day: wounds and Laksvel scores | whole |
| `cage_scene_labels`, `fish_group_scene_labels` | day and daypart: what the images showed | whole |
| `cage_behavior_daily`, `fish_group_behavior_daily` | day: swim speed, respiration, tilt | whole |
| `cage_environment_daily`, `fish_group_environment_daily` | day: temperature, depth, salinity, oxygen | whole |
| `cage_behavior_hourly`, `fish_group_behavior_hourly` | hour | last 14 days |
| `cage_environment_hourly`, `fish_group_environment_hourly` | hour | last 14 days |
| `cage_weight_distributions`, `fish_group_weight_distributions` | day: the histogram and its statistics | last 30 days |
| `harvest_reports` | harvest report | whole |
| `smolt_reports` | smolt report | whole |

Worth knowing before your first query:

- **A cage, a site or a camera that Optoscale stops listing keeps its last version**, still open, and a changed one gets a new version. Is Optoscale's list your authority on what exists? Set `close_unlisted`, and the one no longer listed is closed.
- **A measurement table read whole also notices what Optoscale takes away.** A day that is gone is closed. In the tables that re-read their latest days, a changed day gets a new version, but a day that is gone stays open, and a change older than the window is not seen.
- **Which days a cage or fish group has data for is asked about the latest 31 days, and remembered.** A run reads the cages and fish groups its answers name, from the first day remembered. One they no longer name, as a cage the key has lost or a fish group that left its cage more than 31 days ago, is no longer read, and its rows stay as they are. Not seen: days that appear more than 31 days back for a cage or fish group the pipeline already knows, as when a licence is extended backwards. Move `initial_date` a day earlier, and the next run asks about every day again.
- **Biomass, lice and scene labels come in variants, and you get the API's own default**: biomass by day, scene labels for day and night together, and lice as Optoscale's rolling average by the farmers' method. [Ask for more](#loading-less-or-more) and a day has a row per variant, so filter on it.
- **A cage row carries the `fish_group_id` that was in the cage**, and null on the days the group arrived or left. The fish-group tables follow the group across cages instead, and have no rows on those days.
- **`bioscopes` gets a version per camera in every run**, since it holds when the camera was last alive.

Left out: the `laksvel` and `welfare` routes, which Optoscale has deprecated for `health`, and routes that answer the same records as one above.

dlt infers the column types, so a timestamp lands as a timestamp and a date as text. The one thing the package decides is that a decimal number is a `double` also on the day it arrives as `8`. A nested value lands as JSON in one column. Set `source.max_table_nesting` to have dlt unpack it into columns and child tables, which roughly doubles both; the numbers in them are then typed by the first value dlt sees.

## Loading less, or more

The script above leaves tables out by deselecting them. Biomass, lice and scene labels also come in variants, which you choose by binding one value or several:

```python
source.resources["cage_lice_counts_daily"].bind(count_type="automatic", reporting_type=["standard", "reporting"])
source.resources["cage_scene_labels"].bind(daypart=["day", "night"])
```

These tables are read whole in every run, so a value you add later comes with all its history. One you stop asking for is no longer fetched, and the rows it loaded stay as they are.

To try the source on a little data, set `initial_date` a month back, or name a few tables in `with_resources`. dlt's `add_limit` does not shorten a run here: most tables are transformers of the one `available-data` answer, and dlt limits resources, not transformers.

What Optoscale's description of the API says can be calculated from something else:

- A lice count with `count_type` `estimated` is a rolling weighted average of the `automatic` counts, each of which carries its `fish_count`.
- Daily behaviour and environment are the same measurements as the hourly, aggregated per day. An hourly row does not say how many measurements are behind it, so your average can differ a little. The daily tables are read whole, and the hourly only re-read their last 14 days.
- `lice_counts_weekly` is a 7-day weighted average of the daily counts by the `reporting` method.
- Scene labels with `daypart` `all` are those of `day` and `night` added up.
- `fish_group_biomass_daily` has the fields of `fish_group_biomass_daily_estimates` and the cage the group was in, which the stays in `cage_fish_groups` say.
- A cage table's rows carry the `fish_group_id`, and a fish-group table follows the same measurements across cages.

## Configuring a resource

| Param | What to know |
|---|---|
| `initial_date` | On the source. The earliest day to look for data, `2015-01-01` when left out. Moved earlier, the next run asks about every day again. Moved later, it changes nothing for what the pipeline already knows. |
| `from_date`, `to_date` | On the hourly tables and the weight distributions. A period to read instead of the latest days, both days included and of any length. What the pipeline has stored about the days it has read is neither used nor changed. See [`backfill.py`](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/examples/backfill.py). |
| `lookback_days` | On the same tables. How far before the last day it has read a run starts. 12 or 28 when left out, which makes a daily run one request. |
| `count_type`, `reporting_type` | On the daily lice tables. `automatic` or `estimated`, and `standard` or `reporting`: one value or a list. `estimated` and `reporting` when left out. |
| `daypart` | On the biomass tables and the scene labels. `day`, `night` or `all`: one value or a list. `day` for biomass and `all` for scene labels when left out. |
| `close_unlisted` | On the source, `false` when left out. `true` closes what Optoscale no longer lists, as under [What it loads](#what-it-loads). A run that lists none at all closes nothing. |
| `request_max_attempts`, `request_max_retry_delay` | On the source. How many times a `429`, a `5xx` or no answer is tried, and the longest wait between two tries in seconds: 8 and 900 when left out. |

Prefer one JSON column per record to a column per field? Each table says which columns are its key, so a map in your pipeline does it for all of them:

```python
def key_and_record(key):
    return lambda row: {**{name: row[name] for name in key}, "payload": row}


source = optoscale_source()
for table in source.resources.values():
    columns = table.compute_table_schema()["columns"]
    key = [name for name, column in columns.items() if column.get("primary_key") or column.get("merge_key")]
    table.add_map(key_and_record(key))
    table.apply_hints(columns={"payload": {"data_type": "json"}})
```

## Scheduling and monitoring

Each of these is a whole script that does one thing, and leaves the rest as in the script at the top.

### As a Prefect flow

After `pip install prefect`, this stays running and starts a load every day at 06:00 UTC. A load that fails is a failed flow run.

```python
import dlt
from prefect import flow

from dlt_source_optoscale import optoscale_source


@flow(log_prints=True)
def optoscale_load() -> None:
    pipeline = dlt.pipeline(pipeline_name="optoscale", destination="duckdb", dataset_name="optoscale_data")
    print(pipeline.run(optoscale_source()))


if __name__ == "__main__":
    optoscale_load.serve(name="daily", cron="0 6 * * *")
```

### Logs in Azure Application Insights

After `pip install azure-monitor-opentelemetry`, and with your resource's connection string in `APPLICATIONINSIGHTS_CONNECTION_STRING`. A finished run lands in `traces`, with the rows of each table as custom dimensions to query and alert on. A failed one lands in `exceptions`, with its traceback.

```python
import logging

import dlt
from azure.monitor.opentelemetry import configure_azure_monitor

from dlt_source_optoscale import optoscale_source

configure_azure_monitor(logger_name="optoscale")  # what this logger gets from here on is sent
log = logging.getLogger("optoscale")
log.setLevel(logging.INFO)

pipeline = dlt.pipeline(pipeline_name="optoscale", destination="duckdb", dataset_name="optoscale_data")
try:
    pipeline.run(optoscale_source())
except Exception:
    log.exception("Optoscale load failed")
    raise
log.info("Optoscale load finished", extra=pipeline.last_trace.last_normalize_info.row_counts)
```

## Compatibility

| `dlt-source-optoscale` | Optoscale External API |
|---|---|
| 0.1.x | 3.6.0 |

The two numbers are unrelated: the package version is ordinary [SemVer](https://semver.org/). Built against that API version's dated description in [`specs/`](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/specs/README.md), which also lists where the live API differs from it, and run live against it, last on 2026-12-20. A later backwards-compatible API version should work, but run the suite first.

Needs dlt 1.30 or later, the version the tests run on.

## Read next

- [**Specs**](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/specs/README.md), [**changelog**](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/CHANGELOG.md) and [**contributing**](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/CONTRIBUTING.md).

## License

[Apache-2.0](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/LICENSE). `specs/openapi.json` is Optoscale's own API documentation, included as the spec this package is built against. It is Optoscale's material, and the licence does not extend to it.
