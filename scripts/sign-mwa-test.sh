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
case ${MWA_AUTOMATIC:-false} in
  true)
    # The automated candidate is the *destination* of the upgrade. The source
    # is the previous accepted artifact, or a verified rebuild if it expired.
    [[ ${OLD_VERSION:?} =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ${OLD_CODE:?} =~ ^[1-9][0-9]{0,9}$ &&
       -v OLD_DIGEST ]] || fail 'invalid previous build'
    (( OLD_CODE < CODE && CODE <= 2100000000 )) || fail 'invalid upgrade sequence'
    first=work/previous/previous.apk
    second=work/input/unsigned.apk
    first_version=$OLD_VERSION first_code=$OLD_CODE
    second_version=$VERSION second_code=$CODE
    if [[ -n $OLD_DIGEST ]]; then
      [[ $OLD_DIGEST =~ ^[a-f0-9]{64}$ && -f $first && ! -L $first ]] || fail 'invalid previous artifact'
      printf '%s  %s\n' "$OLD_DIGEST" "$first" | sha256sum --check --strict --status - ||
        fail 'previous APK digest mismatch'
    fi
    ;;
  false)
    # A manual run exercises the two releases pinned in the test configuration.
    jq -e --arg pin "$PIN" --arg pkg "$pkg" --arg version "$VERSION" --argjson code "$CODE" '
      .repository == "Salmon-HQ/salmon-wallet-frontend" and .sha == $pin and
      .applicationId == $pkg and .version == $version and .versionCode == $code and .upgradeVersionCode == ($code + 1)
    ' config/mwa-test.json >/dev/null
    first=work/input/unsigned.apk
    second=work/upgrade/upgrade.apk
    first_version=$VERSION first_code=$CODE
    second_version=$VERSION second_code=$((CODE + 1))
    ;;
  *) fail 'invalid test mode' ;;
esac
python3 -I -c 'import sys; sys.path.insert(0,"scripts"); from provenance import read_tools; read_tools()'
private=$(mktemp -d "${RUNNER_TEMP:?}/mwa-key.XXXXXXXX")
trap 'rm -rf -- "$private"' EXIT
out=work/mwa-signed
mkdir "$out"
verify=(python3 -I scripts/verify-apk.py)
"${verify[@]}" mwa-unsigned "$first" "$pkg" "$first_version" "$first_code" > "$private/input.json"
"${verify[@]}" mwa-unsigned "$second" "$pkg" "$second_version" "$second_code" > "$private/next.json"
export MWA_KEY_PASS
MWA_KEY_PASS=$(openssl rand -hex 32)
keytool -genkeypair -keystore "$private/key.p12" -storetype PKCS12 -alias mwatest \
  -keyalg RSA -keysize 3072 -validity 3650 -dname 'CN=Unofficial MWA integration test only' \
  -storepass:env MWA_KEY_PASS -keypass:env MWA_KEY_PASS >/dev/null 2>&1 || fail 'key generation'
cert=$(keytool -exportcert -keystore "$private/key.p12" -alias mwatest -storepass:env MWA_KEY_PASS |
  sha256sum | cut -d' ' -f1)
sign_copy() {
  "${ANDROID_HOME:?}/build-tools/37.0.0/apksigner" sign --ks "$private/key.p12" \
    --ks-pass env:MWA_KEY_PASS --key-pass env:MWA_KEY_PASS --ks-key-alias mwatest \
    --alignment-preserved true --v1-signing-enabled false --v2-signing-enabled true \
    --v3-signing-enabled true --v4-signing-enabled false --out "$2" "$1"
}
sign_copy "$first" "$out/first.apk"
sign_copy "$second" "$out/second.apk"
unset MWA_KEY_PASS
rm -f -- "$private/key.p12"
"${verify[@]}" mwa-signed "$out/first.apk" "$pkg" "$first_version" "$first_code" "$cert" > "$private/output.json"
"${verify[@]}" mwa-signed "$out/second.apk" "$pkg" "$second_version" "$second_code" "$cert" > "$private/second.json"
for item in input:output next:second; do
  jq -e -n --slurpfile a "$private/${item%:*}.json" --slurpfile b "$private/${item#*:}.json" \
    '($a[0] | del(.sha256,.certificateSha256)) == ($b[0] | del(.sha256,.certificateSha256))' >/dev/null
done
(cd "$out" && sha256sum first.apk second.apk > SHA256SUMS.txt)
echo "Verified $first_version ($first_code) to $second_version ($second_code) with the same emulator-only signature"
