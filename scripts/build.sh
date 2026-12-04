#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cadical_pin=14593f819cb242082b127396218bd60889409737
dep="$PWD/.deps/cadical"
mkdir -p build .deps
if [[ ! -d "$dep/.git" ]]; then
  git clone --depth 1 --branch rel-2.2.0 https://github.com/arminbiere/cadical.git "$dep"
fi
test "$(git -C "$dep" rev-parse HEAD)" = "$cadical_pin"
if [[ ! -f "$dep/build/libcadical.a" ]]; then
  (cd "$dep" && ./configure -q && make -j "${BUILD_JOBS:-4}")
fi
"${CXX:-c++}" -std=c++17 -O3 -Wall -Wextra -Werror \
  -I "$dep/src" native/cadical_lane.cpp "$dep/build/libcadical.a" -o build/cadical-lane
lean --version | tee build/lean-version.txt
grep -Fq 'version 4.19.0,' build/lean-version.txt
lean -DwarningAsError=true --run lean/Replay.lean axioms | tee build/lean-axioms.txt
test "$(grep -Ec 'depends on axioms|does not depend on any axioms' build/lean-axioms.txt)" = 4
! grep -Eq 'sorryAx|ofReduceBool|native_decide' build/lean-axioms.txt
lean -DwarningAsError=true -c build/Replay.c lean/Replay.lean
leanc -O3 -o build/replay build/Replay.c
