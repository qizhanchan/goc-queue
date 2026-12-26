# HTTP API

> **Language**: English | [中文](api.zh.md)

JSON in, JSON out, with the header `Authorization: Bearer <token>`. An error is `{"error":"kind: explanation"}`:

| Kind | Status | |
|---|---|---|
| (no valid token) | 401 | |
| `invalid` | 400 | |
| `not found` | 404 | |
| `conflict` | 409 | |
| `limit` | 429 | see [Refused publishes](#refused-publishes-429) |
| `unavailable` | 503 | try again; has `Retry-After` |

★ marks what needs the admin token.

## Topics

| Request | |
|---|---|
| `GET /v1/topics` | List |
| `PUT /v1/topics/{t}` ★ | Create or change: `{"retainAckedMs": 0}` keeps acknowledged messages for that long, for a later seek |
| `DELETE /v1/topics/{t}` ★ | Refused while it has subscriptions |
| `POST /v1/topics/{t}/publish` | Publish up to 1000 messages |

```json
{"messages": [{"tenant": "shop-1", "data": "aGk=", "orderingKey": "order-9", "attributes": {"type": "order.paid"},
               "delayMs": 1800000, "priority": "high", "dedupId": "order-9-paid"}]}
```

| Field | |
|---|---|
| `tenant` | The shop: the unit of fairness and limits; `default` when left out |
| `data` or `text` | Base64, or UTF-8 text as it is; at most 10 MB |
| `orderingKey` | See `ordered` of subscriptions |
| `delayMs` or `deliverAtMs` | A delay, or a time in Unix milliseconds; at most 31 days |
| `priority` | `high`, `normal` (default) or `low`. It orders **this tenant's** messages and does not affect the others |
| `dedupId` | Deduplication, see below |

The answer has a result per message: `{"results":[{"id":"12-3456"}, {"id":"","error":"limit: ..."}]}`. When all of them failed, the status says so too.

Publishing is at-least-once: the server retries when the outcome is unknown, so a message without a `dedupId` can be stored twice. A `dedupId` is remembered for 10 minutes per tenant and topic; a repeat gets the first message's id and `"duplicate":true`. For a tenant split over several shards, use the same `orderingKey` (or none) with the same `dedupId`; ids are not matched across a change of the split.

## Subscriptions

`PUT /v1/subscriptions/{s}` ★ creates or changes one. When changing, fields left out stay as they are.

| Field | Default | |
|---|---|---|
| `topic` | required | Cannot be changed |
| `ackDeadlineMs` | 30000 | 100 ms to 1 hour |
| `maxAttempts` | 0 | Failures before a message becomes a dead letter; 0 retries forever |
| `minBackoffMs`, `maxBackoffMs` | 1000, 600000 | Doubles with each failure |
| `retentionMs` | 7 days | How long unacknowledged messages are kept, dead letters included; 1 minute to 31 days |
| `ordered` | false | Messages of a tenant with the same `orderingKey` come in order, each after the one before was acknowledged. Cannot be changed |
| `exactlyOnce` | false | Only the current delivery can be acknowledged, and an acknowledged message is not delivered again (except by a seek). The same ackId again within 60 seconds still succeeds, so an ack whose answer got lost can be repeated safely. Before it is acknowledged a message can still come twice, for example when its lease runs out or the leader changes |
| `filter` | empty | By attributes; cannot be changed. For example `attributes.type = "order.paid" AND NOT attributes:test`; also `!=`, `hasPrefix(attributes.k, "v")`, `OR`, parentheses |
| `maxTenantInflight` | 0 | Limit of one tenant's unacknowledged deliveries. Push subscriptions default to a quarter of `pushConcurrency`, so that one hanging endpoint cannot hold every connection |
| `paused` | false | Stop delivering |
| `pushEndpoint`, `pushConcurrency` | empty, 16 | Where to push; the concurrency per node |

| Request | |
|---|---|
| `GET /v1/subscriptions`, `GET`/`DELETE`★ `/v1/subscriptions/{s}` | |
| `POST …/pull` | `{"max":10,"waitMs":0,"ackDeadlineMs":0}`; waits up to 60 seconds and answers as soon as there is a message |
| `GET …/stream?maxOutstanding=100` | A long-lived response with one JSON object per line. Stops at that many unacknowledged messages and goes on as they are settled; empty lines are heartbeats |
| `POST …/ack` | `{"ackIds":[…]}`; the answer has the number that succeeded and why each other one failed |
| `POST …/nack` | May have `delayMs`, when to deliver again; the backoff applies otherwise |
| `POST …/extend` | `deadlineMs`: the new deadline from now; 0 ends the lease at once |
| `GET …/backlog?limit=100` | Totals, the age of the oldest message, the tenants with the longest backlogs |
| `GET …/tenants/{tenant}` | One tenant's backlog and deliveries in flight |
| `GET …/dead?tenant=&limit=` | Dead letters |
| `POST …/dead/redrive` ★ | `{"tenant":"","limit":0}`; puts them back in the queue with no failures |
| `POST …/purge` ★ | `{"tenant":"x"}` or `{"all":true}`, optionally with `"deadOnly":true` |
| `POST …/seek` ★ | `{"timeMs":…}` or `{"snapshot":"name"}` |

## Snapshots

`PUT /v1/snapshots/{name}` ★ with `{"subscription":"s","ttlMs":…}` remembers what the subscription has not acknowledged yet, and keeps those messages and all later ones for a `seek`; for 7 days by default. `GET /v1/snapshots`, `DELETE` ★.

## Tenants

`PUT /v1/tenants/{tenant}` ★ **replaces all** of a tenant's settings; `{}` restores the defaults.

| Field | |
|---|---|
| `weight` | Its share: 100 is normal, 10 to 10000 |
| `maxInflight`, `deliverPerSec` | Limits of deliveries in flight and of their rate |
| `publishPerSec`, `maxBacklog` | Limits of publishing and of the backlog; beyond them the answer is 429 |
| `paused` | Stop delivering |
| `pushEndpoint` | Used instead of the subscription's |
| `shards` | Spreads a hot tenant over several shards. Messages with an `orderingKey` stay on the shard of their key; order is not kept across a change. `{}` does not undo it, `"shards":1` does |

## Refused publishes (429)

Besides a tenant's own `publishPerSec` and `maxBacklog`, a node that is filling up refuses publishes:

- On one worker, a tenant may have no more messages, and no more bytes, than there is room **left**. A tenant that floods therefore gets half of the space at most.
- A topic, counting only the first 64 messages of each tenant, may have no more than four times what is left. A topic nobody consumes does not take everything.
- When the disk of any node with a replica has less than `-min-free` left (1 GiB by default), publishing stops. Delivering and acknowledging go on.

## Push

A `POST` to the endpoint with the message as its body; any 2xx acknowledges it. Headers: `X-GQ-Message-Id`, `X-GQ-Tenant`, `X-GQ-Attempt` and `X-GQ-Attr-<attribute>`; with `GQ_PUSH_KEY` set, also `X-GQ-Time` and `X-GQ-Signature: sha256=HMAC(key, time + "." + body)`. The timeout is 15 seconds, and redirects are not followed.

After 5 failures in a row a tenant is held back for 5 seconds, then for twice as long each time a probe fails, up to 5 minutes. Other tenants are not affected.

## Cluster and monitoring

| Request | |
|---|---|
| `GET /v1/cluster` | Nodes and leaders. `local` lists the groups on the node asked; stop another node only when all are `settled`, or a group could lose its majority |
| `POST /v1/cluster/nodes/{id}/drain`, `…/undrain` ★ | |
| `DELETE /v1/cluster/nodes/{id}` ★ | |
| `GET /healthz`, `GET /readyz` | No token needed |
| `GET /metrics` | Prometheus; needs a token. Counts cover the shards this node leads: add up the nodes |

Worth an alert: `gq_leaderless_groups > 0`; `gq_replica_lag_entries` that keeps growing; `gq_disk_short == 1`; increases of `gq_messages_aged_out_total` (messages expired unconsumed) and `gq_read_failures_total`; `gq_clock_offset_seconds` beyond a few seconds.
