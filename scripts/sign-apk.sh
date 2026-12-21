#!/usr/bin/env bash
# Run only on a fresh signing runner after the caller validates the artifact binding.
set +x
set -euo pipefail
umask 077
if [[ $# != 6 ]]; then
  echo 'usage: sign-apk.sh unsigned.apk signed.apk package version code cert-sha256' >&2
  exit 2
fi
: "${ANDROID_HOME:?missing Android SDK}"
: "${ANDROID_KEYSTORE_BASE64:?missing keystore}" "${ANDROID_KEY_ALIAS:?missing key alias}"
: "${ANDROID_KEYSTORE_PASSWORD:?missing keystore password}" "${ANDROID_KEY_PASSWORD:?missing key password}"
# Pass sensitive inputs only to the commands that need them.
export -n ANDROID_KEYSTORE_BASE64 ANDROID_KEY_ALIAS ANDROID_KEYSTORE_PASSWORD ANDROID_KEY_PASSWORD
[[ $6 =~ ^[a-f0-9]{64}$ && ! -e $2 && ! -L $2 ]] || { echo 'Invalid pin or existing output' >&2; exit 1; }
scripts=$(cd -- "$(dirname -- "$0")" && pwd)
private=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/sign.XXXXXXXX")
trap 'rm -rf -- "$private"' EXIT
cp -- "$1" "$private/unsigned.apk"
python3 -I "$scripts/verify-apk.py" unsigned "$private/unsigned.apk" "$3" "$4" "$5" >/dev/null

printf '%s' "$ANDROID_KEYSTORE_BASE64" | base64 --decode > "$private/key"
unset ANDROID_KEYSTORE_BASE64
export ANDROID_KEYSTORE_PASSWORD
fingerprint=$(keytool -exportcert -keystore "$private/key" -alias "$ANDROID_KEY_ALIAS" \
  -storepass:env ANDROID_KEYSTORE_PASSWORD 2>/dev/null | sha256sum)
if [[ ${fingerprint%% *} != "$6" ]]; then
  echo 'Keystore certificate does not match approved pin' >&2
  exit 1
fi
export ANDROID_KEY_PASSWORD
"$ANDROID_HOME/build-tools/37.0.0/apksigner" sign --ks "$private/key" --ks-key-alias "$ANDROID_KEY_ALIAS" \
  --ks-pass env:ANDROID_KEYSTORE_PASSWORD --key-pass env:ANDROID_KEY_PASSWORD \
  --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
  --v4-signing-enabled false --out "$private/signed.apk" "$private/unsigned.apk" >/dev/null 2>&1 \
  || { echo 'APK signing failed' >&2; exit 1; }
unset ANDROID_KEY_PASSWORD ANDROID_KEYSTORE_PASSWORD ANDROID_KEY_ALIAS
result=$(python3 -I "$scripts/verify-apk.py" signed "$private/signed.apk" "$3" "$4" "$5" "$6")
set -C
cat "$private/signed.apk" > "$2"
printf '%s\n' "$result"
