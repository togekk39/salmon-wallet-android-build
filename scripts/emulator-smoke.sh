#!/usr/bin/env bash
# Fresh GitHub-hosted job. Caller has already checked the candidate and its hash.
set +x
set -euo pipefail
umask 077

fail() { echo "Emulator smoke failed: $1" >&2; exit 1; }
[[ $# == 1 && -f $1 && ! -L $1 ]] || fail 'expected one unsigned APK'
[[ ${GITHUB_ACTIONS:-} == true && ${SMOKE_RUNNER:-} == github-hosted &&
   ${RUNNER_OS:-} == Linux && ${RUNNER_ARCH:-} == X64 ]] || fail 'requires a fresh hosted Linux x64 job'
for var in GH_TOKEN GITHUB_TOKEN ANDROID_KEYSTORE_BASE64 ANDROID_KEY_ALIAS ANDROID_KEY_PASSWORD ANDROID_KEYSTORE_PASSWORD; do
  [[ ! -v $var ]] || fail 'unexpected token or signing secret in smoke environment'
done
[[ -c /dev/kvm ]] || fail 'KVM unavailable'
if [[ ! -w /dev/kvm ]]; then
  sudo -n setfacl -m "u:$(id -un):rw" /dev/kvm
fi

private=$(mktemp -d "${RUNNER_TEMP:?}/smoke.XXXXXXXX")
export ANDROID_USER_HOME="$private/user" ANDROID_AVD_HOME="$private/avd"
mkdir "$ANDROID_USER_HOME" "$ANDROID_AVD_HOME"
sdk=${ANDROID_HOME:?}
adb="$sdk/platform-tools/adb"
tools="$sdk/build-tools/37.0.0"
image='system-images;android-36;default;x86_64'
pkg='io.github.togekk39.salmonwallet'
device() { timeout 45 "$adb" -s emulator-5560 "$@"; }
cleanup() {
  if [[ -n ${emulator_pid:-} ]]; then
    kill "$emulator_pid" 2>/dev/null || true
  fi
  rm -rf -- "$private"
}
trap cleanup EXIT
trap 'exit 1' INT TERM

echo 'Preparing isolated Android 36 emulator'
"$sdk/cmdline-tools/latest/bin/sdkmanager" --install 'build-tools;37.0.0' emulator "$image"
"$sdk/cmdline-tools/latest/bin/avdmanager" create avd -n smoke -k "$image" <<<no
# Keep every app-controlled string off the Actions command stream.
cp -- "$1" "$private/input.apk"
"$tools/aapt" dump badging "$private/input.apk" > "$private/badging" 2>&1
grep -Fq "package: name='$pkg'" "$private/badging" || fail 'wrong package'
grep -Eq "^native-code: .*'x86_64'" "$private/badging" || fail 'missing x86_64 ABI'
if grep -q '^application-debuggable' "$private/badging"; then fail 'debuggable package'; fi
if "$tools/apksigner" verify "$private/input.apk" > "$private/verify" 2>&1; then
  fail 'input is already signed'
fi
grep -Fq 'ERROR: Missing META-INF/MANIFEST.MF' "$private/verify" || fail 'unexpected APK signature state'

# This throwaway identity exists solely for Android's local install requirement.
export SMOKE_PASS
SMOKE_PASS=$(openssl rand -hex 32)
keytool -genkeypair -alias smoke -keystore "$private/test.p12" -storetype PKCS12 \
  -keyalg RSA -keysize 3072 -validity 1 -dname 'CN=Ephemeral smoke test only' \
  -storepass:env SMOKE_PASS -keypass:env SMOKE_PASS >/dev/null 2>&1 || fail 'temporary key generation'
"$tools/apksigner" sign --ks "$private/test.p12" --ks-pass env:SMOKE_PASS --key-pass env:SMOKE_PASS \
  --v4-signing-enabled false --out "$private/test.apk" "$private/input.apk" >/dev/null 2>&1 ||
  fail 'temporary signing'
unset SMOKE_PASS
rm -f -- "$private/test.p12"

"$adb" start-server
"$sdk/emulator/emulator" -avd smoke -port 5560 -accel on -no-window -no-snapshot \
  -no-boot-anim -noaudio -no-metrics -gpu swiftshader -wipe-data > "$private/emulator.log" 2>&1 &
emulator_pid=$!
deadline=$((SECONDS + 360))
until [[ $(device shell getprop sys.boot_completed 2>/dev/null) == 1 ]]; do
  kill -0 "$emulator_pid" 2>/dev/null || fail 'emulator exited'
  (( SECONDS < deadline )) || fail 'emulator boot timeout'
  sleep 3
done
device shell settings put system screen_off_timeout 1800000
device shell wm dismiss-keyguard
device shell cmd connectivity airplane-mode enable
device shell svc wifi disable
device shell svc data disable
sleep 5

offline() {
  [[ $(device shell settings get global airplane_mode_on) == 1 ]] || fail 'airplane mode not enabled'
  device shell dumpsys connectivity > "$private/network" || fail 'network state unavailable'
  grep -Eq 'Active default network: none([[:space:]]|$)' "$private/network" || fail 'cannot confirm offline state'
}

offline
timeout 180 "$adb" -s emulator-5560 install "$private/test.apk" > "$private/install" 2>&1 || fail 'install'
grep -q '^Success' "$private/install" || fail 'installation not confirmed'
rm -f -- "$private/test.apk"
device logcat -b events -c

check_screen() {
  offline
  device logcat -b events -d -s am_crash:I am_anr:I > "$private/events" || fail 'crash events unavailable'
  if grep -Fq "$pkg" "$private/events"; then fail 'crash or ANR'; fi
  device shell dumpsys activity activities > "$private/activity" || return 1
  grep -E 'topResumedActivity|mResumedActivity' "$private/activity" > "$private/resumed" || return 1
  grep -Fq "$pkg/.MainActivity " "$private/resumed" || return 1
  device shell rm -f /data/local/tmp/smoke.xml || return 1
  device shell uiautomator dump /data/local/tmp/smoke.xml >/dev/null 2>&1 || return 1
  device exec-out cat /data/local/tmp/smoke.xml > "$private/ui" 2>/dev/null || return 1
  if grep -Eiq 'development build|dev(eloper)? menu|expo-dev-launcher|connect to metro|:8081' "$private/ui"; then
    fail 'developer UI detected'
  fi
  # Require rendered React Native onboarding, not only a native splash screen.
  grep -Fq "package=\"$pkg\"" "$private/ui" &&
    grep -Fq 'select-create-button' "$private/ui" &&
    grep -Fq 'select-recover-button' "$private/ui"
}

for launch in first restart; do
  echo "Checking offline launch ($launch)"
  offline
  device shell am start -W -n "$pkg/.MainActivity" > "$private/start" 2>&1 || fail 'launch'
  grep -q '^Status: ok' "$private/start" || fail 'Android did not confirm launch'
  deadline=$((SECONDS + 90))
  until check_screen; do
    (( SECONDS < deadline )) || fail 'foreground onboarding screen unavailable offline'
    sleep 3
  done
  sleep 5
  check_screen || fail 'onboarding screen did not remain in foreground'
  device shell am force-stop "$pkg"
  if device shell pidof "$pkg" >/dev/null; then fail 'process survived force-stop'; fi
done
echo 'PASS emulator offline install, onboarding and cold restart (temporary signature)'
