#!/usr/bin/env bash
# A fresh test ledger, no personal keys, no mainnet or public faucet.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd)
temp=$(mktemp -d)
# shellcheck disable=SC2329
cleanup() {
  if [[ -n ${validator:-} ]]; then
    kill "$validator" 2>/dev/null || true
    wait "$validator" || true
  fi
  rm -rf -- "$temp"
}
trap cleanup EXIT
cd "$temp"
curl -fsSL --max-time 180 --retry 2 --proto '=https' --proto-redir '=https' https://github.com/anza-xyz/agave/releases/download/v4.5.0/solana-release-x86_64-unknown-linux-gnu.tar.bz2 -o agave.tbz
echo 'cac2dbc6ac279d0742baa5750d6ce09fded5fbac18409afce862ff97b56ceb5f  agave.tbz' | sha256sum -c -
tar -xjf agave.tbz solana-release/bin/solana-test-validator
solana-release/bin/solana-test-validator --version
HOME="$temp" SOLANA_METRICS_CONFIG="" RAYON_NUM_THREADS=3 solana-release/bin/solana-test-validator \
  --bind-address 127.0.0.1 --rpc-port 18899 --faucet-port 18990 --gossip-port 18992 \
  --ledger "$temp/ledger" --limit-ledger-size 10000 --quiet >validator.log 2>&1 &
validator=$!
for _ in {1..90}; do
  if ! kill -0 "$validator"; then
    grep -Ei 'io_uring|permission denied|unknown argument|memory|cpu|address in use|insufficient|kernel' validator.log | cut -c1-100 | head -3 >&2
    exit 1
  fi
  if [[ $(curl --noproxy 127.0.0.1 -fsS http://127.0.0.1:18899/health 2>/dev/null) == ok ]]; then
    sleep 18
    cd "$root/work/upstream"
    [[ ! -e .v1-test.mjs ]]
    cp "$root/tests/v1/validate.mjs" .v1-test.mjs
    timeout 360 node --no-warnings .v1-test.mjs
    exit 0
  fi
  sleep 1
done
echo "No healthy local Agave RPC" >&2
exit 1
