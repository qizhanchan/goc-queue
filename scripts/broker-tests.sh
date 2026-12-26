#!/bin/bash
# The broker's tests, each in a process of its own, four at a time: most of
# their time is spent waiting. scripts/broker-tests.sh [name regexp]
set -u
cd "$(dirname "$0")/.."
GOC=${GOC:-../goc/bin/goc}
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
names=$(grep -ho '^func Test[A-Za-z]*' internal/broker/*_test.goc | cut -c6- | grep -E "${1:-.}")
$GOC test -run '^$' ./internal/broker >/dev/null 2>&1 # fills the build cache
one() {
  $GOC test -v -run "^$1\$" ./internal/broker >"$OUT/$1.txt" 2>&1 || touch "$OUT/failed"
}
for t in $names; do
  while [ "$(jobs -rp | wc -l)" -ge 4 ]; do sleep 0.2; done
  one "$t" &
done
wait
for t in $names; do grep -vE '^(=== RUN|PASS|ok )' "$OUT/$t.txt"; done
test ! -e "$OUT/failed"
