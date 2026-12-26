# Architecture

> **Language**: English | [中文](architecture.zh.md)

## Overview

```
HTTP event loops (one Gateway per thread: routes requests, keeps no state)
   │ hash(tenant) gives the shard; a queue in memory to this node's
   │ workers, one TCP connection to each other node
   ▼
worker threads (up to 4 per node), each the only owner of some raft groups
   ├─ raft.Core      one per group, a pure state machine (github.com/qizhanchan/goc-raft)
   ├─ shard.State    replicated: message index, acks per subscription, dead letters, dedup ids
   ├─ sched.Sched    on the leader only: fair scheduling, leases, timers
   └─ wal.WAL        one log for all groups of the worker
```

| Package | |
|---|---|
| `internal/sched` | Fair scheduling. In memory only; the time is an argument |
| `internal/shard` | A shard's state machine. Deterministic: reads no clock and no random numbers |
| `internal/store` | Segment files with the message bodies |
| `internal/wal` | The log a worker's groups share |
| `internal/meta` | The meta group: nodes, placement of shards, topics and subscriptions |
| `internal/broker` | Workers, connections between nodes, hub, gateway, push |
| `internal/api` | HTTP |
| `internal/sys` | Clock, free disk space, limit of open files |

## A worker's round

Empty the inbox → each group makes one raft entry of the round's operations → write all groups' entries to the log with **one fsync** → send messages → apply what was committed → tell the hubs of all nodes what can be delivered → answer clients.

A worker owns its data alone, so there are no locks. Messages are sent after the fsync, as raft requires. A single node is a raft group with one vote; there is no other code for it.

## Micro queues

A message is stored once. Its index entry has a 64-bit mask with a bit for each subscription (or snapshot) that has not acknowledged it, so a topic has at most 64 of both together. An ack clears a bit; with none left, the message is deleted. A tenant without messages and settings leaves no record.

## Fairness

In a shard, each subscription has a `Sched` with one ring. Only tenants that can be served now are on it:

1. Weighted deficit round robin; a delivery costs 512 plus its size in bytes, at most 16 KB.
2. A tenant that just became active is served first, once. After every 8 of those the waiting ones get a turn, so they move on even when new ones keep coming.
3. A tenant with over 1.5 times its share of the deliveries in flight steps back while others wait. This shares out the consumers' *time*, not just the number of messages. A tenant on its own is not limited.
4. Tenants that are paused, at their limit or over their rate are off the ring and cost no CPU.
5. Priorities work within a tenant only, 16:4:1. Publishers choose them, so they must not buy a share of the others' deliveries. To give a tenant more, use its weight.

Between shards, the `Hub` does stride scheduling by the total weight of the tenants waiting in each. Otherwise a shard with one big tenant would get as much as one with a thousand small ones.

Publishing has to be fair too. There is no fixed quota for backlogs, but a tenant may not hold more than what is left (a dynamic threshold), see `Room` in `part.goc`.

## What is replicated

| Through raft | In the leader's memory only |
|---|---|
| Messages, acks, failures and when to retry, dead letters, dedup ids, tenants' settings, configuration | Leases, scheduler state, rate limit tokens |

A new leader rebuilds the schedulers from the replicated state and delivers again what was in flight (at-least-once). An ackId contains the term and the lease number, by which `exactlyOnce` subscriptions refuse acks that are no longer current. For 60 seconds they remember which delivery was acknowledged, so a repeated ack gets the same answer.

A leader that was cut off does not know that it has been replaced. Before delivering for `exactlyOnce` and `ordered` subscriptions, it therefore checks that a majority followed it within the last 700 ms (`raft.QuorumClock`). A replica that follows a leader votes for nobody else for at least 1 second. One that restarts has forgotten whom it followed, so it does not vote in its first second.

The meta group decides the configuration, but each shard takes it over through **its own log**, so its replicas switch at the same entry. An admin request returns once every shard has done so.

## Durability and recovery

- A publish has succeeded when a majority has its log entry fsynced.
- Bodies are written to segment files when the entry is applied, without an fsync. A shard's snapshot first fsyncs the segments, then replaces the index atomically; only then may the log be deleted. A shard keeps 3 segment files open.
- Snapshots are written by a background thread. A gate in each group says who may replace the `snap` file. Installing a snapshot from the leader changes the gate, which voids an older one still being written.
- To recover: read the snapshot, cut the segments to the length it recorded, replay the log.
- A segment is deleted when all its messages are acknowledged; the last few of one are moved to a new segment. The file goes only after the next snapshot is on disk, since the previous one may still refer to it.
- A replica too far behind gets a snapshot: the index and the segment files (hard links, no copy), on a connection of its own.

On macOS, goc's `File.Sync` is a plain `fsync`, which does not flush the drive's write cache; a power failure can lose data. Linux does not have this problem.

## Membership

When a node joins, drains or leaves, the meta group computes a new placement with as few moves as possible. The leader of each shard gets there on its own, step by step: add a learner, make it a voter once it has caught up, remove surplus replicas, hand leadership to the preferred one. There is no central controller.

A node that lost its data **cannot return under its old id**. It has forgotten its votes, and with another node that is behind it could form a majority without the confirmed messages. This is enforced:

- Each data directory has a random `incarnation`, registered in the meta group and kept by every node in its `members` file. It is checked on each connection.
- A node with an empty directory and several `-peers` does not start without `-bootstrap`. With it, it first asks the other nodes whether they know its id.

Not caught: a majority of the nodes lose their data at once, are restarted with `-bootstrap`, and cannot reach the rest.

## Clock

Time runs on the monotonic clock and leans towards the system's by at most 0.1 s per second (`internal/sys`). When the system clock jumps ahead, it is believed only after 5 minutes, so a wrong time for a moment expires no messages. Raft ticks use the monotonic clock alone.

## Known limitations

- The whole index is in memory, about 600 to 900 bytes per message waiting. Beyond `-max-messages` (20 million per node by default) publishes are refused.
- Every change of the configuration writes all of it to each shard's log and takes about 100 ms. Creating hundreds of subscriptions takes tens of seconds.
- A subscription nobody consumes keeps its topic's messages until their retention ends or a limit is reached.
- When the disk is really full, past the reserve, the process exits.
- The data format and the protocol between nodes have version numbers, but only the current ones are understood. There are no rolling upgrades across versions.
- An `orderingKey` of an `ordered` subscription has one message in flight, so its throughput is bound by the round trip.
- A tenant is on one shard by default, so one worker bounds its throughput; `shards` splits it.
- The numbers of shards and replicas are fixed when the cluster is founded.
- Tenants' settings are kept by the shards; there is no request that lists every tenant that has any.
- No TLS, no gRPC, not compatible with Google's clients.
- Fairness counts messages, bytes and deliveries in flight, not the time each one really took.
