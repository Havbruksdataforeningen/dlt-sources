# Specs

A dated copy of Optoscale's own description of its External API, the source of truth for this package.

| File | Source | Fetched | API version |
|---|---|---|---|
| `openapi.json` | <https://api.optoscale.no/external-api/docs-json> | 2026-12-17 | 3.6.0 |

Refresh it with `curl` against its URL and run the tests: they name a route that is new or gone, a number that has no column type, and a record the fake can no longer build. The changelog is in the document's own `info.description`. The same document is served as [a page](https://api.optoscale.no/external-api/docs) and as [YAML](https://api.optoscale.no/external-api/docs-yaml).

**Not yet run against the live API.** What follows is read out of the document.

## What decides what the source does

- **`available-data` is the index.** It names every cage and, with `include_fish_groups=true`, every fish group, with the days each has for every kind of data. There has been no route that lists fish groups since 3.5.0.
- **The past is rewritten** when a camera is moved or data is corrected. `biomass/daily-estimates/sync` announces it in `partial_replace`; no other route does.
- **`biomass/daily-estimates/sync` without `since` answers a cage's whole history**, in one response.
- **Widest window:** 365 days on the daily routes that state one, 14 on the hourly, 30 recommended for weight distributions. The daily lice, health and fish-group biomass routes state none, and the source asks for 365.
- **Rate limit:** `429` with `Retry-After` in seconds. Version 3.4.0 gave the limit as 100 requests per 15 minutes and IP address; 3.6.0 gives no number.
- **The arrival day and the transfer day of a fish group have no fish group.** Cage rows carry null in `fish_group_id` on them, and the fish-group routes leave them out.

## Where the document is wrong or silent

- `harvest_data` is declared as a list of `HarvestDayDto`. Its own example is a list of `HarvestDataDto`.
- `fish_groups` on a cage in `available-data` is declared as a list of lists. Its description is of one list.
- `GET /cages/{id}/fish-groups` and the fish-group `behavior` and `environment` have no response schema. The source takes the only list in the first, and `data` in the other two, as on the cage's routes. Anything else fails the run and names what the response held.

## To confirm live

- The three undocumented shapes, and the two contradictions above.
- Whether `available-data` answers from 2015 in one request.
- Whether a nightly recalculation moves `updated_at` on estimates whose values did not change. Under SCD2 that gives every day a new version.
- What `daypart=all` answers on the biomass estimates: both dayparts, or one value for the whole day.
- What `date` is on a weekly lice count, and whether the current week is included.
