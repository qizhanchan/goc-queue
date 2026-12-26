#!/bin/bash
# Builds the programs into bin/.
set -eu
cd "$(dirname "$0")/.."
. scripts/goc.sh
mkdir -p bin
for c in gqd gqctl gqbench; do "$GOC" build -O 2 -o "bin/$c" "./cmd/$c"; done
