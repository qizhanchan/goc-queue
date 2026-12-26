# Changelog

> **Language**: English | [中文](CHANGELOG.zh.md)

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). Before 1.0, any version may change the data format and the API; it is said here when one does.

## [Unreleased]

Everything so far: no version has been tagged yet.

### Added

- Topics, subscriptions, publish, pull, streaming pull, push, ack, nack and deadline extension over HTTP/JSON.
- A micro queue per tenant and subscription, with fair scheduling within and across shards.
- Weights, rates, limits, pausing and splitting per tenant.
- Ordering keys, delays, priorities, backoff, dead letters, deduplication, filters, seek and snapshots, exactly-once acknowledgement.
- Clusters on multi-raft: joining, draining and removing nodes, rolling restarts.
- Prometheus metrics, the `gqctl` admin tool and the `gqbench` load generator.

### Changed

- The data format is version 2. Directories made by builds before 2026-12-26 with `gqd` 0.1.0 cannot be opened.
- A cluster of several nodes is founded with `-bootstrap`.
