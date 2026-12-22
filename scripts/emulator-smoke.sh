#!/usr/bin/env bash
# Fresh GitHub-hosted job. MWA takes a verified test APK, other channels an unsigned pair.
set +x
set -euo pipefail
umask 077

fail() { echo "Emulator smoke failed: $1" >&2; exit 1; }
if [[ ${CHANNEL:-} == mwa-test ]]; then
  [[ $# == 1 && -f $1 && ! -L $1 ]] || fail 'expected one signed MWA test APK'
  pkg=io.github.togekk39.salmonwallet.mwatest
else
  [[ $# == 2 && -f $1 && ! -L $1 && -f $2 && ! -L $2 ]] || fail 'expected candidate and upgrade APK'
  [[ ${CODE:?} =~ ^[1-9][0-9]{0,9}$ ]] || fail 'expected code'
  next=$((CODE + 1))
  pkg=io.github.togekk39.salmonwallet
fi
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
export PATH="$sdk/platform-tools:$PATH"
adb="$sdk/platform-tools/adb"
tools="$sdk/build-tools/37.0.0"
image='system-images;android-36;default;x86_64'
options=()
if [[ ${DIRECT_LOCAL:-} == true ]]; then
  [[ ${DIRECT_PAYMENT:-} == true && ${DIRECT_TRAFFIC:-} == true &&
     ${CHANNEL:-} == mwa-test && ( ${GITHUB_REF:-} == refs/heads/codex/direct-rpc || ( ${GITHUB_REF:-} == refs/heads/main && ${GITHUB_REPOSITORY:-} == togekk39/salmon-wallet-android-build && ${CODE:-0} -ge 11 ) ) ]] || fail 'local AVD settings'
  image='system-images;android-33;default;x86_64'
  options=(-writable-system)
fi
device() { timeout 45 "$adb" -s emulator-5560 "$@"; }
cleanup() {
  # The emulator writes AVD state during shutdown. Reap the child before
  # deleting its private directory, even when an assertion has failed.
  if [[ -n ${catalog_pid:-} ]]; then
    kill "$catalog_pid" 2>/dev/null || true
    wait "$catalog_pid" 2>/dev/null || true
  fi
  if [[ -n ${emulator_pid:-} ]]; then
    if kill -0 "$emulator_pid" 2>/dev/null; then
      device emu kill >/dev/null 2>&1 || kill "$emulator_pid" 2>/dev/null || true
      if ! timeout 60 tail --pid="$emulator_pid" -f /dev/null; then
        echo 'AVD shutdown timeout' >&2
        kill -KILL "$emulator_pid" 2>/dev/null || true
        wait "$emulator_pid" 2>/dev/null || true
        rm -rf -- "$private"
        exit 1
      fi
    fi
    wait "$emulator_pid" 2>/dev/null || true
  fi
  rm -rf -- "$private"
}
trap cleanup EXIT
trap 'exit 1' INT TERM

echo "Preparing isolated emulator $image"
"$sdk/cmdline-tools/latest/bin/sdkmanager" --install 'build-tools;37.0.0' emulator "$image"
"$sdk/cmdline-tools/latest/bin/avdmanager" create avd -n smoke -k "$image" <<<no
if [[ ${DIRECT_LOCAL:-} == true ]]; then
  config="$ANDROID_AVD_HOME/smoke.avd/config.ini"
  sed -i '/^hw.lcd.\(width\|height\|density\)[ =]/d' "$config"
  printf '%s\n' 'hw.lcd.width=1080' 'hw.lcd.height=2640' 'hw.lcd.density=320' >> "$config"
fi
if [[ ${DIRECT_BIOMETRIC:-} == true ]]; then
  [[ ${DIRECT_TRAFFIC:-} == true && ${CHANNEL:-} == mwa-test && ( ${GITHUB_REF:-} == refs/heads/codex/direct-rpc || ( ${GITHUB_REF:-} == refs/heads/main && ${GITHUB_REPOSITORY:-} == togekk39/salmon-wallet-android-build && ${CODE:-0} -ge 11 ) ) ]] || fail 'biometric test image'
  sed -i '/^hw.fingerprint/d' "$ANDROID_AVD_HOME/smoke.avd/config.ini"
  echo 'hw.fingerprint=yes' >> "$ANDROID_AVD_HOME/smoke.avd/config.ini"
fi
if [[ ${CHANNEL:-} == mwa-test ]]; then
  # Install only the pair whose hashes and signatures this job has verified.
  (cd work/mwa-signed && sha256sum --check --strict SHA256SUMS.txt)
  cp -- "$1" "$private/test.apk"
else
  # The candidate was verified by candidate.py in this same job.
  python3 -I scripts/verify-apk.py candidate "$2" "$pkg" "${VERSION:?}" "$next" >/dev/null
  cp -- "$1" "$private/input.apk"
  cp -- "$2" "$private/higher.apk"

  # This throwaway identity exists solely for Android's local install requirement.
  export SMOKE_PASS
  SMOKE_PASS=$(openssl rand -hex 32)
  keytool -genkeypair -alias smoke -keystore "$private/test.p12" -storetype PKCS12 \
    -keyalg RSA -keysize 3072 -validity 1 -dname 'CN=Ephemeral smoke test only' \
    -storepass:env SMOKE_PASS -keypass:env SMOKE_PASS >/dev/null 2>&1 || fail 'temporary key generation'
  sign_for_test() {
    local src=$1 target=$2
    "$tools/apksigner" sign --ks "$private/test.p12" --ks-pass env:SMOKE_PASS --key-pass env:SMOKE_PASS \
      --v4-signing-enabled false --out "$target.apk" "$src" >/dev/null 2>&1 || fail 'temporary signing'
    "$tools/apksigner" verify --verbose --print-certs "$target.apk" > "$target.verify" 2>&1 || fail 'test signature'
    grep -Fxq 'Number of signers: 1' "$target.verify" || fail 'unexpected signer count'
    sed -nE 's/^V3.0 Signer: certificate SHA-256 digest: ([0-9a-f]{64})$/\1/p' "$target.verify" > "$target.cert"
    [[ $(wc -c < "$target.cert") == 65 ]] || fail 'temporary certificate fingerprint'
  }
  sign_for_test "$private/input.apk" "$private/test"
  sign_for_test "$private/higher.apk" "$private/upgrade"
  cmp -s "$private/test.cert" "$private/upgrade.cert" || fail 'different test identities'
  unset SMOKE_PASS
  rm -f -- "$private/test.p12"
fi

"$adb" start-server
"$sdk/emulator/emulator" -avd smoke -port 5560 -accel on -no-window -no-snapshot \
  "${options[@]}" -no-boot-anim -noaudio -no-metrics -gpu swiftshader -wipe-data > "$private/emulator.log" 2>&1 &
emulator_pid=$!
deadline=$((SECONDS + 360))
until [[ $(device shell getprop sys.boot_completed 2>/dev/null) == 1 ]]; do
  kill -0 "$emulator_pid" 2>/dev/null || fail 'emulator exited'
  (( SECONDS < deadline )) || fail 'emulator boot timeout'
  sleep 3
done
if [[ ${DIRECT_LOCAL:-} == true ]]; then
  bash tests/ledger/prepare.sh avd
  device unroot
  device wait-for-device
  device shell wm size 1080x2400
  device shell wm density 320
  device shell input keyevent KEYCODE_WAKEUP
fi
device shell settings put system screen_off_timeout 1800000
device shell wm dismiss-keyguard
device shell cmd connectivity airplane-mode enable
device shell svc wifi disable
device shell svc data disable
# Android can briefly bring the virtual modem online late during boot.
# Require five consecutive isolated samples before installing anything.
stable=0
for _ in {1..75}; do
  device shell dumpsys connectivity > "$private/network" || fail 'network state unavailable'
  if grep -Eq 'Active default network: none([[:space:]]|$)' "$private/network" &&
      [[ $(device shell settings get global airplane_mode_on) == 1 ]]; then
    stable=$((stable + 1))
    if (( stable >= 5 )); then break; fi
  else
    stable=0
    device shell cmd connectivity airplane-mode enable
    device shell svc wifi disable
    device shell svc data disable
  fi
  sleep 1
done
(( stable >= 5 )) || fail 'initial offline state did not stabilize'
echo 'PASS emulator stayed offline for five samples before installation'

offline() {
  [[ $(device shell settings get global airplane_mode_on) == 1 ]] || fail 'airplane mode not enabled'
  device shell dumpsys connectivity > "$private/network" || fail 'network state unavailable'
  grep -Eq 'Active default network: none([[:space:]]|$)' "$private/network" || fail 'cannot confirm offline state'
}

offline
if [[ ${DIRECT_BIOMETRIC:-} == true ]]; then
  python3 -I tests/biometric/enroll.py
  offline
fi
timeout 180 "$adb" -s emulator-5560 install "$private/test.apk" > "$private/install" 2>&1 || fail 'install'
grep -q '^Success' "$private/install" || fail 'installation not confirmed'
rm -f -- "$private/test.apk"
device logcat -b events -c

check_screen() {
  offline
  device logcat -b events -d -s am_crash:I am_anr:I > "$private/events" || fail 'crash events unavailable'
  if grep -Fq "$pkg" "$private/events"; then fail 'crash or ANR'; fi
  device shell dumpsys activity activities > "$private/activity" || return 1
  device shell dumpsys window > "$private/window" || return 1
  # Android 13 uses mFocusedApp in the display section. Later releases
  # report topResumedActivity. Match complete components, never substrings.
  grep -Eh '(^|[[:space:]])(topResumedActivity|m?ResumedActivity|mCurrentFocus|mFocusedApp)[[:space:]:=]' "$private/activity" "$private/window" > "$private/resumed" || return 1
  grep -Eq "[[:space:]]${pkg//./\\.}/(${pkg//./\\.})?\\.MainActivity[[:space:]}]" "$private/resumed" || return 1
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
    if (( SECONDS >= deadline )); then
      echo "Offline launch diagnostics (before account creation)"
      device shell dumpsys window > "$private/window"
      for source in activity window resumed ui; do
        if [[ -s "$private/$source" ]]; then echo "Collected $source"; fi
      done
      if [[ -s $private/resumed ]]; then
        grep -Eo '(topResumedActivity|m?ResumedActivity|mFocusedApp|mCurrentFocus|io\.github\.togekk39\.salmonwallet\.mwatest|[.]MainActivity|[.]MwaActivity|[/])' "$private/resumed" | sort | uniq -c || true
      fi
      device shell uiautomator dump /data/local/tmp/smoke.xml >/dev/null 2>&1 || true
      device exec-out cat /data/local/tmp/smoke.xml > "$private/ui" 2>/dev/null || true
      if device shell pidof "$pkg" >/dev/null; then echo "Wallet process alive"; fi
      for field in "$pkg" 'MainActivity' 'permissioncontroller' 'Launcher' 'SystemUI' 'Keyguard' 'Settings' 'ResolverActivity'; do
        if grep -Fq "$field" < <(grep -E 'ResumedActivity|mCurrentFocus=|mFocusedApp=' "$private/activity" "$private/window"); then echo "Focus marker $field"; fi
      done
      for field in 'Permission Denial' 'UnsatisfiedLinkError' 'AppErrorDialog' 'Fatal signal' 'not responding' 'ReactNativeJS' 'FATAL EXCEPTION' 'NoClassDefFoundError'; do
        if grep -Fq "$field" < <(device logcat -d -t 2500); then echo "Log marker $field"; fi
      done
      for field in topResumedActivity mResumedActivity ResumedActivity 'mFocusedApp='; do
        if grep -Fq "$pkg/.MainActivity " < <(grep -F "$field" "$private/activity"); then echo "MainActivity at $field"; fi
      done
      if [[ -s $private/ui ]]; then
        for field in "$pkg" 'package="android"' 'package="com.android.systemui"' 'select-create-button' 'select-recover-button'; do
          if grep -Fq "$field" "$private/ui"; then echo "Found $field"; fi
        done
      fi
      fail 'foreground onboarding screen unavailable offline'
    fi
    sleep 3
  done
  sleep 5
  check_screen || fail 'onboarding screen did not remain in foreground'
  device shell am force-stop "$pkg"
  if device shell pidof "$pkg" >/dev/null; then fail 'process survived force-stop'; fi
done
echo 'PASS emulator offline install, onboarding and cold restart (test signature)'
offline
if [[ ${CHANNEL:-} == mwa-test ]]; then
  tests/mwa/probe.sh
  device shell am force-stop "$pkg"
  client=tests/mwa-client/app/build/outputs/apk/debug/app-debug.apk
  if [[ ${DIRECT_TRAFFIC:-} == true && ( ${DIRECT_PAYMENT:-} != true || ${DIRECT_BTC:-} == true ) ]]; then client=work/rpc-client.apk; fi
  timeout 180 "$adb" -s emulator-5560 install "$client" > "$private/client" 2>&1
  grep -q '^Success' "$private/client" || fail 'client installation'
  tunnel=tests/catalog-tunnel.py
  if [[ ${DIRECT_TRAFFIC:-} == true ]]; then
    if [[ ${DIRECT_BTC_MIGRATION:-} == true ]]; then
      [[ $1 == work/mwa-signed/first.apk && ${CODE:-0} -gt ${OLD_CODE:-0} && ${OLD_CODE:-0} -ge 6 && ${DIRECT_LOCAL:-} == true && ${DIRECT_BTC:-} == true ]] || fail 'incorrect migration input'
    else
      [[ $1 == work/mwa-signed/second.apk && ${CODE:-0} -ge 7 ]] || fail 'not the direct build'
    fi
    tunnel=tests/network/rpc-tunnel.py
  fi
  python3 -I "$tunnel" "$private/port" &
  catalog_pid=$!
  for _ in {1..30}; do [[ -s $private/port ]] && break; sleep 0.2; done
  port=$(cat "$private/port")
  [[ $port =~ ^[1-9][0-9]{0,4}$ ]] || fail 'catalog port'
  if [[ ${DIRECT_TRAFFIC:-} == true ]]; then
    RPC_PORT="$port" RPC_SUMMARY="$private/summary" python3 -I tests/network/android.py
  else
    CATALOG_PORT="$port" CATALOG_COUNT="$private/relayed" python3 -I tests/mwa-session.py work/mwa-signed/second.apk
  fi
else
  python3 -I scripts/upgrade-smoke.py "$private/upgrade.apk" "$next"
fi
offline
device logcat -b events -d -s am_crash:I am_anr:I > "$private/events" || fail 'crash events unavailable'
if grep -Fq "$pkg" "$private/events"; then fail 'crash or ANR'; fi
