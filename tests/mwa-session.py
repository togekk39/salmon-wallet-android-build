"""Real local association and Devnet connect on the isolated, disposable MWA AVD."""
import importlib.util
import os
import re
import secrets
import sys
import time
from contextlib import contextmanager
from pathlib import Path

# Only the repository's trusted CLI helpers are imported. Never load APK contents.
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("smoke", Path(__file__).resolve().parents[1] / "scripts/upgrade-smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
adb, offline = smoke.adb, smoke.offline
WALLET = smoke.PKG = "io.github.togekk39.salmonwallet.mwatest"
CLIENT = "io.github.togekk39.mwaclient"
HOLD = "confirm-dialog-hold"
GRIDS = {12: "create-seed-12-words", 24: "create-seed-24-words"}
LENGTHS = {12: "seed-length-12", 24: "seed-length-24"}
START = "seed-warning-continue-button"
LATER = "seed-backup-later"
IDS = (*smoke.IDS, LATER, "biometric-enable-button", HOLD, "mwa-site", "mwa-wallet", "mwa-lock", "mwa-unverified", "mwa-site-origin",
       *GRIDS.values(), *LENGTHS.values(),
       "lock-screen", "lock-overlay", "lock-biometric-button", "lock-notice", "update-required",
       "lock-error", "lock-throttle-notice", "mwa-message", "mwa-message-text", "mwa-transaction-surface")
# English AOSP test image. Match only these exact, known labels inside the AVD.
# No raw text, content descriptions, mnemonic, address or XML is exported.
LABELS = {
    "switch": r"Switch network\?",
    "to-devnet": r"Salmon MWA test asks for Devnet\. Salmon is on Mainnet\.",
    "connect": "Connect to dApp",
    "connect-only": r"The site will be able to view your public address and request signatures\.",
    "origin": r"(Salmon MWA test, )?Unverified app claiming to be https://mwa-test\.invalid",
    "reject": r"(Sign In|Sign Message|Request refused|No wallet yet)",
}
# Same pipe-only transport as upgrade-smoke.py. h/g restores each node before
# testing its ID, even when a known label has matched it.
FILTER = r"""uiautomator dump /proc/self/fd/1 2>/dev/null | tr '<' '\n' |
sed -nE '
/ package="io\.github\.togekk39\.salmonwallet\.mwatest"/ {
h
LABELS
s#^node .*resource-id="([^"]*:id/)?(IDS)" .*enabled="true" .*focused="([a-z]+)" .*password="([a-z]+)" .*bounds="\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]".*#\2 \3 \4 \5 \6 \7 \8#p
}'""".replace("(IDS)", "(" + "|".join(IDS) + ")").replace("LABELS", "\n".join(
    f's#^node .* (text|content-desc)="{label}".*#{key}#p\ng' for key, label in LABELS.items()
))


def check(ok, reason):
    if not ok:
        raise SystemExit("MWA check failed: " + reason)


def launcher_controls():
    # Instrument the disposable dApp only after both MWA sessions have closed.
    extra = "-e screen rpc " if os.getenv("TEST_RPC_SCREEN") == "1" else ""
    if os.getenv("TEST_ACCOUNT_SCREEN") == "1":
        extra = "-e screen accounts "
    if os.getenv("TEST_BTC_REVIEW") == "1":
        extra = "-e screen settlement -e endpoint regtest "
    if os.getenv("TEST_SOLANA_MINT"):
        extra = "-e screen settlement -e mint " + os.environ["TEST_SOLANA_MINT"] + " "
    raw = adb("shell", f"am instrument -w -r {extra}{CLIENT}/.LockProbe")
    check("INSTRUMENTATION_CODE: -1" in raw.splitlines(), "launcher inspector unavailable")
    rows = []
    for line in raw.splitlines():
        if line.startswith("INSTRUMENTATION_RESULT: "):
            rows.append(line.removeprefix("INSTRUMENTATION_RESULT: ").replace("=", " ", 1))
    return rows


def screen(*, launcher=False):
    controls = {}
    for row in (launcher_controls() if launcher else adb("exec-out", FILTER).splitlines()):
        parts = row.split()
        if row in LABELS:
            controls[row] = True
        elif len(parts) == 7 and parts[0] in IDS:
            x1, y1, x2, y2 = map(int, parts[3:])
            if x2 > x1 and y2 > y1:
                controls[parts[0]] = ((x1+x2)//2, (y1+y2)//2, y2-y1, parts[1:3] == ["true", "true"])
    blocked = controls.keys() & {"reject", "mwa-message", "mwa-message-text", "mwa-transaction-surface",
                                 "lock-error", "lock-throttle-notice", "wallet-init-error", "update-required"}
    if blocked:
        diagnose()
        raise SystemExit("MWA check failed: unexpected signing, refusal or wallet error " + ", ".join(sorted(blocked)))
    return controls


def ui_status():
    # Diagnostics remain on-device, except for a small allowlist of fixed names.
    command = r"""uiautomator dump /proc/self/fd/1 2>&1 | tr '<' '\n' |
sed -nE '
/package="io[.]github[.]togekk39[.]salmonwallet[.]mwatest"/s/^.*$/wallet-ui/p
/package="android"/s/^.*$/system/p
/package="com[.]android[.]launcher3"/s/^.*$/launcher/p
/package="io[.]github[.]togekk39[.]mwaclient"/s/^.*$/client/p
/idle state/s/^.*$/not-idle/p
/null root/s/^.*$/no-root/p
/^hierarchy /s/^.*$/tree/p' | sort -u"""
    allowed = {"tree", "wallet-ui", "system", "launcher", "client", "not-idle", "no-root"}
    print("Android UI", sorted(allowed.intersection(adb("exec-out", command).splitlines())), flush=True)
    diagnose()


def wait(*names, timeout=40, launcher=False):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        nodes = screen(launcher=launcher)
        if nodes.keys() & set(names):
            return nodes
        time.sleep(0.6)
    ui_status()
    raise SystemExit("MWA UI timeout waiting for " + ", ".join(names)
                     + " (known controls " + ", ".join(sorted(nodes)) + ")")


def tap(name, *, launcher=False):
    x, y, *_ = wait(name, launcher=launcher)[name]
    adb("shell", f"input tap {x} {y}")
    time.sleep(0.7)


def foreground(activity):
    # Do not return intent URIs or activity details to the runner.
    target = re.escape(WALLET)
    command = ("(dumpsys activity activities | grep -E '(^|[[:space:]])(topResumedActivity|m?ResumedActivity|mFocusedApp)[[:space:]:=]'; "
               "dumpsys window | grep -E 'mCurrentFocus=|mFocusedApp=') | "
               f"grep -Eq '{target}/({target})?\\.{activity}([[:space:]]|[}}])' && echo yes || echo no")
    check(adb("shell", command) == "yes", "wrong foreground activity")


def enter(field, password, activity="MainActivity", *, launcher=False):
    tap(field, launcher=launcher)
    end = time.monotonic() + 16
    while time.monotonic() < end:
        nodes = screen(launcher=launcher)
        if field in nodes and nodes[field][3]:
            break
        time.sleep(0.5)
    else:
        raise SystemExit("MWA UI: input is not focused and masked")
    foreground(activity)
    adb("shell", "-T", 'read -r value && input text "$value"', data=password + b"\n")
    if adb("shell", "dumpsys input_method | grep -q mInputShown=true && echo yes || echo no") == "yes":
        adb("shell", "input keyevent BACK")
    time.sleep(0.8)


def network_connected():
    line = adb("shell", "dumpsys connectivity | grep 'Active default network:'")
    return bool(re.search(r"Active default network: [0-9]+\b", line))


@contextmanager
def catalog(*, initial_count=None):
    """The runner supplies a host-restricted CONNECT proxy. Keep TLS intact."""
    offline()
    if smoke.installed()[0] >= 7:
        try:
            yield
        finally:
            offline()
        return
    counter = Path(os.environ["CATALOG_COUNT"])
    initial = int(counter.read_text())
    if initial_count is not None:
        check(os.getenv("DIRECT_BTC_MIGRATION") == "true" and initial_count == 0 and initial >= 0,
              "expected a fresh tunnel for the entire legacy import")
        initial = initial_count
    proxy = adb("shell", "settings get global http_proxy")
    check(re.fullmatch(r"(10\.0\.2\.2|127\.0\.0\.1):[1-9]\d{0,4}", proxy), "expected isolated catalog proxy")
    try:
        adb("shell", "cmd connectivity airplane-mode disable")
        # The AOSP test network may not auto-rejoin Wi-Fi after an offline
        # interval. Allow the emulator's virtual mobile data link as well.
        adb("shell", "svc wifi enable")
        for attempt in range(60):
            if network_connected():
                break
            if attempt == 8:
                print("Waiting for the AVD to reconnect, enabling virtual cellular data", flush=True)
                adb("shell", "svc data enable")
            if attempt == 22:
                # AndroidWifi is the built-in emulator access point, no external SSID.
                adb("shell", "cmd wifi connect-network AndroidWifi open >/dev/null 2>&1 || true")
            time.sleep(1)
        check(network_connected(), "AVD has no default network")
        check(adb("shell", "settings get global http_proxy") == proxy, "catalog proxy changed")
        yield
        check(int(counter.read_text()) > initial, "no confirmed HTTPS relay to the catalog host")
    finally:
        adb("shell", "cmd connectivity airplane-mode enable")
        adb("shell", "svc wifi disable")
        adb("shell", "svc data disable")
        for _ in range(20):
            if not network_connected():
                break
            time.sleep(1)
        offline()


def read_warning(*, launcher=False, choice=None, action=START):
    # Returning from the phrase may preserve the enabled button but reset the scroll offset.
    for _ in range(8):
        nodes = wait(action, "seed-warning-body", launcher=launcher)
        if action in nodes and (choice is None or choice in nodes):
            break
        check("seed-warning-body" in nodes, "warning scroll area unavailable")
        x, y, height, _ = nodes["seed-warning-body"]
        adb("shell", f"input swipe {x} {y + height//3} {x} {y - height//3} 450")
    if choice is not None:
        tap(choice, launcher=launcher)
    tap(action, launcher=launcher)


def fingerprint_prompt():
    # On Android 36 the prompt may live inside the SystemUI shade. Only
    # report the presence of a current OS session, not its contents.
    command = """if dumpsys biometric | grep -Ei 'current[ _]?session|authsession' |
      grep -Eiv '(:|=) *(null|none)|previous|finished|history' | grep -q .; then echo session
      elif dumpsys window windows | grep -Eiq 'mCurrentFocus=.*(Biometric|Fingerprint)'; then echo focus
      elif dumpsys fingerprint | grep -Eiq 'current.*FingerprintAuthenticationClient'; then echo sensor
      elif uiautomator dump /proc/self/fd/1 2>/dev/null | grep -Eiq 'com.android.systemui:id/(biometric|fingerprint|auth_)'; then echo systemui
      else echo absent; fi"""
    return adb("shell", command)


def touch_virtual_sensor():
    check(os.getenv("DIRECT_BIOMETRIC") == "true", "expected enrollment test")
    require_test_avd()
    for _ in range(9):
        status = fingerprint_prompt()
        if status in ("session", "focus", "sensor", "systemui"):
            print("Android biometric prompt observed through", status, flush=True)
            break
        time.sleep(0.8)
    else:
        ui_status()
        print("Known wallet controls", sorted(screen(launcher=True)), flush=True)
        raise SystemExit("Android biometric prompt absent")
    adb("emu", "finger", "touch", "1")
    time.sleep(2)


def create(password, *, defer=False):
    print("Creating disposable AVD wallet", flush=True)
    smoke.start()
    wait(smoke.CREATE, timeout=90)
    tap(smoke.CREATE)
    if defer:
        read_warning(action=LATER)
        next_screen = wait("onboarding-networks-option-solana-only", *GRIDS.values())
        check(not next_screen.keys() & set(GRIDS.values()), "unexpected word grid while deferring backup")
        print("PASS Back up later reached Networks without showing a phrase grid", flush=True)
    else:
        read_warning()
        tap("create-backed-up-button")  # Only this no-assets AVD. Never copy the phrase.
    tap("onboarding-networks-option-solana-only")
    enter("password-input", password)
    enter("password-confirm-input", password)
    wait("password-submit-button")
    done, skip = "success-go-to-wallet-button", "biometric-skip-button"
    print("Confirming password for disposable AVD wallet", flush=True)
    with catalog():
        tap("password-submit-button")
        nodes = wait(done, skip, timeout=120)
    if os.getenv("DIRECT_BIOMETRIC") == "true":
        check(skip in nodes, "biometric setup unavailable")
        tap("biometric-enable-button")
        touch_virtual_sensor()
        wait(done)
        print("PASS Android biometric enrollment in the wallet", flush=True)
    elif skip in nodes and done not in nodes:
        tap(skip)
    tap(done)
    decline = "analytics-consent-decline"
    # The separate Release network run never needs the dApp in the foreground.
    # Use the test client's ID-only inspector on the animated home in this mode.
    inspect_home = os.getenv("DIRECT_TRAFFIC") == "true"
    if decline in wait(decline, smoke.HOME, timeout=60, launcher=inspect_home):
        tap(decline, launcher=inspect_home)
    wait(smoke.HOME, timeout=60, launcher=inspect_home)
    print("PASS disposable wallet created, reached Home offline", flush=True)
    if os.getenv("DIRECT_BIOMETRIC") == "true":
        adb("shell", "am force-stop " + WALLET)
        smoke.start()
        touch_virtual_sensor()
        until = time.monotonic() + 75
        while time.monotonic() < until:
            controls = screen(launcher=True)
            if smoke.HOME in controls and "wallet-header-copy-address" in controls and not {
                    smoke.LOCK, "lock-overlay", "lock-screen", "lock-error"} & controls.keys():
                foreground("MainActivity")
                offline()
                print("PASS offline cold unlock with Android Keystore and the enrolled virtual fingerprint, no typed password", flush=True)
                break
            time.sleep(0.7)
        else:
            raise SystemExit("Missing biometric unlock evidence")


def diagnose():
    # Even on an error, no exception text, application data, logs or screenshots leave the AVD.
    flags = {
        "wallet-init": r"session could not start",
        "native-crash": r"FATAL EXCEPTION|Fatal signal",
        "runtime-error": r"ReactNativeJS:.*(Error|Exception)",
        "socket-established": r"MobileWalletAdapterWebSocket: onConnected",
        "protocol-error": r"Session error|session error|Invalid protocol|Invalid session",
        "security-error": r"SecurityException",
        "socket-retry": r"Connect attempt failed, retrying",
        "invalid-argument": r"IllegalArgumentException",
        "missing-class": r"NoClassDefFoundError|ClassNotFoundException",
        "client-closed": r"Scenario closed",
        "client-finished": r"CLIENT_FINISHED",
        "client-recreated": r"CLIENT_RECREATED",
        "client-destroyed": r"CLIENT_DESTROYED",
        "session-established": r"Encrypted session established",
        "socket-opened": r"mobile-wallet-adapter WebSocket opened",
        "invalid-message": r"Invalid message received; terminating session",
        "ws-error": r"mobile-wallet-adapter WebSocket FATAL exception",
        "wallet-process": r"Process: io[.]github[.]togekk39[.]salmonwallet[.]mwatest,",
        "client-process": r"Process: io[.]github[.]togekk39[.]mwaclient,",
        "null-pointer": r"NullPointerException",
        "verifier": r"VerifyError",
        "rejected-class": r"Verifier rejected class",
        "bad-invoke": r"invoke-|invoking",
        "expected-class": r"expected class|expected type",
        "access-class": r"Failed to access|access denied",
        "inconsistent-type": r"Conflict|mismatch",
        "dex-format": r"Invalid dex|DexFile",
        "bad-superclass": r"superclass|super-class",
        "class-loading": r"ClassLoader|class loader",
        "failed-verify": r"failed to verify",
        "incompatible-return": r"returning.*but expected",
        "access-type": r"cannot access|illegal access",
        "register": r"register [a-z0-9]+ has type",
        "unresolved-type": r"Unresolved Reference|unresolved type",
        "initializer": r"uninitialized|Uninitialized",
        "invalid-receiver": r"not instance of|not assignable|not a subtype",
    }
    script = ";".join(f"s@^.*({pattern}).*$@{key}@p" for key, pattern in flags.items())
    raw = adb("shell", f"logcat -d -b main -b crash -v brief | sed -nE '{script}' | sort -u")
    print("Android events", sorted(set(raw.splitlines()) & flags.keys()), flush=True)
    # Read exception class and method identifiers only. Drop messages and arguments on device.
    traces = adb("shell", r"""logcat -d -b crash -v raw -s AndroidRuntime:E | sed -nE '
s/.*Verifier rejected class ([A-Za-z_$.0-9]+):.*/\1/p
s/.*[ ]([A-Za-z_$.0-9]+)[(].*failed to verify.*/\1/p
s/.*Reference: ([A-Za-z_$.0-9]+).*/\1/p
s/^(Caused by: )?(([a-zA-Z_$0-9]+[.])+[A-Za-z0-9_$]+(Exception|Error))(:.*)?$/\2/p
s/^[[:space:]]+at ((com[.]solana|com[.]facebook|io[.]github|android[.]|java[.]|org[.]|kotlin|expo[.]|com[.]android|com[.]neovisionaries)[A-Za-z0-9_.$]+)[(].*$/\1/p' | head -40""")
    names = [s for s in traces.splitlines() if re.fullmatch(r"[a-zA-Z_$0-9.]{4,155}", s)]
    print("Android crash class and method identifiers", names, flush=True)


def markers(pid):
    # Filter on the AVD. Do not copy unrelated log lines or exception details.
    command = (f"logcat -d -b main -v raw --pid={pid} -s MWAClient:I | "
               "sed -nE '/^MWA_(ASSOCIATED|CAPABILITIES_OK|AUTHORIZED|SAME_ACCOUNT|FAILED_[A-Z_]+)$/p'")
    lines = adb("shell", command).splitlines()
    for failure in ("DISCOVERY", "LAUNCH", "RESTART", "ASSOCIATION", "CAPABILITIES", "AUTHORIZATION",
                    "RESPONSE", "ACCOUNT", "CONTINUITY", "WEBSOCKET", "SESSION", "DISCONNECT",
                    "TERMINATED", "CLOSED", "TIMEOUT", "STATE", "SECURITY", "ARGUMENT", "CANCELED"):
        if "MWA_FAILED_" + failure in lines:
            diagnose()
        check("MWA_FAILED_" + failure not in lines, "client failed at " + failure)
    check(not any(line.startswith("MWA_FAILED_") for line in lines), "client reported a session failure")
    return lines


def expect(pid, expected, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        actual = markers(pid)
        check(actual == expected[:len(actual)], "unexpected client marker order")
        if actual == expected:
            return
        time.sleep(1)
    raise SystemExit("Missing client evidence: " + expected[-1])


def approve(stage):
    """Only a localhost association with our reserved test identity may connect."""
    required = {"origin", HOLD, stage, "to-devnet" if stage == "switch" else "connect-only"}
    end = time.monotonic() + 45
    while time.monotonic() < end:
        nodes = screen()
        if required <= nodes.keys() and nodes.keys() & {"mwa-site", "mwa-site-origin", "mwa-unverified"}:
            check((stage == "connect") == ("mwa-wallet" in nodes), "unexpected account details")
            offline()
            foreground("MwaActivity")
            x, y, *_ = nodes[HOLD]
            adb("shell", f"input swipe {x} {y} {x} {y} 1100")
            time.sleep(1)
            return
        time.sleep(0.6)
    raise SystemExit(f"MWA {stage} sheet missing " + ", ".join(sorted(required - nodes.keys()))
                     + " (known controls " + ", ".join(sorted(nodes)) + ")")


def session(password=None, *, upgraded=False, cold=False):
    offline()
    adb("shell", "am force-stop " + CLIENT)
    adb("logcat", "-b", "crash", "-c")
    adb("logcat", "-b", "main", "-c")  # New markers only, dedicated ephemeral AVD.
    flags = "--ez capabilities_only true" if password is None else "--ez verify_previous true" if upgraded else ""
    if os.getenv("DIRECT_PAYMENT") == "true":
        require_test_avd()
        check(password and not upgraded and not cold, "Devnet test account")
        flags = "--ez devnet_payment_fixture true"
    try:
        adb("shell", f"am start -S -n {CLIENT}/.MainActivity {flags}")
        for _ in range(20):
            pid = adb("shell", "pidof " + CLIENT + " || true")
            if pid:
                break
            time.sleep(0.25)
        check(re.fullmatch(r"\d+", pid), "no independent client process")
        expected = ["MWA_ASSOCIATED", "MWA_CAPABILITIES_OK"]
        expect(pid, expected, 70)
        print("PASS MWA_ASSOCIATED and MWA_CAPABILITIES_OK (local association and getCapabilities)", flush=True)
        if password is None:
            return
        print("Waiting for MWA unlock or network selection", flush=True)
        nodes = wait(smoke.LOCK, "switch", "connect", timeout=50)
        if cold:
            check(smoke.LOCK in nodes and upgraded, "expected retained lock in cold MWA activity")
        if smoke.LOCK in nodes:
            check("mwa-lock" in nodes, "unexpected password prompt")
            enter(smoke.LOCK, password, "MwaActivity")
            if cold:
                with catalog():
                    tap("lock-unlock-button")
                    wait("switch", "connect", timeout=90)
                print("PASS original password unlocked retained wallet in MWA", flush=True)
            else:
                tap("lock-unlock-button")
        nodes = wait("switch", "connect", timeout=75)
        if "switch" in nodes:
            approve("switch")
            print("Requested Devnet switch from the verified test screen", flush=True)
        else:
            check(upgraded, "expected Devnet switch from fresh Mainnet wallet")
        approve("connect")
        if upgraded:
            expected.append("MWA_SAME_ACCOUNT")
        expect(pid, expected + ["MWA_AUTHORIZED"], 45)
        print("PASS MWA_SAME_ACCOUNT and MWA_AUTHORIZED after upgrade" if upgraded
              else "PASS MWA_AUTHORIZED on Devnet without transaction or message signing", flush=True)
    finally:
        time.sleep(1)
        adb("shell", "am force-stop " + CLIENT)
        offline()


def upgrade(path, password):
    check(path.is_file() and not path.is_symlink(), "invalid test upgrade")
    print("Checking in-place upgrade and lock", flush=True)
    old, uid = smoke.installed()
    adb("shell", "am force-stop " + WALLET)
    result = adb("install", "-r", str(path.resolve()), timeout=180)
    new, new_uid = smoke.installed()
    check("Success" in result.splitlines() and uid == new_uid and new > old, "in-place upgrade")
    print(f"PASS in-place upgrade {old} to {new}, same package UID", flush=True)
    # First test what happens if the dApp is the first caller after an update.
    session(password, upgraded=True, cold=True)
    # Also open the wallet from the launcher and verify the normal lock flow.
    adb("shell", "am force-stop " + WALLET)
    with catalog():
        response = adb("shell", f"am start -W -a android.intent.action.MAIN "
                       f"-c android.intent.category.LAUNCHER -n {WALLET}/.MainActivity")
        check("Status: ok" in response, "launcher after upgrade")
        time.sleep(4)
        foreground("MainActivity")
        controls = wait(smoke.LOCK, smoke.CREATE, timeout=55, launcher=True)
        check(smoke.LOCK in controls, "expected retained lock")
        print("PASS password lock retained after upgrade", flush=True)
        enter(smoke.LOCK, password, launcher=True)
        tap("lock-unlock-button", launcher=True)
        end = time.monotonic() + 90
        while time.monotonic() < end:
            controls = screen(launcher=True)
            if smoke.HOME in controls and not {smoke.LOCK, "lock-overlay", "lock-screen"} & controls.keys():
                break
            time.sleep(0.6)
        else:
            raise SystemExit("Post-upgrade unlocked home unavailable: " + ", ".join(sorted(controls)))
    print("PASS retained lock unlocked and home visible", flush=True)
    if new >= 10:
        check_return_grace(password)
    if new >= 6:
        check_phrase_lengths()
    if new >= 7:
        require_test_avd()
        check(adb("shell", "pm clear --user 0 " + WALLET) == "Success", "fresh direct install")
        create(password, defer=new >= 9)
        offline()
        session(password)
        print("PASS direct release created and authorized a new wallet with external networking off", flush=True)


def require_test_avd():
    check(os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("SMOKE_RUNNER") == "github-hosted"
          and os.getenv("RUNNER_OS") == "Linux" and os.getenv("CHANNEL") == "mwa-test",
          "requires hosted test job")
    expected = "33" if os.getenv("DIRECT_LOCAL") == "true" else "36"
    check(len(sys.argv) <= 2 and adb("shell", "getprop ro.build.version.sdk") == expected
          and "1" in (adb("shell", "getprop ro.boot.qemu"), adb("shell", "getprop ro.kernel.qemu")),
          "requires the disposable API " + expected + " emulator")
    offline()


def check_return_grace(password):
    """Only the disposable AVD. Never inspect a secret screen or expose fields."""
    require_test_avd()
    check(adb("shell", "am get-current-user") == "0", "expected primary AVD user")
    foreground("MainActivity")
    pid = adb("shell", "pidof " + WALLET)
    check(pid.isdigit(), "main process missing")

    def switch(seconds):
        start = time.monotonic()
        adb("shell", "input keyevent KEYCODE_HOME")
        time.sleep(1)
        home = adb("shell", "dumpsys window | grep -E 'mCurrentFocus=|mFocusedApp=' | "
                   "grep -Eq 'com.android.launcher3/' && echo home")
        check(home == "home", "launcher switch not confirmed")
        time.sleep(seconds)
        smoke.start()
        foreground("MainActivity")
        check(adb("shell", "pidof " + WALLET) == pid, "app restarted instead of resuming")
        return time.monotonic() - start

    short = switch(3)
    check(short < 15, "short switch exceeded deadline")
    time.sleep(2)
    controls = screen(launcher=True)
    check(smoke.HOME in controls and not {smoke.LOCK, "lock-overlay", "lock-screen"} & controls.keys(),
          "short return unexpectedly locked")
    print(f"PASS short app switch {short:.1f}s kept the unlocked session", flush=True)

    long = switch(16)
    check(long >= 15 and smoke.LOCK in wait(smoke.LOCK, launcher=True), "missing lock after deadline")
    print(f"PASS long app switch {long:.1f}s required authentication", flush=True)
    enter(smoke.LOCK, password, launcher=True)
    tap("lock-unlock-button", launcher=True)
    wait(smoke.HOME, launcher=True)
    time.sleep(3)
    check(smoke.LOCK not in screen(launcher=True), "did not unlock before screen-off test")
    start = time.monotonic()
    adb("shell", "input keyevent KEYCODE_SLEEP")
    time.sleep(1.5)
    check(adb("shell", "dumpsys power | grep -Eq 'mWakefulness=(Asleep|Dozing)' && echo asleep")
          == "asleep", "screen off not confirmed")
    adb("shell", "input keyevent KEYCODE_WAKEUP")
    adb("shell", "wm dismiss-keyguard")
    smoke.start()
    check(time.monotonic() - start < 15 and adb("shell", "pidof " + WALLET) == pid, "screen off test duration")
    wait(smoke.LOCK, launcher=True)
    print("PASS screen-off cancelled the short return grace", flush=True)


def check_phrase_lengths():
    # Only after all retention checks, reset this CI emulator's disposable wallet.
    # The prior APK (e.g. c5) may not yet have a phrase length selector.
    require_test_avd()
    check(adb("shell", "am get-current-user") == "0", "expected primary AVD user")
    check(adb("shell", "pm clear --user 0 " + WALLET) == "Success", "test wallet reset")
    smoke.start()
    wait(smoke.CREATE, timeout=90, launcher=True)
    tap(smoke.CREATE, launcher=True)
    for choice, expected in ((None, 24), (12, 12), (24, 24)):
        # Only allowlisted resource IDs from LockProbe. Never inspect individual cells.
        read_warning(launcher=True, choice=LENGTHS.get(choice))
        nodes = wait(*GRIDS.values(), launcher=True)
        check(set(GRIDS.values()) & nodes.keys() == {GRIDS[expected]}, "unexpected phrase length")
        adb("shell", "input keyevent BACK")
        time.sleep(0.7)
    adb("shell", "am force-stop " + WALLET)
    offline()
    print("PASS fresh onboarding: 24 words by default, 12 and 24 selectable", flush=True)


def main():
    require_test_avd()
    smoke.installed()
    # Give both warning and consent sheets room on a headless AOSP image.
    adb("shell", "wm size 1080x2400")
    adb("shell", "wm density 320")
    adb("shell", "settings put system accelerometer_rotation 0")
    time.sleep(2)
    # Warm up the wallet just as a user would. Both authorization sessions
    # below require full MWA association and getCapabilities, including after update.
    smoke.start()
    wait(smoke.CREATE, timeout=90)
    try:
        session()
    except SystemExit as error:
        print("Pre-onboarding capability check unsuccessful", error, flush=True)
    adb("shell", "am force-stop " + WALLET)
    port = int(os.environ["CATALOG_PORT"])
    check(1 <= port <= 65535, "invalid catalog port")
    adb("shell", f"settings put global http_proxy 10.0.2.2:{port}")
    password = secrets.token_hex(16).encode("ascii")
    create(password)
    session(password)
    if len(sys.argv) == 2:
        upgrade(Path(sys.argv[1]), password)


if __name__ == "__main__":
    try:
        main()
    except (smoke.Unverified, ValueError, OSError):
        sys.exit("MWA test stopped: Android operation unavailable")
