# Security

> **Language**: English | [中文](SECURITY.zh.md)

## Reporting a vulnerability

Please do not open a public issue. Use **Report a vulnerability** on the repository's [Security tab](https://github.com/qizhanchan/goc-queue/security/advisories/new). Say which commit, how to reproduce it and what an attacker gains.

goc-queue is experimental: fixes go to `main` only.

## What to expect of it

- Clients and admins authenticate with bearer tokens, nodes with an HMAC under the cluster token. A client token reaches every topic and subscription; there is no authorization per topic.
- Nothing is encrypted, neither HTTP nor the connections between nodes nor the data on disk. Use a TLS proxy or a private network.
- The tenant of a message is what the publisher says. Fairness protects tenants from each other's load, not from a publisher that names others or makes up new ones.
- Push requests go to any address an admin configures, private ones included. Redirects are not followed.
