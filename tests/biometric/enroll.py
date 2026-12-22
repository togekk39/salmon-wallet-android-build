"""Exercise normal Android Settings enrollment on a brand-new empty AOSP emulator only."""
import importlib.util
import os
from pathlib import Path
import re
import secrets
import sys
import time

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("smoke", Path(__file__).resolve().parents[2] / "scripts/upgrade-smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
adb, require = smoke.adb, smoke.require
require(os.getenv("GITHUB_ACTIONS") == os.getenv("DIRECT_BIOMETRIC") == "true"
        and os.getenv("SMOKE_RUNNER") == "github-hosted"
        and (os.getenv("GITHUB_REF") == "refs/heads/codex/direct-rpc" or (os.getenv("GITHUB_REF") == "refs/heads/main" and os.getenv("GITHUB_REPOSITORY") == "togekk39/salmon-wallet-android-build" and int(os.environ["CODE"]) >= 11))
        and os.getenv("ANDROID_AVD_HOME", "").startswith(os.environ["RUNNER_TEMP"] + "/smoke.")
        and adb("shell", "getprop ro.build.version.sdk") == "36"
        and "1" in [adb("shell", "getprop ro.boot.qemu"),adb("shell", "getprop ro.kernel.qemu")]
        and adb("shell","am get-current-user") == "0" and not adb("shell","pm list packages -3"),
        "fingerprint enrollment is for an empty disposable AOSP emulator only")
smoke.offline()
require("feature:android.hardware.fingerprint" in adb("shell","pm list features").splitlines(), "no emulator fingerprint sensor")
pin = str(100000 + secrets.randbelow(900000)).encode("ascii")
adb("shell", "-T", 'read -r pin && locksettings set-pin "$pin" >/dev/null', data=pin + b"\n")
adb("shell", "am start -W -a android.settings.FINGERPRINT_ENROLL")
time.sleep(2)
# The command returns only known fixed resource IDs, never the text of fields.
screen = r"""uiautomator dump /proc/self/fd/1 2>/dev/null | tr '<' '\n' |
sed -nE '/package="com.android.settings"/ {
h
s#^node .*text="(I agree|More|Next|Get started|Start|Continue|Agree|Done|Got it)" .*enabled="true" .*bounds="\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]".*#primary \2 \3 \4 \5#Ip
g
s#^node .*resource-id="(com.android.settings|android):id/([a-zA-Z_]+)" .*enabled="true" .*bounds="\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]".*#\2 \3 \4 \5 \6#p
}'"""
entered = False
touches = 0
for index in range(20):
    controls = {}
    for line in adb("exec-out",screen).splitlines():
        parts = line.split()
        if len(parts) != 5 or not re.fullmatch("[a-zA-Z_]+", parts[0]):
            continue
        a,b,c,d=map(int,parts[1:])
        controls[parts[0]] = (a+c)//2,(b+d)//2
    if index < 10:
        print("Enrollment control IDs", sorted(controls)[:32], flush=True)
    if not entered and set(controls) & {"password_entry","pinEntry","pin_entry"}:
        adb("shell", "-T", 'read -r pin && input text "$pin" && input keyevent ENTER', data=pin+b"\n")
        entered=True
        del pin
    elif set(controls) & {"fingerprint_progress_bar","progress_bar","fingerprint_sensor_location_animation",
                          "fingerprint_enroll_progress","fingerprint_anim","fingerprint_enroll_find_sensor"}:
        adb("emu", "finger", "touch", "1")
        touches += 1
    elif (btn:=next((key for key in ("primary", "suc_layout_footer_button_primary",
                                       "next_button","button1") if key in controls),None)):
        x,y=controls[btn]
        adb("shell", f"input tap {x} {y}")
    elif entered and "sud_scroll_view" in controls and index<4:
        adb("shell", "input swipe 480 1540 480 460 400")
    elif entered:
        adb("emu", "finger", "touch", "1")
        touches += 1
    else:
        break
    time.sleep(1.2)
    if touches == 5:
        print("Enrollment state fields", sorted(set(re.findall(r'"([a-zA-Z]+)":',adb("shell","dumpsys fingerprint"))))[:30], flush=True)
    if touches and re.search(r'"count"\s*:\s*1\b',adb("shell","dumpsys fingerprint")):
        print("PASS Android 36 emulator Settings enrolled one virtual fingerprint", flush=True)
        adb("shell","input keyevent HOME")
        smoke.offline()
        break
else:
    raise SystemExit("Enrollment deadline")
require(touches and re.search(r'"count"\s*:\s*1\b',adb("shell","dumpsys fingerprint")), "fingerprint enrollment unavailable")
