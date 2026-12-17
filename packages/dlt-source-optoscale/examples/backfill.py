"""Re-read one window of the hourly tables, leaving what the daily load has stored about its days untouched."""

import dlt

from dlt_source_optoscale import optoscale_source

HOURLY = [
    "cage_behavior_hourly",
    "cage_environment_hourly",
    "fish_group_behavior_hourly",
    "fish_group_environment_hourly",
]

# Both days are included. Only the hourly tables and the weight distributions take a window: every other
# table is read in full in every run.
source = optoscale_source()
for name in HOURLY:
    source.resources[name].bind(from_date="2026-11-01", to_date="2026-11-30")

pipeline = dlt.pipeline(pipeline_name="optoscale_backfill", destination="duckdb", dataset_name="optoscale_data")

print(pipeline.run(source.with_resources(*HOURLY)))
