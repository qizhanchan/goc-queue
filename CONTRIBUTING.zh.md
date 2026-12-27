# 参与开发

> **Language**: [English](CONTRIBUTING.md) | 中文

欢迎提 issue 和 pull request，中英文都可以。较大的改动请先开 issue 讨论。改 broker 之前先读[架构](docs/design/architecture.zh.md)。

## 构建和测试

需要 goc 0.1.4 以上（见 [README](README.zh.md#构建)）；HTTP 测试需要 Python 3.9 以上，只用标准库。

```bash
scripts/check.sh                    # CI 跑的全部检查
scripts/build.sh                    # 编译程序到 bin/
goc test ./internal/sched           # 单个包
scripts/broker-tests.sh Chaos       # 名字匹配的集群测试
python3 tests/e2e.py push stream    # 按名字跑 HTTP 测试，需要先编译
scripts/bench.sh -mode fair         # 压测；NODES=3 起集群
```

设 `GQ_DEBUG=1`，节点会打印领导权变化和耗时过长的轮次。

要同时改 [goc-raft](https://github.com/qizhanchan/goc-raft)，把它克隆到本仓库旁边，并写一个 `goc.work`（已被 git 忽略）：

```
goc 0.1

use (
	.
	../goc-raft
)
```

## 代码规矩

- `internal/shard` 是复制的状态：时钟、随机数、map 遍历顺序都不能影响它，需要的东西都放在 raft 条目里。
- 每个 worker 独占自己的组。不要给它们加锁，也不要在 worker 线程上做慢操作。
- 承诺的内容落盘之前，不发 raft 消息，不应答客户端。
- 处理每条消息的开销，不能随租户数、订阅数或积压量增长。
- 改了磁盘格式或节点间协议，要提升版本号，并写进变更记录。
- 修 bug 要带一个不修就会失败的测试。
- 运行 `goc fmt ./...` 和 `goc vet ./...`。

## Pull request

一个 PR 只做一件事，提交信息写清楚为什么要改。文档要同时改两种语言：默认英文（`X.md`），中文是 `X.zh.md`。提交贡献即同意以 [MIT 许可证](LICENSE)授权。
