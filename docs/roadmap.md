# Roadmap

> **Language**: English | [中文](roadmap.zh.md)

As of 2026-12-26. **Milestones M0 to M6 are done**; section 8 has the measurements, section 9 what turned out differently, section 11 what comes next.

goc-queue is a distributed message queue in goc with the features of Google Cloud Pub/Sub. Its focus is an e-commerce platform with **very many small shops**: **micro queues** and **fairness between tenants**.

## 1. The problem

The background work of such a platform (order events, stock updates, webhooks to partners, closing unpaid orders, exporting reports) has a few traits:

- **Many queues, each small.** Hundreds of thousands to millions of shops; with a queue per shop and event type, almost all are idle.
- **Extremely uneven load.** During a sale one big shop can cause most of it.
- **Isolation matters.** One message of a small shop must not wait behind hundreds of thousands of a big one, and a shop whose endpoint is down must not hold up the consumers.
- **Order matters on a smaller scale.** Fairness is between shops; order is usually needed only within one purchase order.

What exists does not fit well. Kafka is consumed by partition, so a big shop blocks the small ones in its partition. A topic or queue per shop costs too much in metadata and resources.

## 2. Research

### 2.1 Features of Pub/Sub

| Feature | In Pub/Sub | Here |
|---|---|---|
| Topics fan out to subscriptions | Each has its own progress | M1 |
| Pull, ack, nack, extending the deadline | StreamingPull or single pulls | M1 (long polling) |
| Flow control | By number and bytes of unacknowledged messages | M1 |
| Ordering keys | Ordered within a key; 1 MBps of publishing per key | M3 |
| Retries with backoff, dead-letter topic | With ordering on, forwarding dead letters is best effort | M3, dead letters by tenant |
| Exactly-once | Pull subscriptions only | M6 |
| Filters, seek, snapshots, retention | Filters per subscription; replay by time or snapshot | M6 |
| Push | HTTP callbacks | M6 |
| Schemas, export to BigQuery | — | No |
| **Fairness, weights and quotas per tenant** | Not found | **M2, the point of this project** |
| **Delayed messages** | Not found | M3 (closing unpaid orders needs them) |

"Not found" means that this research did not come across it, not that Pub/Sub is confirmed to lack it.

### 2.2 Related systems

- **[Amazon SQS fair queues](https://docs.aws.amazon.com/en_gb/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-fair-queues.html)** name the tenant in `MessageGroupId`, recognise noisy ones by their share of the messages in flight, and deliver the others' first. Nothing is throttled or dropped, and consumers need no change.
- **[Temporal Priority & Fairness](https://docs.temporal.io/develop/task-queue-priority-fairness)** has fairness keys, weights and priorities. Its documentation says that proportions are not exact and that it does not limit concurrency.
- **[QuiCK (Apple CloudKit, SIGMOD 2021)](https://rmarcus.info/dbscholar/papers/6256)** keeps a logical queue per user on FoundationDB, tens of billions of them. It shows that a micro queue should be a structure in an index, not a physical queue.
- **[Shuffle sharding](https://grafana.com/docs/loki/latest/operations/shuffle-sharding/)** gives each tenant a small group of consumers, which limits how far a bad one reaches.
- **[Kafka share groups (KIP-932)](https://www.confluent.io/blog/kafka-queue-semantics-share-consumer-ga/)** acknowledge single messages and free consumers from the number of partitions. They add queue semantics, not fairness between tenants.
- **Deficit round robin** goes round the tenants and handles messages of different sizes. With many tenants a round is long and latency grows with their number, so tenants that just became active need a fast lane.

## 3. Design

The current design is described in [architecture.md](design/architecture.md). The main decisions:

- **Two keys.** The tenant (a shop) is the unit of fairness, quotas, pausing and statistics. The ordering key (a purchase order) is the unit of order within a tenant and may be left out. Consumers only know the subscription; the broker decides whose message is next.
- **A micro queue is an entry in an index**, with no thread, file or raft group of its own. Messages go to segment files shared by the shard. The target is at most 200 bytes per queue, not counting its messages.
- **Fair scheduling in O(1)**: weighted deficit round robin, a fast lane for tenants that just became active, a limit relative to the deliveries in flight, and pausing, rates and quotas per tenant. Shards are weighted by the tenants waiting in them.
- **A fixed number of shards**, each a raft group with 3 replicas, plus a meta group. Publishes and acks go through raft; leases and scheduler state are only in the leader's memory.
- **One multi-raft driver**: a few worker threads each run many groups on the pure `raft.Core` of [goc-raft](https://github.com/qizhanchan/goc-raft), share a log and its fsyncs, and send messages in batches over one connection per node.
- **HTTP/JSON only.** goc's standard library has no gRPC.

## 4. Milestones

| Milestone | Content | Accepted when |
|---|---|---|
| **M0** Skeleton | Module, design, trial of multi-raft on a shared log | It builds and tests run |
| **M1** One node | Segments and index; topics, subscriptions, publish, pull, ack, nack, extend; leases; flow control; recovery; HTTP | No confirmed message is lost by `kill -9` |
| **M2** Micro queues and fairness | Tenants, the scheduler, a simulator with virtual time, `gqbench` | See section 5 |
| **M3** Commerce | Ordering keys, delays, backoff, dead letters per tenant, deduplication, priorities | A retry does not block the tenant's other ordering keys |
| **M4** Distribution | Meta group, multi-raft shards, forwarding, snapshots, nodes joining and leaving | With 3 nodes, killing leaders and cutting the network loses nothing confirmed |
| **M5** Operations | Balancing, limits, metrics, graceful shutdown with hand-over | A rolling restart does not interrupt service |
| **M6** Extensions | Push with a circuit breaker per tenant, filters, seek and snapshots, splitting hot tenants, exactly-once, streaming pull | Each on its own |

## 5. Targets

Fairness:

- Of 100,000 tenants one publishes 80% of the load and has a standing backlog: the others' p99 latency is at most twice what it is without it.
- Among tenants with a standing backlog, the Jain index of deliveries normalised by weight is at least 0.95.
- When everything of one tenant fails, the others lose at most 10% of their throughput.

Scale, on one node (a development machine with 10 cores):

- A million active micro queues of one message each, with at most 200 MB for the queues' structures.
- At least 100,000 messages of 1 KB per second published in batches, durably.
- p99 from publishing to delivery under 10 ms when idle.

## 6. Risks

| Risk | Answer |
|---|---|
| The multi-raft driver is new code and the greatest risk to correctness | Reuse a tested `Core`; tests that inject failures |
| goc is still evolving: bugs in the compiler or the standard library | Record a minimal reproduction, fix it in goc |
| The index of a long backlog takes memory | Limits now, a cold index on disk later |
| One old message keeps a whole segment on disk | Move the few that are left |

## 7. Defaults chosen

Two keys; HTTP/JSON without gRPC or compatibility with Google's clients; at-least-once by default, exactly-once per subscription.

## 8. Measurements (2026-12-26)

On a laptop with Apple silicon (10 cores, 32 GB), with the load generator and all nodes on the same machine and other builds running (load 12 to 50). **The numbers vary a lot: read them as orders of magnitude.** On macOS `fsync` does not guarantee durability across a power failure. The tests also pass on Linux (x86-64 in CI, arm64 in a container), but nothing has been measured there yet.

| | Target | Measured |
|---|---|---|
| Publish, one node, 1 KB in batches of 100 | ≥ 100,000/s | 270,000 to 760,000/s |
| Consume (pull and ack), one node | — | 230,000 to 510,000/s |
| Publish one message per request, 200 connections | — | 16,000 to 17,000/s |
| Three nodes with three replicas, one machine | — | publish 86,000 to 176,000/s, consume 84,000 to 215,000/s |
| p99 from publishing to delivery at 10,000/s | < 10 ms | 4 to 26 ms depending on the machine's load, **not met reliably** |
| A million micro queues of one message | ≤ 200 MB of structures | About 960 MB for the whole process, an estimated 300 bytes per queue: **not met** |
| Jain index by weight | ≥ 0.95 | 1.00 (simulator) |
| Loss of the others when one tenant fails | ≤ 10% | 0 (simulator) |
| p99 of small shops when a big one floods | ≤ 2 times | Unchanged in the simulator; 1.4 to 5 times under real load: **not met** |

For the last one, the big shop first builds a backlog of 200,000 messages and then publishes four times what the small ones do. Their throughput does not suffer. What grows is mostly the wait for a consumer to be free: without the big shop consumers are mostly idle, with it they are always busy, 20 ms at a time. In the simulator, a plain queue gives the small shops a p99 of 12 seconds in the same situation.

Correctness:

- Chaos test (killing nodes and cutting the network at random while publishing and consuming in order): over 12 runs of 30,000 to 50,000 messages, no confirmed message lost or out of order.
- `kill -9` again and again with small logs that force constant snapshots: 4 runs with 1.88 million confirmed messages in all; none lost, and none that was acknowledged came back.
- Rolling restart of three nodes: 20,000 messages, none lost; publish p99 of 56 to 59 ms, at most 0.2 to 0.9 s.

## 9. What turned out differently

- A single node ran on multi-raft from the start, as groups with one vote.
- No namespaces; use a prefix in names (`team.orders`).
- Dead letters stay in their subscription, to be listed and redriven by tenant. They are not forwarded to a topic.
- Tenants are not charged for processing time. Stepping back above one's share of the deliveries in flight covers most of what slow tenants cause.
- No shuffle sharding.

## 10. Fixes after an independent review (2026-12-26)

A second agent reviewed the code without trusting the documents. All it found has been fixed. For those marked †, the test was seen to fail without the fix.

| Problem | Fix | Test |
|---|---|---|
| An old snapshot replaced one just installed, and the node did not start † | A gate for the snapshot file | `TestSnapshotRace` |
| A node with an empty disk restarted under its old id lost confirmed messages † | Incarnations, `-bootstrap` | `TestLostDisk`, `lost_disk` |
| A replica never caught up once a whole window of appends was lost † | goc-raft v0.1.1 | `TestLostWindowIsResent` |
| Segment files used up the open files, and the process exited | At most 3 open per shard | `TestFewOpenFiles` |
| A disk filling up | A reserve: refuse publishes, go on delivering | `TestDiskShort` |
| Marking everything `high` took 80% of the deliveries | Tenants first, then priorities | `TestPriorityIsWithinATenant`, `one_shop_cannot_take_over` |
| One tenant, or a topic without consumers, kept others from publishing † | Dynamic thresholds | `TestCrowding` |
| Purging or redriving one tenant voided everybody's leases | Done per tenant | `TestDrop`, `TestPurgeOneShop` |
| A leader that was cut off delivered acknowledged messages again † | Leader leases | `TestCutOffLeader` |
| Repeating an ack whose answer was lost gave a conflict † | Remember which delivery was acknowledged | `TestAckOnce`, `TestCutOffLeader` |
| `dedupId` did not work for split tenants †; after splitting less, old shards were not searched | Choose the shard by the id; remember the highest split | `TestSplitDedup` |
| Subscriptions of other topics slowed publishing (by half with 300) | An index by topic; no slowdown now | benchmark |
| A jump of the system clock expired messages | A smooth clock | `TestClock` |
| The end of sending a snapshot could go unnoticed; send queues were not bounded in bytes | Wait for room; 64 MB per node | none of its own |
| New tenants starved waiting ones; expiry did not keep up | A turn after every 8 new ones; expire oldest first | `TestOldTenantsMove`, `TestSweepKeepsUp` |

The chaos test now also loses 3% of raft's frames and slows snapshots down all along, and in the end compares the state of the three replicas.

After the fixes, on the same laptop (short runs, load 7 to 13): 380,000 to 520,000 messages/s published on one node and 190,000/s on three. When the big shop floods, the small ones' p99 goes from 4 to 21 ms on one node and from 19 to 34 ms on three, so three nodes meet the target and one does not.

## 11. Next

1. Deterministic fault simulation in virtual time: lost messages, slow fsyncs, crashes in the middle of a write, full disks. Power-failure tests on Linux.
2. Latency and fairness measured on machines of their own.
3. What a trial in production needs: TLS, authorization per topic, a client library, backup and restore, rolling upgrades across versions.
4. Scale: sending changes of the configuration instead of all of it, smaller queue structures, a cold index on disk.

Not now: gRPC or compatibility with Google's clients, changing the number of shards online, replication across regions, more raw throughput.
