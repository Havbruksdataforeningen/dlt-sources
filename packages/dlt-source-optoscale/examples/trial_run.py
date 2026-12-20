"""Try the source on a little data: the latest month of three tables, in a minute or so."""

from datetime import UTC, datetime, timedelta

import dlt

from dlt_source_optoscale import optoscale_source

# A first run asks which days have data back to `initial_date`: one request for a month, 140 back to 2015.
a_month_ago = (datetime.now(UTC) - timedelta(days=30)).date().isoformat()
source = optoscale_source(initial_date=a_month_ago).with_resources("cages", "cage_health", "cage_lice_counts_daily")

# A pipeline and a file of its own, so the daily load starts from nothing.
pipeline = dlt.pipeline(pipeline_name="optoscale_trial", destination="duckdb", dataset_name="optoscale_data")
print(pipeline.run(source))
