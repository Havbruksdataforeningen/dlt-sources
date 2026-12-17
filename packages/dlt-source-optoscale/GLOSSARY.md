# Optoscale

Optoscale makes camera systems that measure farmed fish in the pen, and its External API reports what the cameras see. This package is true to that API: the terms below are Optoscale's, and we keep their meaning even where a member company uses a different word internally.

Shared repository terms are in [GLOSSARY-MAP.md](../../GLOSSARY-MAP.md).

## Language

**Cage**:
One production unit, with a numeric id of Optoscale's own. `external_id` is the customer's id for it, when one is set in Optoscale's portal.
_Avoid_: pen, unit, merd

**Location**:
One site, which holds cages. `aquaculture_site_id` is the official locality number.
_Avoid_: locality

**Bioscope**:
Optoscale's camera. It can be moved between cages, and its `deployment_history` says where it has been.
_Avoid_: sensor

**Fish group**:
A population of fish followed across cages. Its time in one cage is a **stay**, `from_date` to `to_date`.
_Avoid_: population, batch, generation

**Estimate**:
A daily biomass value calculated from the 20 days that end on that day (`weight_estimated`), beside the day's own measurement (`weight`).
_Avoid_: forecast

**Daypart**:
`day`, `night` or `all`. Optoscale advises `day`: at night one fish that circles the camera can be counted many times.

**Count type**, **reporting type**:
The two choices behind a lice count. `automatic` is one day's count, and `estimated` a rolling average over several, which this package leaves out. `standard` is the scientific method and `reporting` the farmer's.

**Laksvel**:
The Norwegian standard for scoring the welfare of salmon, 0 to 3 per indicator. On a `health` row as the share of fish at each score.
