#!/usr/bin/env bash
# Dedicated one-run GitHub-hosted AVD. Only this AVD, never the runner or a phone,
# trusts the throwaway authority. No request to a public endpoint uses this server.
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${SMOKE_RUNNER:-} == github-hosted &&
   ${DIRECT_LOCAL:-} == true && ( ${GITHUB_REF:-} == refs/heads/codex/direct-rpc || ( ${GITHUB_REF:-} == refs/heads/main && ${GITHUB_REPOSITORY:-} == togekk39/salmon-wallet-android-build &&
       ( ${CODE:-0} -ge 11 || ${GITHUB_WORKFLOW_REF:-} == togekk39/salmon-wallet-android-build/.github/workflows/direct-ledger.yml@refs/heads/main ) ) ) &&
   ${LEDGER_DIR:?} == "${RUNNER_TEMP:?}/local-ledger."* ]]
if [[ $1 == tls ]]; then
  cd "$LEDGER_DIR"
  openssl req -x509 -newkey rsa:3072 -nodes -keyout ca.key -out ca.pem -days 1 \
    -subj '/CN=Single use local ledger' -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' \
    -addext 'keyUsage=critical,keyCertSign' \
    -addext 'nameConstraints=critical,permitted;IP:127.0.0.1/255.255.255.255,excluded;DNS:.' 2>/dev/null
  openssl req -new -newkey rsa:2048 -nodes -subj '/CN=127.0.0.1' -keyout server.key -out server.req 2>/dev/null
  printf '%s\n' 'basicConstraints=critical,CA:FALSE' 'subjectAltName=IP:127.0.0.1' \
    'extendedKeyUsage=serverAuth' 'keyUsage=critical,digitalSignature,keyEncipherment' > server.ext
  openssl x509 -req -in server.req -CA ca.pem -CAkey ca.key -days 1 -extfile server.ext -out server.pem
  rm -- ca.key
  openssl verify -CAfile ca.pem -purpose sslserver -verify_ip 127.0.0.1 server.pem
  exit 0
fi
[[ $1 == avd && ${ANDROID_AVD_HOME:?} == "${RUNNER_TEMP}/smoke."*/avd ]]
device() { timeout 60 adb -s emulator-5560 "$@"; }
[[ $(device shell getprop ro.kernel.qemu) == 1 || $(device shell getprop ro.boot.qemu) == 1 ]]
[[ $(device shell getprop ro.build.version.sdk) == 33 && $(device shell getprop ro.debuggable) == 1 ]]
device root
device wait-for-device
[[ $(device shell id -u) == 0 ]]
# This CI AOSP image has an ephemeral writable system. Restore stock labels.
device remount 2>&1 | tee "$LEDGER_DIR/mount.log"
if grep -qi 'reboot' "$LEDGER_DIR/mount.log"; then
  echo "Initializing temporary AOSP system overlay"
  device reboot
  # adb reboot can return while the old transport still reports boot_completed=1.
  # Observe the disconnect before accepting any status from the new boot.
  device wait-for-disconnect
  deadline=$((SECONDS + 240))
  until [[ $(device shell getprop sys.boot_completed 2>/dev/null) == 1 ]]; do
    (( SECONDS < deadline )) || { echo 'AOSP reboot timeout' >&2; exit 1; }
    sleep 3
  done
  [[ $(device shell getprop ro.kernel.qemu) == 1 || $(device shell getprop ro.boot.qemu) == 1 ]]
  [[ $(device shell getprop ro.build.version.sdk) == 33 && $(device shell getprop ro.debuggable) == 1 ]]
  device root
  device wait-for-device
  [[ $(device shell id -u) == 0 && $(device shell getprop sys.boot_completed) == 1 ]]
  device remount
fi
pem="$LEDGER_DIR/ca.pem"
hash=$(openssl x509 -subject_hash_old -in "$pem" -noout)
[[ $hash =~ ^[0-9a-f]{8}$ ]]
location="/system/etc/security/cacerts/$hash.0"
device shell "test ! -e $location"
device push "$pem" "$location"
device shell "chown root:root $location && chmod 644 $location && restorecon $location"
device exec-out cat "$location" | cmp - "$pem"
device reverse tcp:18898 tcp:18898
echo "PASS dedicated API 33 AOSP image prepared for a single loopback TLS service"
