#!/usr/bin/env bash
# Bitcoin Core and the actual mempool/electrs Esplora API share one network
# namespace with only loopback. Never publish Bitcoin RPC or copy the cookie.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd)
if [[ ${DIRECT_BTC:-} == true ]]; then
  cd "$root"
else
  cd "$root/work/upstream"
fi
tmp=$(mktemp -d "$PWD/.esplora.XXXXXXXX")
core=bitcoin/bitcoin@sha256:f91619a454c94e94b6a2ccfe9d0e1895ea790e71a97a8e0de879421164adc10a
esplora=mempool/electrs@sha256:678b3ac97540466a0486ae434a4198ea06f2d1d92527afaf54a38b0839195849
cleanup() {
  if [[ -n ${index:-} ]]; then docker stop -t 5 "$index" >/dev/null 2>&1 || true; fi
  if [[ -n ${daemon:-} ]]; then docker stop -t 12 "$daemon" >/dev/null 2>&1 || true; fi
  rm -rf -- "$tmp"
}
trap cleanup EXIT
opts=(--rm -d --cap-drop ALL --read-only --security-opt no-new-privileges --memory=1g --pids-limit=192)
data=/home/bitcoin/.bitcoin
daemon=$(docker run "${opts[@]}" --network none --entrypoint bitcoind "$core" \
  -datadir="$data" -regtest -txindex -disablewallet -listen=0 -networkactive=0 -dnsseed=0 \
  -connect=0 -server -printtoconsole -par=2 -dbcache=32)
[[ $daemon =~ ^[0-9a-f]{64}$ ]]
cli=(docker exec "$daemon" bitcoin-cli -regtest -datadir="$data")
"${cli[@]}" -rpcwait -rpcwaittimeout=30 getblockchaininfo | jq -e '.chain == "regtest"' >/dev/null
[[ $("${cli[@]}" getconnectioncount) == 0 ]]
echo "PASS Bitcoin Core 29 regtest isolated, no external interfaces"
index=$(docker run "${opts[@]}" --network "container:$daemon" --volumes-from "$daemon:ro" \
  --tmpfs /tmp:rw,nosuid,nodev,size=256m "$esplora" --network regtest --daemon-dir "$data" \
  --db-dir /tmp/db --jsonrpc-import --http-addr 127.0.0.1:3002 --daemon-rpc-addr 127.0.0.1:18443)
[[ $index =~ ^[0-9a-f]{64}$ ]]
for n in {1..40}; do
  if docker exec "$daemon" bash -c 'true >/dev/tcp/127.0.0.1/3002' 2>/dev/null; then break; fi
  if [[ $(docker inspect --format '{{.State.Running}}' "$index") != true || $n == 40 ]]; then
    echo "Esplora failed to start" >&2
    exit 1
  fi
  sleep 1
done
if [[ ${DIRECT_MEASURE:-} == true ]]; then
  [[ ${DIRECT_BTC:-} != true && ${METADATA_TEST:-} == true ]]
  BTC_TEST_CORE="$daemon" bash "$root/tests/shared/measure.sh"
  [[ $("${cli[@]}" getconnectioncount) == 0 ]]
  exit 0
fi
if [[ ${DIRECT_BTC:-} == true ]]; then
  BTC_TEST_CORE="$daemon" bash tests/ledger/run.sh
  [[ $("${cli[@]}" getconnectioncount) == 0 ]]
  exit 0
fi
node_modules/.bin/esbuild "$root/tests/chain/esplora.ts" --bundle --platform=node --format=esm --packages=external --outfile="$tmp/run.mjs" --log-level=error
openssl req -nodes -x509 -newkey rsa:2048 -keyout "$tmp/server.key" -out "$tmp/server.crt" -days 1 -subj '/CN=localhost' -addext 'subjectAltName=IP:127.0.0.1' >/dev/null 2>&1
NODE_EXTRA_CA_CERTS="$tmp/server.crt" timeout 200 node "$tmp/run.mjs" "$tmp" "$daemon"
[[ $("${cli[@]}" getconnectioncount) == 0 ]]
