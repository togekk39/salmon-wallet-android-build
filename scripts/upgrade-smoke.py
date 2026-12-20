"""Offline upgrade check for emulator-smoke.sh's isolated, disposable AVD only."""
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

PKG = "io.github.togekk39.salmonwallet"
CREATE = "select-create-button"
LOCK = "lock-password-input"
HOME = "home-screen"
IDS = (
    CREATE, LOCK, HOME, "seed-warning-body", "seed-warning-continue-button",
    "create-backed-up-button", "onboarding-networks-option-solana-only",
    "password-input", "password-confirm-input", "password-submit-button",
    "biometric-skip-button", "success-go-to-wallet-button", "analytics-consent-decline",
    "lock-unlock-button", "wallet-init-error",
)
# Keep the hierarchy inside the device. Pipe it directly to toybox, never a
# file. Only allowlisted IDs, status flags, bounds and the masked public address
# from WalletHeader's accessibility label may cross adb. Never tap Copy.
SELECTORS = r"""uiautomator dump /proc/self/fd/1 2>/dev/null | tr '<' '\n' |
sed -nE '
/ package="io\.github\.togekk39\.salmonwallet"/ {
s|^node .*resource-id="[^"]*wallet-header-copy-address".*content-desc="[^"]*([a-zA-Z0-9]{4}\.\.\.[a-zA-Z0-9]{4})[^"]*".*|address \1|p
s#^node .*resource-id="([^"]*:id/)?(IDS)" .*enabled="([a-z]+)" .*focused="([a-z]+)" .*password="([a-z]+)" .*bounds="\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]".*#\2 \3 \4 \5 \6 \7 \8 \9#p
}'""".replace("(IDS)", "(" + "|".join(IDS) + ")")


class Unverified(Exception):
    """Optional wallet UI could not be verified."""


def adb(*args, data=None, timeout=35):
    try:
        result = subprocess.run(["adb", "-s", "emulator-5560", *args], input=data,
                                capture_output=True, timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError):
        raise Unverified from None
    return result.stdout.decode(errors="replace").strip()


def require(ok, message):
    if not ok:
        raise SystemExit("Upgrade smoke failed: " + message)


def offline():
    require(adb("shell", "settings get global airplane_mode_on") == "1"
            and re.search(r"Active default network: none\b", adb("shell", "dumpsys connectivity")),
            "cannot confirm isolated network")


def installed():
    rows = adb("shell", "pm list packages -U --show-versioncode " + PKG).splitlines()
    row = next((s for s in rows if s.split()[:1] == ["package:" + PKG]), "")
    code, uid = re.search(r"versionCode:(\d+)", row), re.search(r"uid:(\d+)", row)
    require(code and uid, "missing installed package, version or UID")
    return int(code[1]), uid[1]


def start():
    offline()
    require("Status: ok" in adb("shell", "am start -W -n " + PKG + "/.MainActivity"), "launch")


def ui():
    nodes = {}
    for row in adb("exec-out", SELECTORS).splitlines():
        fields = row.split()
        if len(fields) == 2 and fields[0] == "address":
            nodes["address"] = fields[1]
        elif len(fields) == 8 and fields[0] in IDS and fields[1] == "true":
            x, y, right, bottom = map(int, fields[4:])
            if right > x and bottom > y:
                nodes[fields[0]] = ((x + right) // 2, (y + bottom) // 2,
                                     bottom - y, fields[2:4] == ["true", "true"])
    return nodes


def wait(*ids, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        nodes = ui()
        for name in ids:
            if name in nodes:
                return name, nodes[name]
        time.sleep(1)
    # Report only fixed selector names. Never emit screen contents or adb output.
    print("UI timeout waiting for " + ", ".join(ids))
    raise Unverified


def tap(name):
    _, (x, y, _, _) = wait(name)
    adb("shell", f"input tap {x} {y}")
    time.sleep(0.6)


def enter(field, password):
    tap(field)
    # Never send input unless this exact password field is focused and masked.
    if not wait(field)[1][3]:
        print("Input skipped because focus or masking could not be confirmed")
        raise Unverified
    adb("shell", "-T", 'read -r value && input text "$value"', data=password + b"\n")
    if "mInputShown=true" in adb("shell", "dumpsys input_method"):
        adb("shell", "input keyevent BACK")
    time.sleep(0.6)


def create(password):
    tap(CREATE)
    button = "seed-warning-continue-button"
    for _ in range(4):
        name, (x, y, h, _) = wait(button, "seed-warning-body")
        if name == button:
            break
        adb("shell", f"input swipe {x} {y + h//3} {x} {y - h//3} 400")
    tap(button)
    # The app generates a test phrase internally. Do not reveal or copy it.
    tap("create-backed-up-button")
    tap("onboarding-networks-option-solana-only")
    enter("password-input", password)
    enter("password-confirm-input", password)
    tap("password-submit-button")
    print("Submitted offline test wallet creation")
    done = "success-go-to-wallet-button"
    name, _ = wait(done, "biometric-skip-button", timeout=120)
    if name != done:
        tap(name)
    wait(done)


def address():
    name, _ = wait("analytics-consent-decline", HOME, timeout=60)
    if name != HOME:
        tap(name)
        wait(HOME)
    return wait("address")[1]


def upgrade(apk, expected):
    require(os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("SMOKE_RUNNER") == "github-hosted"
            and os.getenv("RUNNER_OS") == "Linux", "requires the isolated hosted runner")
    require(apk.is_absolute() and apk.is_file() and not apk.is_symlink(), "invalid upgrade file")
    old, uid = installed()
    require(old + 1 == expected <= 2100000000, "expected consecutive version codes")
    start()
    password = secrets.token_hex(16).encode("ascii")
    created, before, after = False, None, None
    try:
        create(password)
        created = True
        print("PASS disposable wallet creation reached the success screen")
        tap("success-go-to-wallet-button")
        before = address()
    except Unverified:
        pass  # Attempt the upgrade even if offline onboarding did not finish.

    offline()
    adb("shell", "am force-stop " + PKG)
    result = adb("install", "-r", str(apk), timeout=180)
    require("Success" in result.splitlines() and installed() == (expected, uid), "in-place package upgrade")
    start()
    try:
        state, _ = wait(CREATE, LOCK, "wallet-init-error", HOME, timeout=90)
        require(state != "wallet-init-error", "wallet initialization failed")
        require(not (created and state == CREATE), "wallet returned to onboarding after update")
        if created and state == LOCK:
            enter(LOCK, password)
            tap("lock-unlock-button")
            after = address()
        elif created and state == HOME:
            raise SystemExit("Upgrade smoke failed: missing lock after cold restart")
    except Unverified:
        pass
    time.sleep(4)
    offline()
    events = adb("logcat", "-b", "events", "-d", "-s", "am_crash:I", "am_anr:I")
    require(PKG not in events and adb("shell", "pidof " + PKG), "crash, ANR or process exit")
    print("PASS offline in-place upgrade, higher versionCode and same package UID")
    if before and after:
        require(before == after, "displayed wallet address changed")
        print("PASS offline test wallet unlock and matching masked address")
    else:
        print("::warning::UNVERIFIED offline wallet creation, unlock or address retention")
        require(os.getenv("CHANNEL") in ("pr", "development"), "wallet retention required for stable")


if __name__ == "__main__":
    try:
        upgrade(Path(sys.argv[1]), int(sys.argv[2]))
    except Unverified:
        sys.exit("Upgrade smoke failed: required emulator operation unavailable")
