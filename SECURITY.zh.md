# 安全

> **Language**: [English](SECURITY.md) | 中文

## 报告漏洞

请不要开公开的 issue。在仓库的 [Security 页](https://github.com/qizhanchan/goc-queue/security/advisories/new)点 **Report a vulnerability**，写明提交号、复现方法和影响。

goc-queue 处于实验阶段，只在 `main` 上修复。

## 安全边界

- 客户端和管理员用 bearer 令牌认证，节点之间用集群令牌做 HMAC。客户端令牌能访问所有 topic 和订阅，没有按 topic 授权。
- HTTP、节点间连接、磁盘上的数据都不加密，请使用 TLS 代理或专用网络。
- 消息属于哪个租户由发布者自己填写。公平调度防的是租户之间的负载影响，防不了冒用别人或编造新租户的发布者。
- 推送会发往管理员配置的任何地址，包括内网地址；不跟随重定向。
