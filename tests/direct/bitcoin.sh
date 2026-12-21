#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root/work/upstream"
tmp=$(mktemp -d "$PWD/.btc-test.XXXXXXXX")
cli="$tmp/bitcoin-29.0/bin/bitcoin-cli"
cleanup() {
  if [[ -s $tmp/chain/regtest/bitcoind.pid ]]; then
    "$cli" -regtest -datadir="$tmp/chain" stop >/dev/null || return 1
    for _ in {1..30}; do
      [[ -e $tmp/chain/regtest/bitcoind.pid ]] || break
      sleep 1
    done
    [[ ! -e $tmp/chain/regtest/bitcoind.pid ]] || return 1
  fi
  rm -rf -- "$tmp"
}
trap cleanup EXIT
node_modules/.bin/esbuild "$root/tests/direct/bitcoin.ts" --bundle --platform=node --format=esm --packages=external --outfile="$tmp/check.mjs" --log-level=error
cd "$tmp"
curl -fsSL --retry 2 --max-time 90 --proto '=https' --proto-redir '=https' https://bitcoincore.org/bin/bitcoin-core-29.0/bitcoin-29.0-x86_64-linux-gnu.tar.gz -o core.tar.gz
# Matching noncodesigned.SHA256SUMS from bitcoin-core/guix.sigs 29.0 (Sjors and achow101).
echo 'a681e4f6ce524c338a105f214613605bac6c33d58c31dc5135bbc02bc458bb6c  core.tar.gz' | sha256sum -c -
tar -xzf core.tar.gz bitcoin-29.0/bin/bitcoind bitcoin-29.0/bin/bitcoin-cli
mkdir chain
bitcoin-29.0/bin/bitcoind -regtest -datadir="$tmp/chain" -daemonwait -txindex -listen=0 -connect=0 -networkactive=0 -disablewallet -dnsseed=0
node "$tmp/check.mjs" regtest "$cli" "$tmp/chain"
node "$tmp/check.mjs" read "$tmp"
