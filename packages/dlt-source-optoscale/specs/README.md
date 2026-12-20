# Specs

A dated copy of Optoscale's own description of its External API, the source of truth for this package.

| File | Source | Fetched | API version |
|---|---|---|---|
| `openapi.json` | <https://api.optoscale.no/external-api/docs-json> | 2026-12-17 | 3.6.0 |

Refresh it with `curl` against its URL and run the tests: they name a route that is new or gone, a number that is placed neither as a decimal nor as a whole number, and a record the fake can no longer build. The changelog is in the document's own `info.description`. The same document is served as [a page](https://api.optoscale.no/external-api/docs) and as [YAML](https://api.optoscale.no/external-api/docs-yaml).

Run against the live API on 2026-12-20, every table. What follows is read out of the document, and what the live run showed is marked so.

## What decides what the source does

- **`available-data` is the index.** It names every cage and, with `include_fish_groups=true`, every fish group whose stay overlaps the range asked for, with the days each has for every kind of data. There has been no route that lists fish groups since 3.5.0.
- **It answers 31 days at a time**, and only the days inside them. So a run asks for the latest 31, ending today in UTC, and adds them to the first and last day the source state holds per cage, fish group and kind of data. The 31 days before, and so on back to `initial_date`, are asked for on a first run, after `initial_date` is moved earlier, and when the latest days name a site, a cage or a fish group for the first time. Days that appear further back for one already known are not seen.
- **The past is rewritten** when a camera is moved or data is corrected. `biomass/daily-estimates/sync` announces it in `partial_replace`; no other route does.
- **`biomass/daily-estimates/sync` without `since` answers a cage's whole history**, in one response.
- **Widest window:** 365 days on the daily routes that state one, 14 on the hourly, 30 recommended for weight distributions. The daily lice, health and fish-group biomass routes state none, and the source asks for 365.
- **Rate limit:** `429` with `Retry-After` in seconds. Version 3.4.0 gave the limit as 100 requests per 15 minutes and IP address; 3.6.0 gives no number.
- **The options start at the API's own defaults.** Each value of `count_type`, `reporting_type` and `daypart` asked for is a request of its own, and a record is marked with what it was asked with, in a column named as the option. A table is merged on those columns, so that asking for less later closes nothing.
- **The arrival day and the transfer day of a fish group have no fish group.** Cage rows carry null in `fish_group_id` on them, and the fish-group routes leave them out.

## Where the document is wrong or silent

- `available-data` refuses a range of more than 31 days, both days counted: `400` with "Date range exceeds maximum of 31 days". The document states no limit. Seen live on 2026-12-18.
- `GET /cages` and `GET /locations` list each record as their own routes answer it, with `cage_id` and `location_id`, not `CageDto` and `LocationDto` with `id`. Seen live on 2026-12-18, so the source asks only the lists.
- A weekly lice count, `DailyLiceDataDto` like a daily one, has `date` null, where the document makes it required. The source identifies it by `week`. Seen live on 2026-12-19.
- `harvest_data` is declared as a list of `HarvestDayDto`. Its own example is a list of `HarvestDataDto`.
- `fish_groups` on a cage in `available-data` is declared as a list of lists. Its description is of one list, and live it is one list.
- `GET /cages/{id}/fish-groups` and the fish-group `behavior` and `environment` have no response schema. The first answers `cage_id` and `fish_groups`, a list of stays, and the other two `data`, as on the cage's routes. Seen live on 2026-12-20.

## Seen live

- The fish-group tables are not copies of the cage tables. Behaviour and environment per fish group can cover other days than the cage's, so both are worth loading.
- `fish_group_biomass_daily` carries no weight or growth figures; the fields it fills are in `fish_group_biomass_daily_estimates` too, beside the cage.

## To confirm live

- The contradiction above about `harvest_data`, not yet seen live.
- Whether a nightly recalculation moves `updated_at` on estimates whose values did not change. Under SCD2 that gives every day a new version.
- What `daypart=all` answers on the biomass routes: one value for the whole day, or the records of both dayparts. And whether a record's own `daypart`, `count_type` and `reporting_type` are always what was asked for: the source writes what was asked for.
- Whether a weekly lice count of the current week is included.
- Whether the fish group's `biomass/daily` and `biomass/daily-estimates` agree on the fields they share.
- Whether `GET /cages/{id}/fish-groups` says anything about a stay that `available-data` does not.
- Whether daily behaviour and environment can be calculated from the hourly ones, which carry no sample count.
