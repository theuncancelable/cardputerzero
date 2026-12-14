#!/usr/bin/env bash
set -euo pipefail
[ -f data/index.json ] || { echo "no course data: run tools/build_data.py first" >&2; exit 1; }
python3 -m compileall -q src/flipsteno src/flipkit/
