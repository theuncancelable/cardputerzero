#!/usr/bin/env bash
set -euo pipefail
python3 -m compileall -q src/flipwiki src/flipkit/
mkdir -p build
gcc -O2 -Wall -shared -fPIC -o build/nopopulate.so native/nopopulate.c -ldl
