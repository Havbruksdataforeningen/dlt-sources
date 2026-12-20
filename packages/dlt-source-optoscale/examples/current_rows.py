"""Query what the daily load has loaded: the rows as they are now, and as they were on a day."""

import dlt

pipeline = dlt.pipeline(pipeline_name="optoscale", destination="duckdb", dataset_name="optoscale_data")

# Optoscale corrects past values, and a corrected row gets a new version beside the old one. A version says
# from when it held and until when, and the one that holds now has no end.
NOW = "SELECT * FROM cage_health WHERE _dlt_valid_to IS NULL"
ON_A_DAY = """
    SELECT * FROM cage_health
    WHERE _dlt_valid_from <= '2026-12-01' AND (_dlt_valid_to IS NULL OR _dlt_valid_to > '2026-12-01')
"""

dataset = pipeline.dataset()
now, on_a_day = dataset(NOW).fetchall(), dataset(ON_A_DAY).fetchall()
print(f"{len(now)} rows now, {len(on_a_day)} as 1 December began")
