# Contributing

> **Language**: English | [中文](CONTRIBUTING.zh.md)

Issues and pull requests are welcome, in English or Chinese. For a larger change, please open an issue first. Read the [architecture](docs/design/architecture.md) before changing the broker.

## Building and testing

You need goc 0.1.4 or later (see the [README](README.md#building)) and Python 3.9 or later for the HTTP tests, which use nothing beyond its standard library.

```bash
scripts/check.sh                    # everything CI runs
scripts/build.sh                    # the programs, into bin/
goc test ./internal/sched           # one package
scripts/broker-tests.sh Chaos       # cluster tests whose name matches
python3 tests/e2e.py push stream    # HTTP tests by name; needs bin/
scripts/bench.sh -mode fair         # a benchmark; NODES=3 for a cluster
```

`GQ_DEBUG=1` makes a node report changes of leadership and slow rounds.

To change [goc-raft](https://github.com/qizhanchan/goc-raft) along with this repository, clone it next to this one and put this in a `goc.work` file (git ignores it):

```
goc 0.1

use (
	.
	../goc-raft
)
```

## Rules of the code

- `internal/shard` is replicated: no clocks, random numbers or map order may influence its state. Whatever it needs is in the raft entry.
- A worker is the only one to touch its groups. Do not add locks around them, and do nothing slow on its thread.
- Do not send a raft message or answer a client before what it promises is on disk.
- Work done for each message must not depend on the number of tenants, subscriptions or messages waiting.
- Changing what is written to disk or sent between nodes means raising its version number and saying so in the changelog.
- Fix a bug with a test that fails without the fix.
- Run `goc fmt ./...` and `goc vet ./...`.

## Pull requests

Keep each to one subject, and say in the commit message why the change is needed. Change both languages of a document; English is the default (`X.md`), Chinese is `X.zh.md`. By contributing you agree that your work is under the [MIT license](LICENSE).
