# Changelog

All notable changes to `dlt-source-optoscale`, written for people using the package. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); how to write an entry is in [`docs/release.md`](../../docs/release.md).

## [Unreleased]

## [0.1.0] - 2026-12-21

### Added

- Initial release: a dlt source for the Optoscale External API v3, with a table for every kind of data the API serves per cage and per fish group: biomass estimates, weight distributions, lice, health, behaviour, environment and scene labels, with harvest and smolt reports and the registers of cages, sites, cameras and fish-group stays. The API's options start at its own defaults, and a resource takes the values you want instead as arguments. What each table holds is in the [README](README.md#the-tables).
- Every table but `access_info` and `available_data` keeps its history (SCD2): Optoscale rewrites past values when a camera is moved or data is corrected, and a rewritten row gets a new version.
- [Compatibility](README.md#compatibility) records which API version the package is built against. This release targets 3.6.0.
- The package ships a PEP 561 `py.typed` marker, so your type checker reads its annotations instead of treating it as untyped.
- Released under [Apache-2.0](LICENSE).
