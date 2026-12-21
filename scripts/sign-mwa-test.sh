#!/usr/bin/env bash
# One installable test identity. No release key, upstream checkout or token.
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
[[ ${PIN:?} =~ ^[a-f0-9]{40}$ && ${VERSION:?} =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${CODE:?} == 1 ]]
jq -e --arg pin "$PIN" --arg pkg "$pkg" --arg version "$VERSION" '
  .repository == "Salmon-HQ/salmon-wallet-frontend" and .sha == $pin and
  .applicationId == $pkg and .version == $version and .versionCode == 1
' config/mwa-test.json >/dev/null
python3 -I -c 'import sys; sys.path.insert(0,"scripts"); from provenance import read_tools; read_tools()'
private=$(mktemp -d "${RUNNER_TEMP:?}/mwa-key.XXXXXXXX")
trap 'rm -rf -- "$private"' EXIT
out=work/mwa-signed
mkdir "$out"
file="salmon-wallet-unofficial-mwa-test-$VERSION-${PIN:0:12}.apk"
verify=(python3 -I scripts/verify-apk.py)
"${verify[@]}" mwa-unsigned work/input/unsigned.apk "$pkg" "$VERSION" "$CODE" > "$private/input.json"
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
unset MWA_KEY_PASS
rm -f -- "$private/key.p12"
"${verify[@]}" mwa-signed "$out/$file" "$pkg" "$VERSION" "$CODE" "$cert" > "$private/output.json"
jq -e -n --slurpfile a "$private/input.json" --slurpfile b "$private/output.json" \
  '($a[0] | del(.sha256,.certificateSha256)) == ($b[0] | del(.sha256,.certificateSha256))' >/dev/null
jq --arg source "$PIN" --arg recipe "$GITHUB_SHA" --arg filename "$file" \
  --arg unsigned "$(jq -r .sha256 "$private/input.json")" \
  --arg url "https://github.com/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" \
  --slurpfile tools work/input/tools.json \
  '. + {upstream:"Salmon-HQ/salmon-wallet-frontend", sha:$source, recipe_sha:$recipe,
        run_url:$url, filename:$filename, unsigned_sha256:$unsigned, tools:$tools[0],
        channel:"mwa-test", stable:false, updatable:false, real_funds:false}' \
  "$private/output.json" > "$out/test-info.json"
(cd "$out" && sha256sum "$file" test-info.json > SHA256SUMS.txt)
cat "$out/test-info.json"
{
  echo '## Unofficial MWA test only'
  echo 'Use an isolated test device, never a real wallet. A new build has a different test key.'
  echo 'This APK cannot update the official or stable app. Check endpoint warnings below.'
  echo
  sed 's/^/    /' "$out/test-info.json"
} >> "$GITHUB_STEP_SUMMARY"
