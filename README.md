# goc-queue

> **Language**: English | [中文](README.zh.md)

[![CI](https://github.com/qizhanchan/goc-queue/actions/workflows/ci.yml/badge.svg)](https://github.com/qizhanchan/goc-queue/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A distributed message queue written in [goc](https://github.com/qizhanchan/goc). Its features follow Google Cloud Pub/Sub; its focus is a platform with **very many small tenants**, such as the shops of an e-commerce platform:

- **Micro queues**: every tenant has a queue of its own in every subscription. It appears with the first message and leaves no state behind once drained, so a million shops do not need a million topics.
- **Fairness**: deliveries go round the tenants, and each may hold only so much of the space for backlogs. The priority a publisher sets orders its own messages only. A tenant whose consumer is slow or failing affects nobody else.
- **Distributed**: tenants are spread over shards, each a raft group. The groups of a node share threads, logs and connections.

Also: ordering keys, delayed messages, retries with backoff, dead letters, deduplication, filters, seek and snapshots, push, streaming pull and exactly-once acknowledgement.

> **Status: experimental.** Fit for internal, replayable work and for trying out the fair scheduling. Not yet for messages whose loss would hurt (orders, payments). See the [known limitations](docs/design/architecture.md#known-limitations) and the [roadmap](docs/roadmap.md#11-next).

## Building

Needs [goc](https://github.com/qizhanchan/goc) 0.1.4 or later. On macOS 15 or later with Apple silicon:

```bash
brew trust --formula qizhanchan/tap/goc   # recent versions of Homebrew load only what you trust
brew tap qizhanchan/tap
brew install qizhanchan/tap/goc
```

For Linux x86-64, take the archive from goc's [releases page](https://github.com/qizhanchan/goc/releases); it needs LLVM 22. Then:

```bash
git clone https://github.com/qizhanchan/goc-queue && cd goc-queue
scripts/build.sh                 # bin/gqd (server), bin/gqctl (admin), bin/gqbench (load)
```

The scripts run the `goc` on your `PATH`, or `../goc/bin/goc`; set `GOC` to use another.

## Quick start

One node, listening on 127.0.0.1:8080:

```bash
bin/gqd -dir data
```

```bash
bin/gqctl topic orders
bin/gqctl sub billing orders '{"maxAttempts":5}'
bin/gqctl publish orders shop-1 'order paid'
bin/gqctl pull billing
bin/gqctl backlog billing
```

The same over HTTP:

```bash
curl -X POST http://127.0.0.1:8080/v1/topics/orders/publish \
  -d '{"messages":[{"tenant":"shop-1","text":"order paid"}]}'
curl -X POST http://127.0.0.1:8080/v1/subscriptions/billing/pull -d '{"max":10,"waitMs":1000}'
```

### A cluster of three

`-peers` must be the same on every node. All on one machine, for a try:

```bash
P=n1=127.0.0.1:9081,n2=127.0.0.1:9082,n3=127.0.0.1:9083
bin/gqd -id n1 -dir d1 -http 127.0.0.1:8081 -rpc 127.0.0.1:9081 -peers $P -bootstrap &
bin/gqd -id n2 -dir d2 -http 127.0.0.1:8082 -rpc 127.0.0.1:9082 -peers $P -bootstrap &
bin/gqd -id n3 -dir d3 -http 127.0.0.1:8083 -rpc 127.0.0.1:9083 -peers $P -bootstrap &
```

Clients may talk to any node.

- `-bootstrap` is for the **very first** start of a new cluster. Leave it out afterwards.
- To add a node, start it with `-join <rpc address of any node>`.
- To take one away, run `gqctl drain n1`, wait until it has no shards left, then `gqctl rm-node n1`.
- A node that lost its data is refused under its old id. Join it under a new id, then remove the old one.
- Do not stop another node before `gqctl cluster` shows every group as SETTLED: a group could lose its majority.

## Security

Secrets come only from the environment:

| Variable | For |
|---|---|
| `GQ_API_TOKEN` | clients: publish, consume, inspect |
| `GQ_ADMIN_TOKEN` | configuration, purge, seek; the API token when unset |
| `GQ_CLUSTER_TOKEN` | the connections between nodes |
| `GQ_PUSH_KEY` | signing push requests |

`gqd` refuses to listen beyond loopback without tokens, unless given `-allow-anonymous`. HTTP and the connections between nodes are **not encrypted**: put them behind a TLS proxy or on a private network. To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Documentation

- [HTTP API](docs/api.md)
- [Architecture](docs/design/architecture.md): design, invariants, known limitations
- [Roadmap](docs/roadmap.md): research, milestones, measurements, what comes next
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)

## License

MIT, see [LICENSE](LICENSE).
