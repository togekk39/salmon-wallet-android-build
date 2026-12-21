#!/usr/bin/env bash
# Sign two disposable AVD inputs. No release key, upstream checkout or token.
set +x
set -euo pipefail
umask 077
fail() { echo "MWA test signing stopped: $1" >&2; exit 1; }
[[ ${GITHUB_ACTIONS:-} == true && ${SMOKE_RUNNER:-} == github-hosted &&
   ${RUNNER_OS:-} == Linux && ${GITHUB_REPOSITORY:-} == togekk39/salmon-wallet-android-build &&
   ${CHANNEL:-} == mwa-test && ! -e work/upstream ]] || fail 'unexpected job'
for variable in GH_TOKEN GITHUB_TOKEN ANDROID_KEYSTORE_BASE64 ANDROID_KEYSTORE_PASSWORD ANDROID_KEY_ALIAS ANDROID_KEY_PASSWORD; do
  [[ ! -v $variable ]] || fail 'unexpected credentials'
done
pkg='io.github.togekk39.salmonwallet.mwatest'
[[ ${PIN:?} =~ ^[a-f0-9]{40}$ && ${VERSION:?} =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${CODE:?} =~ ^[1-9][0-9]{0,9}$ ]]
jq -e --arg pin "$PIN" --arg pkg "$pkg" --arg version "$VERSION" --argjson code "$CODE" '
  .repository == "Salmon-HQ/salmon-wallet-frontend" and .sha == $pin and
  .applicationId == $pkg and .version == $version and .versionCode == $code and .upgradeVersionCode == ($code + 1)
' config/mwa-test.json >/dev/null
python3 -I -c 'import sys; sys.path.insert(0,"scripts"); from provenance import read_tools; read_tools()'
private=$(mktemp -d "${RUNNER_TEMP:?}/mwa-key.XXXXXXXX")
trap 'rm -rf -- "$private"' EXIT
out=work/mwa-signed
mkdir "$out"
file=first.apk
next=$((CODE+1))
verify=(python3 -I scripts/verify-apk.py)
"${verify[@]}" mwa-unsigned work/input/unsigned.apk "$pkg" "$VERSION" "$CODE" > "$private/input.json"
"${verify[@]}" mwa-unsigned work/upgrade/upgrade.apk "$pkg" "$VERSION" "$next" > "$private/next.json"
export MWA_KEY_PASS
MWA_KEY_PASS=$(openssl rand -hex 32)
keytool -genkeypair -keystore "$private/key.p12" -storetype PKCS12 -alias mwatest \
  -keyalg RSA -keysize 3072 -validity 3650 -dname 'CN=Unofficial MWA integration test only' \
  -storepass:env MWA_KEY_PASS -keypass:env MWA_KEY_PASS >/dev/null 2>&1 || fail 'key generation'
cert=$(keytool -exportcert -keystore "$private/key.p12" -alias mwatest -storepass:env MWA_KEY_PASS |
  sha256sum | cut -d' ' -f1)
"${ANDROID_HOME:?}/build-tools/37.0.0/apksigner" sign --ks "$private/key.p12" \
  --ks-pass env:MWA_KEY_PASS --key-pass env:MWA_KEY_PASS --ks-key-alias mwatest \
  --v4-signing-enabled false --out "$out/$file" work/input/unsigned.apk
"${ANDROID_HOME:?}/build-tools/37.0.0/apksigner" sign --ks "$private/key.p12" \
  --ks-pass env:MWA_KEY_PASS --key-pass env:MWA_KEY_PASS --ks-key-alias mwatest \
  --v4-signing-enabled false --out "$out/second.apk" work/upgrade/upgrade.apk
unset MWA_KEY_PASS
rm -f -- "$private/key.p12"
"${verify[@]}" mwa-signed "$out/$file" "$pkg" "$VERSION" "$CODE" "$cert" > "$private/output.json"
"${verify[@]}" mwa-signed "$out/second.apk" "$pkg" "$VERSION" "$next" "$cert" > "$private/second.json"
for item in input:output next:second; do
  jq -e -n --slurpfile a "$private/${item%:*}.json" --slurpfile b "$private/${item#*:}.json" \
    '($a[0] | del(.sha256,.certificateSha256)) == ($b[0] | del(.sha256,.certificateSha256))' >/dev/null
done
(cd "$out" && sha256sum first.apk second.apk > SHA256SUMS.txt)
echo 'Verified two release APKs with the same emulator-only signature'
