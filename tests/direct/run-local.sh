#!/usr/bin/env bash
# Run against an already started loopback Agave test validator, never an external chain.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root/work/upstream"
tmp=$(mktemp -d "$PWD/.direct.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
openssl req -nodes -x509 -newkey rsa:2048 -keyout "$tmp/server.key" -out "$tmp/server.crt" -days 1 -subj '/CN=localhost' -addext 'subjectAltName=IP:127.0.0.1' >/dev/null 2>&1
node_modules/.bin/esbuild "$root/tests/direct/local.ts" --bundle --platform=node --format=esm --packages=external --outfile="$tmp/check.mjs" --log-level=error
NODE_EXTRA_CA_CERTS="$tmp/server.crt" node "$tmp/check.mjs" "$tmp"
