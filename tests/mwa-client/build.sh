#!/usr/bin/env bash
# Build a disposable dApp on the GitHub-hosted test runner. Never distribute this APK.
set +x
set -euo pipefail
umask 077
cd "$(dirname -- "$0")/../.."
[[ ${GITHUB_ACTIONS:-} == true && ${SMOKE_RUNNER:-} == github-hosted &&
   ${RUNNER_OS:-} == Linux && ${RUNNER_ARCH:-} == X64 ]] || {
  echo 'The signed MWA client requires an ephemeral hosted Android runner' >&2
  exit 1
}
for name in GH_TOKEN GITHUB_TOKEN ANDROID_KEYSTORE_BASE64 ANDROID_KEYSTORE_PASSWORD ANDROID_KEY_ALIAS ANDROID_KEY_PASSWORD; do
  [[ ! -v $name ]] || { echo 'Unexpected credentials in MWA client job' >&2; exit 1; }
done

tmp=$(mktemp -d "${RUNNER_TEMP:?}/mwa-client.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
export ANDROID_USER_HOME="$tmp/android"
mkdir "$ANDROID_USER_HOME"
version=$(jq -er '.gradle' config/toolchain.json)
digest=$(sed -n 's/^+distributionSha256Sum=//p' patches/02-unsigned.patch)
[[ $version == 9.4.1 && $digest =~ ^[0-9a-f]{64}$ ]]
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
  --retry 3 --connect-timeout 20 --max-time 240 \
  "https://services.gradle.org/distributions/gradle-$version-bin.zip" -o "$tmp/gradle.zip"
printf '%s  %s\n' "$digest" "$tmp/gradle.zip" | sha256sum --check --strict
unzip -q "$tmp/gradle.zip" -d "$tmp"
"$tmp/gradle-$version/bin/gradle" -p tests/mwa-client --no-daemon --max-workers=2 :app:clean :app:assembleDebug
output=tests/mwa-client/app/build/outputs/apk/debug
tools="${ANDROID_HOME:?}/build-tools/37.0.0"
inputs=("$output"/*.apk)
[[ ${#inputs[@]} == 1 && -s ${inputs[0]} ]]
"$tools/zipalign" -f 4 "${inputs[0]}" "$tmp/aligned.apk"
openssl req -new -newkey rsa:2048 -nodes -x509 -days 1 -subj '/CN=Disposable MWA debug client' \
  -keyout "$tmp/key.pem" -out "$tmp/cert.pem" 2>/dev/null
openssl pkcs8 -topk8 -nocrypt -in "$tmp/key.pem" -outform DER -out "$tmp/key.pk8"
"$tools/apksigner" sign --key "$tmp/key.pk8" --cert "$tmp/cert.pem" --v4-signing-enabled false \
  --out "$output/app-debug.apk" "$tmp/aligned.apk"
"$tools/apksigner" verify "$output/app-debug.apk"
echo 'Built the standalone MWA test client with a disposable Android debug identity'
