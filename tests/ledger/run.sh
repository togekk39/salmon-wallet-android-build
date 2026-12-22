#!/usr/bin/env bash
# Called only after the isolated validator has produced finalized blocks.
set -euo pipefail
umask 077
[[ ${DIRECT_LOCAL:-} == true && ${DIRECT_PAYMENT:-} == true && ${DIRECT_TRAFFIC:-} == true &&
   ${GITHUB_ACTIONS:-} == true && ${SMOKE_RUNNER:-} == github-hosted &&
   ( ${GITHUB_REF:-} == refs/heads/codex/direct-rpc || ( ${GITHUB_REF:-} == refs/heads/main && ${GITHUB_REPOSITORY:-} == togekk39/salmon-wallet-android-build && ${CODE:-0} -ge 11 ) ) && ${CHANNEL:-} == mwa-test ]]
export LEDGER_DIR LEDGER_GENESIS
LEDGER_DIR=$(mktemp -d "${RUNNER_TEMP:?}/local-ledger.XXXXXXXX")
cleanup() {
  if [[ -n ${server:-} ]]; then
    kill "$server" 2>/dev/null || true
    wait "$server" || true
  fi
  rm -rf -- "$LEDGER_DIR"
}
trap cleanup EXIT
bash tests/ledger/prepare.sh tls
python3 -I tests/ledger/serve.py "$LEDGER_DIR" &
server=$!
if [[ ${DIRECT_BTC:-} == true ]]; then
  for _ in {1..30}; do [[ -s "$LEDGER_DIR/local-counts" ]] && break; sleep 0.2; done
  sleep 1
  python3 -I tests/ledger/bitcoin.py prepare
  if [[ ${CHECK_FIXTURE:-} != true ]]; then
    if [[ ${DIRECT_BTC_MIGRATION:-} == true ]]; then
      scripts/emulator-smoke.sh work/mwa-signed/first.apk
    else
      scripts/emulator-smoke.sh work/mwa-signed/second.apk
    fi
  fi
  exit 0
fi
genesis() {
  curl --noproxy 127.0.0.1 --max-time 5 --retry 3 --retry-connrefused --cacert "$LEDGER_DIR/ca.pem" -fsS \
    -H 'Content-Type: application/json' -d '{"id":1,"method":"getGenesisHash","jsonrpc":"2.0","params":[]}' "$1" |
    jq -er '.result'
}
LEDGER_GENESIS=$(genesis http://127.0.0.1:18899/)
[[ $LEDGER_GENESIS =~ ^[1-9A-HJ-NP-Za-km-z]{32,44}$ ]]
[[ $(genesis https://127.0.0.1:18898/) == "$LEDGER_GENESIS" ]]
echo "PASS local TLS ledger identity matches the private validator"
if [[ ${CHECK_FIXTURE:-} == true ]]; then
  NODE_EXTRA_CA_CERTS="$LEDGER_DIR/ca.pem" node tests/devnet/local-roundtrip.mjs
else
  scripts/emulator-smoke.sh work/mwa-signed/second.apk
fi
