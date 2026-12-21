#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd)
[[ ${BTC_TEST_CORE:-} =~ ^[a-f0-9]{64}$ && ${METADATA_TEST:-} == true ]]
[[ $(curl --noproxy 127.0.0.1 -fsS http://127.0.0.1:18899/health) == ok ]]
cd "$root/work/upstream/packages/shared"
export MEASURE_ROOT
MEASURE_ROOT=$(mktemp -d)
trap 'rm -rf -- "$MEASURE_ROOT"' EXIT
openssl req -nodes -x509 -newkey rsa:2048 -keyout "$MEASURE_ROOT/server.key" -out "$MEASURE_ROOT/server.crt" \
  -days 1 -subj '/CN=localhost' -addext 'subjectAltName=IP:127.0.0.1' >/dev/null 2>&1
python3 -I "$root/tests/shared/measure.py"
status=0
export NODE_EXTRA_CA_CERTS="$MEASURE_ROOT/server.crt"
pnpm exec vitest run --reporter=verbose --coverage --maxWorkers=2 > "$MEASURE_ROOT/coverage.log" 2>&1 || status=$?
python3 -I "$root/scripts/shared-summary.py" "$MEASURE_ROOT/coverage.log"
# Emit only counts and source locations from a failed integration case.
python3 -I - "$MEASURE_ROOT/coverage.log" <<'PY'
import re
from pathlib import Path
import sys
log = re.sub(r"\x1b\[[0-9;]*m", "", Path(sys.argv[1]).read_text(errors="replace"))
if "Running mixed versions is not supported" in log:
    raise SystemExit("Review V8 reporter and Vitest versions")
for file in ("local","esplora","market","privacy","derivation","skr"):
    pattern = "real esplora integration" if file == "esplora" else r"\b"+file+r"\.acceptance\.test\.ts\b"
    if not re.search(pattern, log):
        raise SystemExit("Missing execution evidence for "+file)
    print("Observed integration file", file)
for path in sorted(set(re.findall(r"(?:acceptance/|src/direct/|src/blockchain/bitcoin/)[a-zA-Z0-9-]+(?:\.acceptance\.test)?\.ts:\d+:\d+", log)))[:20]:
    print("Frame", path)
for error in ("AssertionError", "TimeoutError", "TypeError", "ReferenceError", "TransportFailure",
              "Transform failed", "Failed to resolve import", "Cannot find package", "Cannot find module", "Hook timed out", "ENOENT", "EEXIST",
              "ERR_MODULE_NOT_FOUND", "Module not found", "Failed to load", "NetworkError", "SyntaxError",
              "RPC unavailable", "Fetch failed", "AbortError"):
    if error in log:
        print("Observed", error)
PY
exit "$status"
