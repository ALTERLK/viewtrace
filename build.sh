#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
"${CXX:-g++}" -std=c++17 -O2 -Wall -Wextra -pedantic -shared -fPIC native/bridge.cpp -o build/quest.so
"${CXX:-g++}" -std=c++17 -O2 -Wall -Wextra -pedantic native/test_quest.cpp -o build/checks
./build/checks
