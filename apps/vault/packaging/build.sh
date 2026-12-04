#!/usr/bin/env bash
set -euo pipefail
python3 -m compileall -q src/flipvault src/flipkit/
sh -n packaging/flipvault-hid
