# Source Guidelines

Every package is a neutral, reusable dlt source. What can be checked is checked — ruff's logging and print rules, and `tests/test_package_conventions.py` for logging configuration and runtime dependencies. This is the rest.

- **True to the API.** A source's only opinions are mechanics: auth, pagination, envelope unwrapping, incremental cursors, and overridable key and disposition defaults. Resources are named after their endpoints, and data lands as the API returns it; filtering, fan-out and transforms belong to the consumer.
- **A runtime dependency needs a reason.** A consumer inherits every one and has to resolve it against their own environment. Destination, orchestration, secrets and log routing are the consumer's choices, shown in the package's `examples/`.
- **Log only what dlt cannot know** — skipped items, source-side retries, cursor decisions. dlt already logs requests, throughput and outcomes. On failure, raise. A package with no such events has no logger.
