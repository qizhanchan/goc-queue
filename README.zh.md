# goc-queue

> **Language**: [English](README.md) | 中文

[![CI](https://github.com/qizhanchan/goc-queue/actions/workflows/ci.yml/badge.svg)](https://github.com/qizhanchan/goc-queue/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

用 [goc](https://github.com/qizhanchan/goc) 写的分布式消息队列。功能对标 Google Cloud Pub/Sub，侧重**小租户极多**的平台，比如电商平台上的大量店铺：

- **微型队列**：每个租户在每个订阅下都有自己的队列，首次发布时自动出现，排空后不占状态。百万店铺不需要百万个 topic。
- **公平**：投递按租户轮转，积压空间按租户限占；发布者自己标的优先级只在店内生效；下游慢或失败的租户只影响自己。
- **分布式**：按租户分片，每个分片一个 raft 组，同一节点的组共用线程、日志和连接。

另有：顺序 key、延时消息、退避重试、死信、去重、过滤、回放和快照、推送、流式拉取、exactly-once 确认。

> **状态：实验阶段。** 适合内部、可重放的任务，以及试用公平调度；还不适合丢了会出事的消息（订单、支付）。见[已知限制](docs/design/architecture.zh.md#已知限制)和[后续计划](docs/roadmap.zh.md#11-之后)。

## 构建

需要 [goc](https://github.com/qizhanchan/goc) 0.1.4 以上。macOS 15 以上、Apple 芯片：

```bash
brew trust --formula qizhanchan/tap/goc   # 新版 Homebrew 只加载已信任的公式
brew tap qizhanchan/tap
brew install qizhanchan/tap/goc
```

Linux x86-64 用 goc [发布页](https://github.com/qizhanchan/goc/releases)的压缩包，需要 LLVM 22。然后：

```bash
git clone https://github.com/qizhanchan/goc-queue && cd goc-queue
scripts/build.sh                 # bin/gqd（服务）、bin/gqctl（管理）、bin/gqbench（压测）
```

脚本使用 `PATH` 里的 `goc`，没有则用 `../goc/bin/goc`；可用环境变量 `GOC` 指定。

## 快速开始

单节点，监听 127.0.0.1:8080：

```bash
bin/gqd -dir data
```

```bash
bin/gqctl topic orders
bin/gqctl sub billing orders '{"maxAttempts":5}'
bin/gqctl publish orders shop-1 '订单已付款'
bin/gqctl pull billing
bin/gqctl backlog billing
```

直接用 HTTP：

```bash
curl -X POST http://127.0.0.1:8080/v1/topics/orders/publish \
  -d '{"messages":[{"tenant":"shop-1","text":"订单已付款"}]}'
curl -X POST http://127.0.0.1:8080/v1/subscriptions/billing/pull -d '{"max":10,"waitMs":1000}'
```

### 三节点集群

每个节点的 `-peers` 必须相同。下面都在一台机器上，供试用：

```bash
P=n1=127.0.0.1:9081,n2=127.0.0.1:9082,n3=127.0.0.1:9083
bin/gqd -id n1 -dir d1 -http 127.0.0.1:8081 -rpc 127.0.0.1:9081 -peers $P -bootstrap &
bin/gqd -id n2 -dir d2 -http 127.0.0.1:8082 -rpc 127.0.0.1:9082 -peers $P -bootstrap &
bin/gqd -id n3 -dir d3 -http 127.0.0.1:8083 -rpc 127.0.0.1:9083 -peers $P -bootstrap &
```

客户端可以连任何节点。

- `-bootstrap` 只在**第一次**建集群时用，之后去掉。
- 加入节点：用 `-join <任一节点的 rpc 地址>` 启动。
- 下线节点：`gqctl drain n1`，等它没有分片了再 `gqctl rm-node n1`。
- 丢了数据的节点不能用原来的 id 回来，要换新 id 加入，再移除旧 id。
- `gqctl cluster` 里全部显示 SETTLED 之前，不要停别的节点，否则可能丢掉多数。

## 安全

密钥只从环境变量读：

| 变量 | 用途 |
|---|---|
| `GQ_API_TOKEN` | 客户端：发布、消费、查询 |
| `GQ_ADMIN_TOKEN` | 改配置、清空、回放；不设则同上 |
| `GQ_CLUSTER_TOKEN` | 节点之间的连接 |
| `GQ_PUSH_KEY` | 给推送请求签名 |

监听非回环地址而没设令牌时，`gqd` 拒绝启动，除非加 `-allow-anonymous`。HTTP 和节点间连接**没有加密**，请放在 TLS 代理或专用网络后面。报告漏洞见 [SECURITY.zh.md](SECURITY.zh.md)。

## 文档

- [HTTP 接口](docs/api.zh.md)
- [架构](docs/design/architecture.zh.md)：设计、不变式、已知限制
- [Roadmap](docs/roadmap.zh.md)：调研、里程碑、实测、后续计划
- [变更记录](CHANGELOG.zh.md)
- [参与开发](CONTRIBUTING.zh.md)

## 许可

MIT，见 [LICENSE](LICENSE)。
