"""Load everything the key reads into a local DuckDB file, today and every day after."""

import dlt

from dlt_source_optoscale import optoscale_source

# Bind nothing: every cage and fish group is read from its first day with data. A run that finds a value
# changed adds a version of that row and closes the old one.
pipeline = dlt.pipeline(pipeline_name="optoscale", destination="duckdb", dataset_name="optoscale_data")

print(pipeline.run(optoscale_source()))
