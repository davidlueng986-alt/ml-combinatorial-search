#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
kissat="$PWD/.deps/kissat"
trim="$PWD/.deps/drat-trim"
mkdir -p .deps
if [[ ! -d "$kissat/.git" ]]; then
  git clone --depth 1 --branch rel-4.0.4 https://github.com/arminbiere/kissat.git "$kissat"
fi
test "$(git -C "$kissat" rev-parse HEAD)" = 8af8e56f174b778aef3aa45af9f739b2a5f492c2
if [[ ! -f "$kissat/build/kissat" ]]; then
  (cd "$kissat" && ./configure && make -j "${BUILD_JOBS:-4}")
fi
trim_pin=2e3b2dc0ecf938addbd779d42877b6ed69d9a985
if [[ ! -d "$trim/.git" ]]; then
  git init "$trim"
  git -C "$trim" remote add origin https://github.com/marijnheule/drat-trim.git
  git -C "$trim" fetch --depth 1 origin "$trim_pin"
  git -C "$trim" checkout --detach FETCH_HEAD
fi
test "$(git -C "$trim" rev-parse HEAD)" = "$trim_pin"
"${CC:-cc}" -std=c99 -D_POSIX_C_SOURCE=200809L -O2 "$trim/drat-trim.c" -o "$trim/drat-trim"
