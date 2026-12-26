#!/bin/bash
# Starts a node (or, with NODES=3, a cluster) on loopback and runs gqbench
# against it: scripts/bench.sh [gqbench flags]. DIR is where the data goes.
set -eu
cd "$(dirname "$0")/.."
DIR=${DIR:-$(mktemp -d)}/gqbench.$$
N=${NODES:-1}
mkdir -p "$DIR"
peers=""; urls=""
for i in $(seq "$N"); do
  peers="$peers,n$i=127.0.0.1:$((19180 + i))"; urls="$urls,http://127.0.0.1:$((19080 + i))"
done
pids=()
trap 'kill -9 "${pids[@]}" 2>/dev/null || true; rm -rf "$DIR"' EXIT
for i in $(seq "$N"); do
  bin/gqd -id "n$i" -dir "$DIR/n$i" -http "127.0.0.1:$((19080 + i))" -rpc "127.0.0.1:$((19180 + i))" -peers "${peers#,}" -bootstrap ${GQD_FLAGS:-} >"$DIR/n$i.log" 2>&1 &
  pids+=($!)
done
for i in $(seq "$N"); do
  until curl -fs "http://127.0.0.1:$((19080 + i))/readyz" >/dev/null; do sleep 0.1; done
done
bin/gqbench -url "${urls#,}" "$@"
ps -o pid,rss,cputime -p "$(IFS=,; echo "${pids[*]}")"
