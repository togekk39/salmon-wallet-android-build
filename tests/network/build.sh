#!/usr/bin/env bash
# This UI-only client has no networking permission. The separate MWA test
# still compiles and runs the full Solana Mobile client in its own job.
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${SMOKE_RUNNER:-} == github-hosted &&
   ${RUNNER_OS:-} == Linux && ${RUNNER_ARCH:-} == X64 && ${CHANNEL:-} == mwa-test ]]
root=$PWD
tmp=$(mktemp -d "${RUNNER_TEMP:?}/rpc-client.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
tools="${ANDROID_HOME:?}/build-tools/37.0.0"
api="$ANDROID_HOME/platforms/android-37.0/android.jar"
src="$root/tests/mwa-client/app/src/main/java/io/github/togekk39/mwaclient"
out="$root/work/rpc-client.apk"
[[ ! -e $out && ! -L $out ]]
mkdir -p "$root/work"
cd "$tmp"
mkdir classes
javac --release 11 -classpath "$api" -d classes "$src"/{LockProbe,ImportVector}.java
"$tools/d8" --min-api 31 --lib "$api" --output . classes/io/github/togekk39/mwaclient/*.class
"$tools/aapt2" link --manifest "$root/tests/network/AndroidManifest.xml" -I "$api" \
  --min-sdk-version 31 --target-sdk-version 36 -o client.apk
zip -q client.apk classes.dex
"$tools/zipalign" -f 4 client.apk aligned.apk
openssl req -new -newkey rsa:2048 -nodes -x509 -days 1 -subj '/CN=Disposable UI only' \
  -keyout ephemeral.pem -out cert.pem 2>/dev/null
openssl pkcs8 -topk8 -nocrypt -in ephemeral.pem -outform DER -out ephemeral.pk8
"$tools/apksigner" sign --key ephemeral.pk8 --cert cert.pem --v4-signing-enabled false --out "$out" aligned.apk
"$tools/apksigner" verify "$out"
"$tools/aapt" dump permissions "$out" > permissions.txt
if grep -q 'uses-permission' permissions.txt; then exit 1; fi
echo "PASS built independent network UI inspector without Android permissions"
