# HTTP 接口

> **Language**: [English](api.md) | 中文

JSON 进出。请求头 `Authorization: Bearer <令牌>`。出错时是 `{"error":"类别: 说明"}`：
`not found` 404、`conflict` 409、`invalid` 400、`limit` 429、`unavailable` 503（可重试，带 `Retry-After`）、未授权 401。

标 ★ 的要管理令牌。

## topic

| 操作 | 说明 |
|---|---|
| `GET /v1/topics` | 列表 |
| `PUT /v1/topics/{t}` ★ | 创建或修改：`{"retainAckedMs": 0}`，已确认的消息再保留多久，供回放 |
| `DELETE /v1/topics/{t}` ★ | 还有订阅时拒绝 |
| `POST /v1/topics/{t}/publish` | 发布，一次最多 1000 条 |

```json
{"messages": [{"tenant": "shop-1", "data": "aGk=", "orderingKey": "order-9", "attributes": {"type": "order.paid"},
               "delayMs": 1800000, "priority": "high", "dedupId": "order-9-paid"}]}
```

| 字段 | 说明 |
|---|---|
| `tenant` | 店铺：公平和限额的单位；不填为 `default` |
| `data` 或 `text` | base64，或直接放 UTF-8 文本；最大 10 MB |
| `orderingKey` | 见订阅的 `ordered` |
| `delayMs` 或 `deliverAtMs` | 延时，或指定 Unix 毫秒；最长 31 天 |
| `priority` | `high`、`normal`（默认）、`low`；只决定**本店**消息的先后，不影响别的店 |
| `dedupId` | 去重，见下 |

返回 `{"results":[{"id":"12-3456"}, {"id":"","error":"limit: ..."}]}`，逐条对应。全部失败时用相应的错误状态码。

发布是 at-least-once：结果不确定时服务端会自己重试，没有 `dedupId` 的消息可能存两份。同一店铺同一 topic 的 `dedupId` 记 10 分钟（店铺拆分到多个分片时，要么都不带 `orderingKey`，要么同一 id 总带同一个；修改拆分数前后不去重），重复时返回第一次的 id 和 `"duplicate":true`。

## 订阅

`PUT /v1/subscriptions/{s}` ★ 创建或修改（修改时没写的字段不变）：

| 字段 | 默认 | 说明 |
|---|---|---|
| `topic` | 必填 | 之后不能改 |
| `ackDeadlineMs` | 30000 | 100 ms 到 1 小时 |
| `maxAttempts` | 0 | 失败这么多次后进死信；0 一直重试 |
| `minBackoffMs`、`maxBackoffMs` | 1000、600000 | 每次失败翻倍 |
| `retentionMs` | 7 天 | 未确认消息的保留期，1 分钟到 31 天；死信也算在内 |
| `ordered` | false | 同店铺同 `orderingKey` 按序，前一条确认后才投下一条；之后不能改 |
| `exactlyOnce` | false | 只有当前这次投递的 ack 有效；ack 成功后不再投递（回放除外）。同一个 ackId 在 60 秒内重复提交仍返回成功，应答丢失时可以放心重试。ack 之前仍可能重投，例如租约到期或切换 leader |
| `filter` | 空 | 按属性过滤，之后不能改。如 `attributes.type = "order.paid" AND NOT attributes:test`，还有 `!=`、`hasPrefix(attributes.k, "v")`、`OR`、括号 |
| `maxTenantInflight` | 0 | 单店铺在途上限；推送订阅默认是 `pushConcurrency` 的四分之一，免得一个挂住的端点占满连接 |
| `paused` | false | 暂停投递 |
| `pushEndpoint`、`pushConcurrency` | 空、16 | 推送地址；每个节点的并发 |

| 操作 | 说明 |
|---|---|
| `GET /v1/subscriptions`、`GET`/`DELETE`★ `/v1/subscriptions/{s}` | |
| `POST …/pull` | `{"max":10,"waitMs":0,"ackDeadlineMs":0}`，最多等 60 秒，有消息立即返回 |
| `GET …/stream?maxOutstanding=100` | 每行一条 JSON 的长连接；未确认的达到上限就停，确认后继续；空行是心跳 |
| `POST …/ack` | `{"ackIds":[…]}`，返回成功数和逐条失败原因 |
| `POST …/nack` | 另可带 `delayMs`：多久后重投，不填按退避 |
| `POST …/extend` | `deadlineMs`：从现在起的新期限，0 表示立即到期 |
| `GET …/backlog?limit=100` | 总数、最老消息的年龄、积压最多的店铺 |
| `GET …/tenants/{店铺}` | 该店铺的积压和在途 |
| `GET …/dead?tenant=&limit=` | 死信 |
| `POST …/dead/redrive` ★ | `{"tenant":"","limit":0}`，放回队列，次数清零 |
| `POST …/purge` ★ | `{"tenant":"x"}` 或 `{"all":true}`，可加 `"deadOnly":true` |
| `POST …/seek` ★ | `{"timeMs":…}` 或 `{"snapshot":"名字"}` |

## 快照

`PUT /v1/snapshots/{名字}` ★ `{"subscription":"s","ttlMs":…}` 记下订阅此刻还没确认的消息，并保留它们和之后的消息，供 `seek`；默认 7 天。`GET /v1/snapshots`、`DELETE`★。

## 店铺

`PUT /v1/tenants/{店铺}` ★ **整体替换**该店铺的设置，`{}` 恢复默认：

| 字段 | 说明 |
|---|---|
| `weight` | 份额，100 为正常，10 到 10000 |
| `maxInflight`、`deliverPerSec` | 在途上限、投递限速 |
| `publishPerSec`、`maxBacklog` | 发布限速、积压上限，超出返回 429 |
| `paused` | 暂停投递 |
| `pushEndpoint` | 覆盖订阅的推送地址 |
| `shards` | 把热点店铺拆到几个分片。带 `orderingKey` 的消息按它固定分片；修改的前后之间不保证顺序。`{}` 不会取消拆分，要写 `"shards":1` |

## 发布被拒（429）

除了店铺自己的 `publishPerSec`、`maxBacklog`，节点快满时：

- 一个店铺在一个 worker 上的消息数和字节数，不能超过那里**剩余**的空间，所以灌入的店最多占一半；
- 一个 topic（每店只算前 64 条）不能超过剩余空间的 4 倍，没人消费的 topic 不会占满；
- 任一副本所在节点的磁盘低于 `-min-free`（默认 1 GiB）时拒绝发布，确认和投递照常。

## 推送

`POST` 到端点，正文是消息原文，2xx 视为确认。请求头：`X-GQ-Message-Id`、`X-GQ-Tenant`、`X-GQ-Attempt`、`X-GQ-Attr-<属性>`；
设了 `GQ_PUSH_KEY` 时有 `X-GQ-Time` 和 `X-GQ-Signature: sha256=HMAC(key, time + "." + 正文)`。15 秒超时，不跟随重定向。
一个店铺连续失败 5 次后暂停推送 5 秒，之后每次探测仍失败就加倍，最长 5 分钟，不影响其他店铺。

## 集群和监控

`GET /v1/cluster`（`local` 是所问节点上的组；全部 `settled` 之后才可以停下一个节点，否则可能丢掉多数）；`POST /v1/cluster/nodes/{id}/drain|undrain` ★；`DELETE /v1/cluster/nodes/{id}` ★；
`/healthz`、`/readyz`（不要令牌）；`/metrics`（Prometheus，要令牌；计数只含本节点领导的分片，求和得全局）。

建议告警：`gq_leaderless_groups > 0`、`gq_replica_lag_entries` 持续增长、`gq_disk_short == 1`、`gq_messages_aged_out_total` 增加（有消息过期没被消费）、`gq_read_failures_total` 增加、`gq_clock_offset_seconds` 超过几秒。
