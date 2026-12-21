#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${SMOKE_RUNNER:-} == github-hosted &&
   ${DIRECT_LOCAL:-} == true && ${GITHUB_REF:-} == refs/heads/codex/direct-rpc ]]
private=$(mktemp -d "${RUNNER_TEMP:?}/smoke.XXXXXXXX")
export ANDROID_USER_HOME="$private/user" ANDROID_AVD_HOME="$private/avd"
export LEDGER_DIR
LEDGER_DIR=$(mktemp -d "$RUNNER_TEMP/local-ledger.XXXXXXXX")
mkdir "$ANDROID_USER_HOME" "$ANDROID_AVD_HOME"
sdk=${ANDROID_HOME:?}
export PATH="$sdk/platform-tools:$PATH"
image='system-images;android-33;default;x86_64'
device() { timeout 45 adb -s emulator-5560 "$@"; }
cleanup() {
  if [[ -n ${emu:-} ]]; then
    device emu kill >/dev/null 2>&1 || kill "$emu" 2>/dev/null || true
    wait "$emu" || true
  fi
  rm -rf -- "$private" "$LEDGER_DIR"
}
trap cleanup EXIT
[[ -w /dev/kvm ]] || sudo -n setfacl -m "u:$(id -un):rw" /dev/kvm
bash tests/ledger/prepare.sh tls
"$sdk/cmdline-tools/latest/bin/sdkmanager" --install emulator "$image" >/dev/null
"$sdk/cmdline-tools/latest/bin/avdmanager" create avd -n smoke -k "$image" <<<no
adb start-server
"$sdk/emulator/emulator" -avd smoke -port 5560 -accel on -no-window -no-snapshot -writable-system \
  -no-boot-anim -noaudio -no-metrics -gpu swiftshader -wipe-data > "$private/emulator.log" 2>&1 &
emu=$!
deadline=$((SECONDS + 300))
until [[ $(device shell getprop sys.boot_completed 2>/dev/null) == 1 ]]; do
  kill -0 "$emu"
  (( SECONDS < deadline ))
  sleep 3
done
bash tests/ledger/prepare.sh avd
