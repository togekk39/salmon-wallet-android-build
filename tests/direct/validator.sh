#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd)
temp=$(mktemp -d)
# shellcheck disable=SC2329  # Registered as an EXIT trap, including on early validator failure.
cleanup() {
  if [[ -n ${validator:-} ]]; then
    kill "$validator" 2>/dev/null || true
    wait "$validator" || true
  fi
  rm -rf -- "$temp"
}
trap cleanup EXIT
cd "$temp"
curl -fsSL --max-time 150 --retry 2 --proto '=https' --proto-redir '=https' https://github.com/anza-xyz/agave/releases/download/v2.3.13/solana-release-x86_64-unknown-linux-gnu.tar.bz2 -o agave.tbz
echo 'c43539ebdf6942472e8b87635d6ea55f428a51e3d0219f7b6f720fc6b19fade0  agave.tbz' | sha256sum -c -
tar -xjf agave.tbz solana-release/bin/solana-test-validator
if [[ ${ISSUER_FORK:-} == true ]]; then
  cd "$root/work/upstream"
  node_modules/.bin/esbuild ../../tests/chain/issuer.ts --bundle --platform=node --format=esm --packages=external \
    --outfile=.direct-issuer.mjs --log-level=error
  timeout 260 node .direct-issuer.mjs "$temp"
  exit 0
fi
programs=()
if [[ ${METADATA_TEST:-} == true ]]; then
  # Only on the disposable local Solana test validator. Never distribute a BPF binary.
  python3 -I "$root/scripts/check-metadata-program.py" "$temp/token-metadata.so"
  python3 -I "$root/scripts/check-metadata-program.py" --compressed "$temp"
  programs=(--bpf-program metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s "$temp/token-metadata.so"
            --bpf-program BGUMAp9Gq7iTEuizy4pqaxsTyUCBK68MDfK752saRPUY "$temp/bubblegum.so"
            --bpf-program cmtDvXumGCrqC1Age74AVPhSRVXJMd8PJS91L8KbNCK "$temp/compression.so"
            --bpf-program noopb9bkMVfRPU8AsbpTUg8AQkHtKwMYZiFUjNRtMmV "$temp/noop.so")
fi
HOME="$temp" SOLANA_METRICS_CONFIG="" RAYON_NUM_THREADS=3 solana-release/bin/solana-test-validator \
 "${programs[@]}" --bind-address 127.0.0.1 --rpc-port 18899 --faucet-port 18990 --gossip-port 18992 \
 --ledger "$temp/av-ledger" --limit-ledger-size 10000 --quiet >validator.log 2>&1 &
validator=$!
for _ in {1..60}; do
  kill -0 "$validator"
  if [[ $(curl --noproxy 127.0.0.1 -fsS http://127.0.0.1:18899/health 2>/dev/null) == ok ]]; then
    # Wait for a finalized blockhash before timing a real payment.
    sleep 18
    if [[ ${DIRECT_MEASURE:-} == true ]]; then
      cd "$root"
      bash tests/chain/esplora.sh
    elif [[ ${DIRECT_LOCAL:-} == true ]]; then
      cd "$root"
      bash tests/ledger/run.sh
    else
      bash "$root/tests/direct/run-local.sh"
    fi
    exit 0
  fi
  sleep 1
done
echo "Agave health unavailable" >&2
exit 1
