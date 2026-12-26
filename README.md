# goc-queue

用 [goc](https://github.com/qizhanchan/goc) 写的分布式消息队列，功能对标 Google Cloud Pub/Sub，侧重电商平台上**大量小店铺**的场景：

- **微型队列**：每个店铺在每个订阅下都有自己的队列，首次发布时自动出现，排空后不占状态。百万店铺不需要百万个 topic。
- **公平**：投递按店铺轮转，积压空间按店铺限占，发布者自己标的优先级只在店内生效；下游慢或失败的店铺只影响自己。
- **分布式**：按店铺分片，每个分片一个 raft 组，多个分片共用线程、日志和连接。

## 快速开始

需要 [goc](https://github.com/qizhanchan/goc)；脚本默认用 `../goc/bin/goc`，可用环境变量 `GOC` 指定。

```bash
scripts/check.sh                 # 编译到 bin/，并跑全部测试
bin/gqd -dir data                # 单节点，监听 127.0.0.1:8080
```

```bash
bin/gqctl topic orders
bin/gqctl sub billing orders '{"maxAttempts":5}'
bin/gqctl publish orders shop-1 '订单已付款'
bin/gqctl pull billing
bin/gqctl backlog billing
```

三节点集群（三条命令的 `-peers` 必须相同；示例在一台机器上）：

```bash
P=n1=127.0.0.1:9081,n2=127.0.0.1:9082,n3=127.0.0.1:9083
bin/gqd -id n1 -dir d1 -http 127.0.0.1:8081 -rpc 127.0.0.1:9081 -peers $P -bootstrap &
bin/gqd -id n2 -dir d2 -http 127.0.0.1:8082 -rpc 127.0.0.1:9082 -peers $P -bootstrap &
bin/gqd -id n3 -dir d3 -http 127.0.0.1:8083 -rpc 127.0.0.1:9083 -peers $P -bootstrap &
```

`-bootstrap` 只在**第一次**建集群时用，之后重启去掉它。丢了数据的节点会被拒绝，要换一个新 id 用 `-join` 加入，再移除旧 id；在 `gqctl cluster` 里全部显示 SETTLED 之前，不要停别的节点。

客户端可以连任何节点。之后加入节点用 `-join <任一节点的 rpc 地址>`；下线先 `gqctl drain n1`，等它没有分片了再 `gqctl rm-node n1`。

## 安全

密钥只从环境变量读：`GQ_API_TOKEN`（发布、消费、查询）、`GQ_ADMIN_TOKEN`（改配置、清空、回放；不设则同前者）、
`GQ_CLUSTER_TOKEN`（节点之间）、`GQ_PUSH_KEY`（给推送请求签名）。监听非回环地址而没设令牌时拒绝启动，除非加 `-allow-anonymous`。
HTTP 和节点间连接都是明文，跨不可信网络请放在 TLS 代理或专用网络后面。

## 文档

- [docs/api.md](docs/api.md)：HTTP 接口
- [docs/design/architecture.md](docs/design/architecture.md)：设计、不变式、已知限制
- [docs/roadmap.md](docs/roadmap.md)：调研、里程碑、实测结果

## 许可

MIT，见 [LICENSE](LICENSE)。
