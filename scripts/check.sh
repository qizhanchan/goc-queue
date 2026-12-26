#!/bin/bash
# Everything that must pass: vet, formatting, unit tests, the simulator, the
# in-process cluster and chaos tests, and the HTTP tests against real nodes.
set -eu
cd "$(dirname "$0")/.."
export GOC=${GOC:-../goc/bin/goc}
test -z "$($GOC fmt -l ./... | tee /dev/stderr)"
$GOC vet ./...
mkdir -p bin
for c in gqd gqctl gqbench; do $GOC build -O 2 -o "bin/$c" "./cmd/$c"; done
$GOC test $(ls -d internal/*/ | grep -v broker | sed 's#^#./#; s#/$##')
scripts/broker-tests.sh
python3 tests/e2e.py
