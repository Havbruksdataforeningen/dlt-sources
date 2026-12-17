# Optoscale

Optoscale makes camera systems that measure farmed fish in the pen, and its External API reports what the cameras see. This package is true to that API: the terms below are Optoscale's, and we keep their meaning even where a member company uses a different word internally.

Shared repository terms are in [GLOSSARY-MAP.md](../../GLOSSARY-MAP.md).

## Language

### Places and things

**Cage**:
One production unit, with a numeric id of Optoscale's own. `external_id` is the customer's id for it, when one is set in Optoscale's portal.
_Avoid_: pen, unit, merd

**Location**:
One site, which holds cages. `aquaculture_site_id` is the official locality number.
_Avoid_: site (except in prose), locality

**Bioscope**:
Optoscale's camera. It can be moved between cages, and its `deployment_history` says where it has been.
_Avoid_: camera (in code), sensor

**Fish group**:
A population of fish followed across cages. It belongs to a cage for a **stay**.
_Avoid_: population, batch, generation

**Stay**:
The period a fish group is in one cage, `from_date` to `to_date`. The day it arrives and the day it leaves belong to no fish group in the data.

### Measurements

**Estimate**:
A daily biomass value calculated from the 20 days that end on that day (`weight_estimated`), beside the day's own measurement (`weight`). One row of the `biomass_daily_estimates` tables.
_Avoid_: forecast, measurement

**Daypart**:
`day`, `night` or `all`. Optoscale advises `day`: at night one fish that circles the camera can be counted many times.

**Count type**, **reporting type**:
The two choices behind a lice count. `automatic` is one day's count and `estimated` a rolling average over several; `standard` is the scientific method and `reporting` the farmer's. A daily count exists in all four combinations.

**Laksvel**:
The Norwegian standard for scoring the welfare of salmon, 0 to 3 per indicator. On a `health` row as the share of fish at each score.

**Scene label**:
What an image was judged to show (`optimal`, `far_away`, `blocked`, ...). It says how good a day's measurements can be.

### Requests

**Module**:
One kind of data in `available-data`, licensed per cage.
_Avoid_: product, feature

**Whole series**, **windowed series**:
This package's words. A whole series is read from its first day in every run; a windowed one re-reads its latest days.
