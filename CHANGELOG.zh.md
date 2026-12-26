# 变更记录

> **Language**: [English](CHANGELOG.md) | 中文

格式参照 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循[语义化版本](https://semver.org/lang/zh-CN/)。1.0 之前，任何版本都可能改变数据格式和接口，改变时会写在这里。

## [未发布]

目前的全部内容；还没有打过版本标签。

### 新增

- HTTP/JSON 接口：topic、订阅、发布、拉取、流式拉取、推送、确认、拒绝、延长期限。
- 每个租户在每个订阅下的微型队列，分片内和分片间都公平调度。
- 按租户设置权重、限速、上限、暂停和拆分。
- 顺序 key、延时、优先级、退避、死信、去重、过滤、回放和快照、exactly-once 确认。
- 基于 multi-raft 的集群：节点加入、排空、移除，滚动重启。
- Prometheus 指标、管理工具 `gqctl`、压测工具 `gqbench`。

### 变更

- 数据格式为第 2 版。2026-12-26 之前用 `gqd` 0.1.0 建的目录打不开。
- 建多节点集群需要 `-bootstrap`。
