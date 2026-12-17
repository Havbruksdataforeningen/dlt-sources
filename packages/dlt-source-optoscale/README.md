# dlt-source-optoscale

[![PyPI](https://img.shields.io/pypi/v/dlt-source-optoscale.svg)](https://pypi.org/project/dlt-source-optoscale/)

A [dlt](https://dlthub.com/) source for the [Optoscale External API](https://api.optoscale.no/external-api/docs): what Optoscale's cameras measure in your cages, into any dlt destination.

**Records land as the API returns them**, with nothing renamed. The only thing added is what the API leaves on the envelope or in the request: the id of the cage, the fish group or the site, and the option a record was asked with. Reshaping belongs in your transform layer, where you can change it without waiting for a release.

**Nothing is chosen for you.** Every table the API has is loaded, with every value of every option, and [you load less](#loading-less) by naming what you want.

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
import dlt
from dlt_source_optoscale import optoscale_source

pipeline = dlt.pipeline(pipeline_name="optoscale", destination="duckdb", dataset_name="optoscale_data")
pipeline.run(optoscale_source())
```

The first run loads everything there is. No start date is needed: the API says where each cage's data begins.

## What it loads

Every table but the first two is [SCD2](https://dlthub.com/docs/general-usage/merge-loading#scd2-strategy): Optoscale rewrites past values when a camera is moved or data is corrected, and a changed row then gets a new version beside the old one. **The current rows are the ones where `_dlt_valid_to` is null.** What identifies a row is the table's primary key, which the versions of a row share.

| Table | One row per | Read each run |
|---|---|---|
| `access_info` | key: what it may read. Replaced | whole |
| `available_data` | cage: the days it has data for, per kind of data. Replaced | whole |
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

Four things worth knowing before your first query:

- **A table read whole also notices what Optoscale takes away.** A day that is gone is closed. In the tables that re-read their latest days, a changed day gets a new version, but a day that is gone stays open, and a change older than the window is not seen.
- **A table with options has a row per value.** Lice counts come four times a day, once per count type and reporting type, and biomass and scene labels three times, once per daypart. Filter on them.
- **A cage row carries the `fish_group_id` that was in the cage**, and null on the days the group arrived or left. The fish-group tables follow the group across cages instead, and have no rows on those days.
- **`bioscopes` gets a version per camera in every run**, since it holds when the camera was last alive.

Left out: the `laksvel` and `welfare` routes, which Optoscale has deprecated for `health`, and routes that answer the same records as one above.

dlt infers the column types, so a timestamp lands as a timestamp and a date as text. The one thing the package decides is that a decimal number is a `double` also on the day it arrives as `8`. A nested value lands as JSON in one column. Set `source.max_table_nesting` to have dlt unpack it into columns and child tables, which roughly doubles both; the numbers in them are then typed by the first value dlt sees.

## Loading less

Leave out a table with dlt's own `with_resources`, and narrow an option by binding the values you want:

```python
source = optoscale_source()
source.resources["cage_lice_counts_daily"].bind(count_type="automatic")
source.resources["cage_scene_labels"].bind(daypart=["day", "night"])
wanted = [name for name in source.resources if name != "lice_counts_weekly" and not name.startswith("fish_group_")]
pipeline.run(source.with_resources(*wanted))
```

A value you stop asking for is no longer fetched, and the rows it loaded stay as they are.

What Optoscale's description of the API says can be calculated from something else:

- A lice count with `count_type` `estimated` is a rolling weighted average of the `automatic` counts, each of which carries its `fish_count`.
- `lice_counts_weekly` is a 7-day weighted average of the daily counts by the `reporting` method.
- Scene labels with `daypart` `all` are those of `day` and `night` added up.
- `fish_group_biomass_daily` has the fields of `fish_group_biomass_daily_estimates` and the cage the group was in, which the stays in `cage_fish_groups` say.
- A cage table's rows carry the `fish_group_id`, and a fish-group table follows the same measurements across cages.

## Configuring a resource

| Param | What to know |
|---|---|
| `initial_date` | On the source. The earliest day to look for data, `2015-01-01` when left out. |
| `from_date`, `to_date` | On the hourly tables and the weight distributions. A window to read instead of the latest days, both days included. What the pipeline has stored about the days it has read is neither used nor changed. See [`backfill.py`](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/examples/backfill.py). |
| `lookback_days` | On the same tables. How far before the last day it has read a run starts, 13 or 29 when left out: one request. |
| `count_type`, `reporting_type` | On the daily lice tables. `automatic` and `estimated`, `standard` and `reporting`: one value or a list, every value when left out. |
| `daypart` | On the biomass tables and the scene labels. `day`, `night` and `all`: one value or a list, every value when left out. |
| `request_max_attempts`, `request_max_retry_delay` | On the source. How a `429`, a `5xx` or no answer is retried. Optoscale says how long to wait, and the source waits that long, up to 15 minutes at a time. |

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

## Run time

A run that loads everything makes about 20 requests per cage with data and as many per fish group, and Optoscale limits requests per IP address. With many cages a run spends most of its time waiting, so give it an hour before you call it stuck.

## Compatibility

| `dlt-source-optoscale` | Optoscale External API |
|---|---|
| 0.1.x | 3.6.0 |

Built against the dated copy of the API's description in [`specs/`](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/specs/README.md), which also lists where that description is wrong or silent. **Not yet run against the live API.**

## Read next

- [**Specs**](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/specs/README.md), [**changelog**](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/CHANGELOG.md) and [**contributing**](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/CONTRIBUTING.md).

## License

[Apache-2.0](https://github.com/Havbruksdataforeningen/dlt-sources/blob/main/packages/dlt-source-optoscale/LICENSE). `specs/openapi.json` is Optoscale's own API documentation, included as the spec this package is built against. It is Optoscale's material, and the licence does not extend to it.
