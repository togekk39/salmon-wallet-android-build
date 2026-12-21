#!/usr/bin/env bash
set -euo pipefail
export PATH="$PWD/work/pnpm/bin:$PATH"
recipe=$PWD
cd work/upstream
python3 "$recipe/scripts/prepare.py" "${1:?sha}" "${2:?expo version}" "${3:?version code}"
