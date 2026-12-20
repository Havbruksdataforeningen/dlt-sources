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
