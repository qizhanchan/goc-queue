#!/bin/bash
# Everything that must pass: documents, formatting, vet, unit tests, the simulator, the
# in-process cluster and chaos tests, and the HTTP tests against real nodes.
set -eu
cd "$(dirname "$0")/.."
. scripts/goc.sh
python3 scripts/docs-check.py
test -z "$($GOC fmt -l ./... | tee /dev/stderr)"
$GOC vet ./...
scripts/build.sh
$GOC test $(ls -d internal/*/ | grep -v broker | sed 's#^#./#; s#/$##')
scripts/broker-tests.sh
python3 tests/e2e.py
