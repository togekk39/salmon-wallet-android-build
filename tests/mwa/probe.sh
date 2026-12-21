#!/usr/bin/env bash
# Run only on the dedicated, offline CI emulator after the test wallet has stopped.
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "$0")" && pwd)
tools="${ANDROID_HOME:?}/build-tools/37.0.0"
api="$ANDROID_HOME/platforms/android-37.0/android.jar"
probe=io.github.togekk39.mwaprobe
device=(adb -s emulator-5560)
tmp=$(mktemp -d "${RUNNER_TEMP:?}/mwa-probe.XXXXXXXX")
installed=false
# shellcheck disable=SC2329 # Invoked by the EXIT trap.
cleanup() {
  if "$installed"; then "${device[@]}" uninstall "$probe" >/dev/null || true; fi
  rm -rf -- "$tmp"
}
trap cleanup EXIT
cd "$tmp"

mkdir classes
javac --release 11 -classpath "$api" -d classes "$src/Probe.java"
"$tools/d8" --min-api 24 --lib "$api" --output . classes/io/github/togekk39/mwaprobe/*.class
"$tools/aapt2" link --manifest "$src/AndroidManifest.xml" -I "$api" \
  --min-sdk-version 24 --target-sdk-version 36 -o probe.apk
zip -q probe.apk classes.dex
"$tools/zipalign" -f 4 probe.apk aligned.apk
# One disposable identity per probe. No shared emulator/wallet/release signing key.
openssl req -new -newkey rsa:2048 -nodes -x509 -days 1 -subj '/CN=Disposable Discovery Probe' \
  -keyout ephemeral.pem -out cert.pem 2>/dev/null
openssl pkcs8 -topk8 -nocrypt -in ephemeral.pem -outform DER -out ephemeral.pk8
"$tools/apksigner" sign --key ephemeral.pk8 --cert cert.pem --out signed.apk aligned.apk
"$tools/apksigner" verify signed.apk
echo 'Independent Android probe APK compiled and signature verified'

[[ $("${device[@]}" shell getprop ro.boot.qemu | tr -d '\r') == 1 ||
   $("${device[@]}" shell getprop ro.kernel.qemu | tr -d '\r') == 1 ]] || {
  echo 'Dedicated emulator-5560 required' >&2
  exit 1
}
"${device[@]}" install signed.apk >/dev/null
installed=true
run=$(openssl rand -hex 8)
"${device[@]}" shell am start -W -n "$probe/.Probe" --es run "$run" >/dev/null
# An invalid association may close immediately. Observe the system resume event
# after this run's marker rather than sampling only the current foreground UI.
for _ in {1..20}; do
  if "${device[@]}" logcat -d -b main -b events -v brief -s MWAProbe:I wm_resume_activity:I wm_on_resume_called:I am_resume_activity:I am_on_resume_called:I |
      awk -v run="$run" '
        /MWAProbe/ && index($0, "discovered " run) { seen=1 }
        seen && /(wm|am)_(resume_activity|on_resume_called)/ &&
          /io\.github\.togekk39\.salmonwallet\.mwatest(\/(io\.github\.togekk39\.salmonwallet\.mwatest)?)?\.MwaActivity[], ]/ { resumed=1 }
        END { exit !resumed }
      '; then
    echo 'PASS: independent discovery and Android dispatch to test MwaActivity only'
    exit 0
  fi
  sleep 1
done
echo 'Missing Android discovery marker or matching resumed MwaActivity' >&2
exit 1
