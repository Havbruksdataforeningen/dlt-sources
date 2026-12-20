"""Read a period of the hourly tables again, however long it is."""

import dlt

from dlt_source_optoscale import optoscale_source

HOURLY = [
    "cage_behavior_hourly",
    "cage_environment_hourly",
    "fish_group_behavior_hourly",
    "fish_group_environment_hourly",
]
FROM_DATE, TO_DATE = "2026-01-01", "2026-06-30"  # both days are included

# The period can be as long as you like: the API answers an hourly table 14 days at a time, and the source asks
# as many times as the period takes. Only the hourly tables and the weight distributions take a period. Every
# other table is read in full in every run.
source = optoscale_source()
for name in HOURLY:
    source.resources[name].bind(from_date=FROM_DATE, to_date=TO_DATE)

# The daily load's pipeline, so the rows land in its tables and it already knows which days each cage has data
# for. What it has stored about the days it has read is left as it is.
pipeline = dlt.pipeline(pipeline_name="optoscale", destination="duckdb", dataset_name="optoscale_data")

print(pipeline.run(source.with_resources(*HOURLY)))
