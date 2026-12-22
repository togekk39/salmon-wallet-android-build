"""Black-box tests of the exact c7 Release with an ephemeral CI certificate."""
import importlib.util
import json
import os
from pathlib import Path
import secrets
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("session", Path(__file__).resolve().parents[1] / "mwa-session.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
adb, check = m.adb, m.check
m.IDS = (*m.IDS, "phrase-reminder-later", "phrase-reminder-open", "wallets-screen", "wallets-add-wallet", "settings-screen", "rpc-test-0", "rpc-save",
         "balance-as-of", "home-receive-button", "receive-qr-code", "receive-copy-button",
         "wallet-header-account-switcher", "wallet-header-copy-address", "balance-load-error",
         "token-list-error", "home-loading", "rpc-endpoints", "wallet-header-settings-button",
         "select-recover-button", "recover-paste-button", "recover-next-button", "recover-invalid-phrase",
         "create-backed-up-button", "rpc-http", "rpc-ws", "only-on", "only-off", "failover-on",
         "failover-off", "no-nodes", "node-healthy", "node-failed", "node-invalid", "node-saved", "node-edit",
         "node-delete", "node-promote", "rpc-test-1",
         "account-add-method-watch-only", "account-add-watch-only-input", "account-add-watch-only-continue-button",
            "account-add-name-input", "account-add-confirm-button", "account-add-reauth-password",
            "account-add-reauth-confirm-button", "account-name-input", "account-name-save-button",
            "settings-item-accounts", "settings-panel-accounts", "account-add-button", "confirm-dialog-confirm",
            "confirm-dialog-password", "confirm-dialog-hold", "confirm-dialog-error", "test-watch-rename",
            "test-watch-card", "test-watch-remove", "test-watch-active", "test-watch-renamed", "test-other-card")
m.IDS+=("home-send-button","balance-chain-selector-option-solana-devnet","send-recipient-input","send-continue-button",
        "send-selected-token","send-amount-input","send-review-button","send-confirm-address","send-confirm-amount",
        "send-review-network","send-confirm-button","send-review-fee","send-review-insufficient","send-failure",
        "tx-success-continue-button","send-recipient-screen","send-review-screen","send-amount-screen",
        "token-row-SOL","test-spl","settings-developer-networks-toggle")
m.IDS += ("screen-header-back-button", "balance-chain-selector", "balance-chain-selector-option-solana-mainnet",
          "balance-chain-selector-option-bitcoin-mainnet", "balance-chain-selector-option-solana-testnet",
          "balance-chain-selector-option-bitcoin-testnet")
m.IDS += ("rpc-chain-solana-localnet", "rpc-chain-bitcoin-regtest", "rpc-genesis", "rpc-done",
          "settings-unverified-tokens-toggle", "developer-on", "unverified-on",
          "balance-chain-selector-option-solana-localnet", "balance-chain-selector-option-bitcoin-regtest")
m.IDS += ("onboarding-networks-option-solana-bitcoin", "funded-btc",
          "settings-item-developer-networks", "settings-item-unverifiedTokens", "settings-item-help",
          "settings-item-security", "settings-item-language", "settings-item-about", "settings-item-trusted-apps")
local = os.getenv("DIRECT_LOCAL") == "true"
bitcoin = os.getenv("DIRECT_BTC") == "true"
migration = os.getenv("DIRECT_BTC_MIGRATION") == "true"
summary = Path(os.environ["RPC_SUMMARY"])
port = int(os.environ["RPC_PORT"])


def wait(*ids, timeout=60):
    return m.wait(*ids, timeout=timeout, launcher=True)


def tap(name):
    m.tap(name, launcher=True)


def configure():
    m.require_test_avd()
    version, uid = m.smoke.installed()
    check(1 <= port <= 65535 and version == (6 if migration else int(os.environ["CODE"])) and int(os.environ["CODE"]) >= 7, "direct version/port")
    check(uid.isdecimal() and int(uid) >= 10000, "unexpected wallet UID")
    print("Applying isolation to disposable emulator", flush=True)
    adb("root")
    adb("wait-for-device")
    check(adb("shell", "id -u") == "0", "need test AVD owner filtering")
    # Leave both fields and Save visible even with the software keyboard.
    height = 3040 if "true" in (os.getenv("DIRECT_POLICY"), os.getenv("DIRECT_ACCOUNTS"), os.getenv("DIRECT_PAYMENT")) else 2400
    if local:
        height = 3650
    adb("shell", f"wm size 1080x{height}")
    adb("shell", "wm density 320")
    adb("shell", "settings put system accelerometer_rotation 0")
    if local:
        print("Local AVD geometry", re.findall(r"\d+x\d+", adb("shell", "wm size")), flush=True)
        check(adb("shell", "settings get global http_proxy") in ("null", ":0", ""), "unexpected proxy")
        adb("reverse", "tcp:18898", "tcp:18898")
    else:
        adb("shell", f"settings put global http_proxy 10.0.2.2:{port}")
    # Other UIDs cannot use the tunnel. The subject cannot contact anything else
    # off-device, even via IPv6, UDP or a native socket ignoring the proxy.
    for tool in ("iptables", "ip6tables"):
        print("Installing rules", tool, flush=True)
        def rule(args):
            adb("shell", tool + " -w 5 " + args)
        rule("-N DIRECT_TEST")
        rule("-A DIRECT_TEST -o lo -j RETURN")
        if tool == "iptables" and not local:
            endpoint = f"-p tcp -d 10.0.2.2 --dport {port}"
            rule(f"-A DIRECT_TEST {endpoint} -j RETURN")
            rule(f"-I OUTPUT 1 {endpoint} -m owner ! --uid-owner {uid} -j REJECT")
        rule("-A DIRECT_TEST -j REJECT")
        rule(f"-I OUTPUT 1 -m owner --uid-owner {uid} -j DIRECT_TEST")
    m.offline()
    print("PASS API 33 Release isolated by UID to loopback" if local else
          "PASS API 36 signed release isolated by UID, only loopback and dedicated RPC CONNECT allowed", flush=True)


def cold_unlock(password):
    adb("shell", "am force-stop " + m.WALLET)
    check("Status: ok" in adb("shell", "am start -W -n " + m.WALLET + "/.MainActivity"), "cold launch")
    wait(m.smoke.LOCK, timeout=100)
    print("Cold wallet lock present", flush=True)
    m.enter(m.smoke.LOCK, password, launcher=True)
    tap("lock-unlock-button")
    wait("wallet-header-copy-address", timeout=100)
    print("PASS password unlocked retained test wallet", flush=True)


def qr():
    m.offline()
    tap("home-receive-button")
    wait("receive-qr-code")
    wait("receive-copy-button")
    print("PASS offline receive QR view and public address control rendered", flush=True)
    adb("shell", "input keyevent BACK")
    time.sleep(1)


def connect():
    adb("shell", "cmd connectivity airplane-mode disable")
    adb("shell", "svc wifi enable")
    adb("shell", "svc data enable")
    for _ in range(55):
        if m.network_connected():
            if not local:
                check(adb("shell", "settings get global http_proxy") == f"10.0.2.2:{port}", "RPC proxy")
            return
        time.sleep(1)
    raise SystemExit("Test AVD did not connect")


def disconnect():
    adb("shell", "cmd connectivity airplane-mode enable")
    adb("shell", "svc wifi disable")
    adb("shell", "svc data disable")
    for _ in range(40):
        if not m.network_connected():
            break
        time.sleep(1)
    m.offline()


def report():
    tally = json.loads(summary.read_text())
    print("Observed TLS destinations with responses and blocked connection counts", tally, flush=True)
    blocked = 0
    for table in ("iptables", "ip6tables"):
        lines = adb("shell", f"{table} -w 5 -L DIRECT_TEST -nvx").splitlines()
        denied = next(int(row.split()[0]) for row in lines if "REJECT" in row)
        print(table, "wallet packets denied outside proxy", denied, flush=True)
        blocked += denied
    return tally, blocked


def import_public_vector(password):
    m.require_test_avd()
    # A loopback proxy is reachable even in airplane mode. Count verified
    # connections from the start of recovery, including the initial catalog load.
    before = int(Path(os.environ["CATALOG_COUNT"]).read_text()) if migration else None
    print("Starting legacy public recovery" if migration else "Starting recovery from public BIP39 fixture offline", flush=True)
    check(adb("shell", "am get-current-user") == "0", "disposable primary user")
    check(adb("shell", "pm clear --user 0 " + m.WALLET) == "Success", "test reset")
    m.smoke.start()
    tap("select-recover-button")
    wait("recover-paste-button")
    adb("shell", "am start -W -n " + m.CLIENT + "/.ImportVector")
    time.sleep(2)
    tap("recover-paste-button")
    tap("recover-next-button")
    tap("onboarding-networks-option-solana-bitcoin" if bitcoin else "onboarding-networks-option-solana-only")
    m.enter("password-input", password, launcher=True)
    m.enter("password-confirm-input", password, launcher=True)
    done, skip = "success-go-to-wallet-button", "biometric-skip-button"
    with m.catalog(initial_count=before):
        tap("password-submit-button")
        controls = wait(done, skip, m.smoke.HOME, timeout=120)
    if skip in controls:
        tap(skip)
    if m.smoke.HOME not in controls:
        tap(done)
    if migration:
        decline = "analytics-consent-decline"
        if decline in wait(decline, "wallet-header-copy-address", timeout=100):
            tap(decline)
            print("PASS declined analytics in the archived c6", flush=True)
    wait("wallet-header-copy-address", timeout=100)
    m.offline()
    print("PASS c6 BIP39 public vector restored with legacy catalog" if migration else
          "PASS offline BIP39 public vector import and home address control", flush=True)
    qr()


def migrate_btc(password):
    # Only c6 uses its original public catalog. Do not leave the proxy,
    # process or ADB route alive when the candidate is installed.
    version, uid = m.smoke.installed()
    check(local and bitcoin and migration and version == 6 and int(os.environ["CODE"]) == 7, "wrong legacy input")
    folder = Path(os.environ["LEDGER_DIR"])
    target = folder / "legacy-port"
    check(not target.exists() and not (folder / "relayed").exists(), "duplicate migration")
    os.environ["CATALOG_COUNT"] = str(folder / "relayed")
    tunnel = subprocess.Popen([sys.executable, "-I", "tests/catalog-tunnel.py", str(target)])
    try:
        for _ in range(50):
            if target.is_file() and target.stat().st_size > 0:
                break
            time.sleep(.2)
        relay = int(target.read_text())
        check(1024 <= relay < 65536 and relay != 18898, "catalog port")
        adb("reverse", "tcp:18901", "tcp:" + str(relay))
        adb("shell", "settings put global http_proxy 127.0.0.1:18901")
        import_public_vector(password)
        adb("shell", "am force-stop " + m.WALLET)
        adb("shell", "settings put global http_proxy :0")
        adb("reverse", "--remove", "tcp:18901")
    finally:
        tunnel.terminate()
        tunnel.wait(timeout=8)
    m.offline()
    check(adb("shell", "settings get global http_proxy") in ("null", ":0", ""), "legacy proxy retained")
    check("18901" not in adb("reverse", "--list"), "legacy reverse retained")
    upgrade = Path("work/mwa-signed/second.apk")
    check(upgrade.is_file() and not upgrade.is_symlink(), "migration input")
    result = adb("install", "-r", str(upgrade.resolve()), timeout=180)
    check("Success" in result.splitlines() and m.smoke.installed() == (7, uid), "legacy BTC upgrade")
    print("PASS c6 to c7 Bitcoin in-place upgrade with same UID, catalog no longer available", flush=True)


def rpc_modal():
    tap("wallet-header-settings-button")
    wait("settings-screen")
    tap("rpc-endpoints")
    wait("rpc-http")
    os.environ["TEST_RPC_SCREEN"] = "1"


def enter_public_endpoint(field, value):
    # BACK may dismiss the entire RN Modal on an AVD with a hardware keyboard.
    # Keep the modal open and move directly between the two masked inputs.
    tap(field)
    for _ in range(12):
        visible = m.screen(launcher=True)
        if field in visible and visible[field][3]:
            break
        time.sleep(0.4)
    else:
        raise SystemExit("Missing focused, secure RPC field " + field)
    m.foreground("MainActivity")
    adb("shell", "-T", 'read -r value && input text "$value"', data=value + b"\n")
    time.sleep(0.7)
    print("Entered public address in masked field", field, flush=True)


def rpc_action(name, *, wrong=False):
    if name == "settings-screen":
        check(local and not wrong and "TEST_RPC_SCREEN" not in os.environ, "scroller outside local test")
    else:
        check(name in ("rpc-http", "rpc-ws", "rpc-save", "rpc-genesis"), "test control")
        check(os.getenv("TEST_RPC_SCREEN") == "1", "outside test settings")
    wait(name)
    m.foreground("MainActivity")
    target = "-e endpoint devnet " if wrong else ""
    if bitcoin:
        target = "-e endpoint regtest "
    elif local:
        pin = os.environ["LEDGER_GENESIS"]
        check(re.fullmatch("[1-9A-HJ-NP-Za-km-z]{32,44}", pin), "genesis pin")
        target = "-e endpoint local -e genesis " + pin + " "
    reply = adb("shell", "am instrument -w -r -e screen rpc " + target + "-e rpcAction " + name + " " + m.CLIENT + "/.LockProbe")
    check("INSTRUMENTATION_CODE: -1" in reply.splitlines(), "test inspector unavailable")
    time.sleep(1)
    return "INSTRUMENTATION_RESULT: performed=yes" in reply.splitlines()


def exercise_primary_and_backup():
    # Back on the empty settings screen. All entries point to documented public
    # nodes. Devnet is intentionally the wrong chain for this Mainnet policy.
    def apply_endpoint(wrong):
        m.offline()
        for field in ("rpc-http", "rpc-ws"):
            check(rpc_action(field, wrong=wrong), "public URL input")
        check(rpc_action("rpc-save"), "endpoint save")
        wait("node-saved", "node-invalid")
        check("node-invalid" not in m.screen(launcher=True), "invalid endpoint edit")
        wait("rpc-test-0")

    def probe(expected):
        try:
            connect()
            # AVD connectivity reports an active network before the public
            # endpoint necessarily accepts requests. Never retry a wrong-chain
            # success, and require an actual verified Mainnet response.
            for attempt in range(3):
                time.sleep(2 + 3 * attempt)
                tap("rpc-test-0")
                outcome = wait("node-healthy", "node-failed")
                if expected in outcome:
                    return
                if expected != "node-healthy":
                    break
                print("Mainnet verification failed on attempt", attempt + 1, flush=True)
            report()
            raise SystemExit("Unexpected network identity or unresponsive primary")
        finally:
            disconnect()

    apply_endpoint(False)
    tap("node-edit")
    apply_endpoint(True)
    probe("node-failed")
    print("PASS edited primary correctly rejected Devnet as a Mainnet node", flush=True)
    tap("failover-off")
    wait("failover-on")
    apply_endpoint(False)
    wait("rpc-test-1")
    tap("node-promote")
    wait("node-saved")
    probe("node-healthy")
    tally, denied = report()
    check(tally["api.devnet.solana.com"] >= 1 and tally["api.mainnet-beta.solana.com"] >= 1
          and tally["api.testnet.solana.com"] == 0 and tally["salmon"] == 0
          and tally["blocked"] == 0 and denied == 0, "authorized primary and backup destinations")
    print("PASS added fallback, promoted verified Mainnet to primary and tested its identity", flush=True)


def settings_flow(password):
    rpc_modal()
    wait("rpc-test-0")
    tap("only-off")
    wait("only-on")
    wait("no-nodes")
    tap("failover-on")
    wait("failover-off")
    print("PASS custom-only starts with no fallback when there are no custom nodes", flush=True)
    host = b"api.mainnet-beta.solana.com"
    # Exercise the native editable fields without requiring the soft keyboard
    # to fit beside Save. Verify the resulting state after a fresh process.
    for field, url in (("rpc-http", b"https://" + host), ("rpc-ws", b"wss://" + host)):
        if not rpc_action(field):
            enter_public_endpoint(field, url)
        print("Applied public test URL to masked input", field, flush=True)
    if not rpc_action("rpc-save"):
        tap("rpc-save")
    for attempt in range(3):
        time.sleep(1)
        nodes = m.screen(launcher=True)
        if "rpc-test-0" in nodes:
            break
        if "node-invalid" in nodes:
            raise SystemExit("App rejected public test endpoint configuration")
        if "no-nodes" in nodes:
            print("No entry on screen, retrying Save by visible button", flush=True)
            tap("rpc-save")
    wait("rpc-test-0")
    print("PASS custom endpoint shown in place of empty state", flush=True)
    wait("node-edit")
    os.environ.pop("TEST_RPC_SCREEN")
    cold_unlock(password)
    rpc_modal()
    wait("only-on")
    wait("failover-off")
    wait("rpc-test-0")
    print("PASS Android accepted HTTPS and WSS inputs and retained custom entry and switch states after restart", flush=True)
    try:
        connect()
        tap("rpc-test-0")
        status = wait("node-healthy", "node-failed")
        check("node-healthy" in status, "custom node health check")
        print("PASS live Android RPC test returned verified network and measured latency", flush=True)
    finally:
        disconnect()
        tally, denied = report()
    check(tally["api.mainnet-beta.solana.com"] >= 1 and tally["api.devnet.solana.com"] == 0
          and tally["api.testnet.solana.com"] == 0 and tally["salmon"] == 0
          and tally["blocked"] == 0 and denied == 0, "custom-only targets")
    tap("node-delete")
    wait("no-nodes")
    check("rpc-test-0" not in m.screen(launcher=True), "public fallback appeared after removal")
    print("PASS deleting final custom endpoint did not reactivate any public node", flush=True)
    exercise_primary_and_backup()


def account_flow(password):
    m.require_test_avd()
    os.environ["TEST_ACCOUNT_SCREEN"] = "1"

    def action(name):
        m.offline()
        wait(name)
        result = adb("shell", "am instrument -w -r -e screen accounts -e rpcAction "
                     + name + " " + m.CLIENT + "/.LockProbe")
        check("INSTRUMENTATION_RESULT: performed=yes" in result.splitlines(), "test input " + name)
        time.sleep(1)

    def wallets():
        tap("wallet-header-account-switcher")
        wait("wallets-screen")

    wallets()
    tap("wallets-add-wallet")
    tap("account-add-method-watch-only")
    action("account-add-watch-only-input")
    action("account-add-watch-only-continue-button")
    action("account-add-name-input")
    action("account-add-confirm-button")
    controls = wait("account-add-reauth-password", "test-watch-card", "wallet-header-copy-address", timeout=100)
    if "account-add-reauth-password" in controls:
        m.enter("account-add-reauth-password", password, launcher=True)
        tap("account-add-reauth-confirm-button")
        controls = wait("test-watch-card", "wallet-header-copy-address", timeout=100)
    if "test-watch-card" not in controls:
        wallets()
    wait("test-watch-card")
    wait("test-other-card")
    print("PASS offline added watch-only public address beside generated wallet", flush=True)
    tap("test-watch-rename")
    action("account-name-input")
    action("account-name-save-button")
    wait("test-watch-renamed")
    action("test-watch-card")
    wait("wallet-header-copy-address")
    cold_unlock(password)
    wallets()
    wait("test-watch-active")
    wait("test-watch-renamed")
    print("PASS offline rename and active wallet persisted across force-stop and password unlock", flush=True)
    action("test-other-card")
    wait("wallet-header-copy-address")
    wallets()
    check("test-watch-active" not in wait("test-watch-card"), "wallet did not switch")
    adb("shell", "input keyevent BACK")
    tap("wallet-header-settings-button")
    tap("settings-item-accounts")
    wait("settings-panel-accounts")
    m.require_test_avd()
    # The instrumentation exposes the remove control only for the named
    # watch-only account, and only when its watch-only badge is in the tree.
    tap("test-watch-remove")
    options = wait("confirm-dialog-password", "confirm-dialog-confirm", "confirm-dialog-hold")
    if "confirm-dialog-password" in options:
        m.enter("confirm-dialog-password", password, launcher=True)
        options = wait("confirm-dialog-confirm", "confirm-dialog-hold")
    if "confirm-dialog-hold" in options:
        x, y, *_ = options["confirm-dialog-hold"]
        adb("shell", f"input swipe {x} {y} {x} {y} 2200")
    else:
        tap("confirm-dialog-confirm")
    time.sleep(3)
    check("confirm-dialog-error" not in m.screen(launcher=True), "fixture removal failed")
    cold_unlock(password)
    wallets()
    controls = wait("wallets-add-wallet")
    check("test-watch-card" not in controls, "watch-only account still present")
    m.offline()
    print("PASS offline switched back, removed only the watch-only fixture and unlocked original wallet", flush=True)
    tally, denied = report()
    check(sum(tally.values()) == 0 and denied == 0, "offline account traffic")


def local_network(password):
    cold_unlock(password)
    rpc_modal()
    tap("only-off")
    wait("only-on")
    wait("no-nodes")
    chain = "bitcoin-regtest" if bitcoin else "solana-localnet"
    tap("rpc-chain-" + chain)
    if not bitcoin:
        wait("rpc-genesis")
    fields = ("rpc-http", "rpc-save") if bitcoin else ("rpc-genesis", "rpc-http", "rpc-ws", "rpc-save")
    for field in fields:
        check(rpc_action(field), "pinned local RPC " + field)
    controls = wait("rpc-test-0", "node-invalid")
    check("rpc-test-0" in controls, "no stored local node")
    tap("rpc-test-0")
    response = wait("node-healthy", "node-failed")
    check("node-healthy" in response, "local RPC TLS or network identity verification failed")
    print("PASS Android pinned genesis verified on 127.0.0.1 with custom-only enabled", flush=True)
    tap("rpc-done")
    os.environ.pop("TEST_RPC_SCREEN")
    wait("settings-screen")
    for toggle, enabled in (("settings-unverified-tokens-toggle", "unverified-on"),
                            ("settings-developer-networks-toggle", "developer-on")):
        if bitcoin and enabled == "unverified-on":
            continue
        for attempt in range(6):
            controls = wait("settings-screen")
            if toggle in controls:
                break
            x, y, height, _ = controls["settings-screen"]
            print("Settings visible", sorted(k for k in controls if k.startswith("settings-")), y, height, flush=True)
            if attempt % 2 or not rpc_action("settings-screen"):
                adb("shell", f"input swipe {x} {y+height//4} {x} {y-height//4} 550")
            time.sleep(1)
        if enabled not in wait(toggle):
            tap(toggle)
            wait(enabled)
    m.offline()
    time.sleep(6)
    print("Developer toggles confirmed on screen", flush=True)
    cold_unlock(password)
    print("PASS developer settings changed, verifying chain selection after restart", flush=True)
    tab = reveal_tab(chain)
    tap(tab)
    print("Selected developer account", chain, flush=True)


def reveal_tab(chain):
    # Horizontal RN lists may reopen scrolled to the first enabled chain.
    # Reveal the configured network without changing the selected account.
    tab = "balance-chain-selector-option-" + chain
    for _ in range(6):
        controls = m.screen(launcher=True)
        if tab in controls:
            break
        tabs = sorted(key for key in controls if key.startswith("balance-chain-selector-option-"))
        print("Chain selector in view", tabs, flush=True)
        if tabs:
            # Use the actual UI bounds. On an Android 13 emulator the display
            # may be smaller than the requested override, especially after IME use.
            left = min(controls[k][0] for k in tabs)
            right = max(controls[k][0] for k in tabs)
            y = controls[tabs[0]][1]
            if right - left > 60:
                adb("shell", f"input swipe {right} {y} {left} {y} 520")
        time.sleep(2)
    wait(tab, timeout=75)
    return tab


def payment_flow(password):
    m.require_test_avd()
    check(os.getenv("GITHUB_REF") == "refs/heads/codex/direct-rpc", "acceptance branch")
    check(adb("shell", "am get-current-user") == "0", "fresh AVD user")
    if not bitcoin:
        # MWA authorizes public-key access to the new disposable account only.
        m.session(password)
        public = adb("shell", "base64 /data/user/0/" + m.CLIENT + "/files/devnet-public")
        check(re.fullmatch(r"[a-zA-Z0-9+/]{43}=", public), "public account encoding")
    network = "bitcoin-regtest" if bitcoin else "solana-localnet" if local else "solana-devnet"
    def fixture(action, *args):
        result = subprocess.run(["node", "tests/devnet/fund.mjs", action, *args],
                                input=public, text=True, stdout=subprocess.PIPE, timeout=135)
        check(result.returncode == 0, network + " " + action + " unavailable. No automatic resubmission")
        return result.stdout.strip()
    if bitcoin:
        check(local, "isolated BTC required")
        destination = "mkMruXbJUAWWaBbsLmA5JNeVksMiwruoY9"
        extra = "-e endpoint regtest "
    else:
        funds = json.loads(fixture("prepare"))
        destination, mint = funds["returnAddress"], funds["mint"]
        check(all(re.fullmatch("[1-9A-HJ-NP-Za-km-z]{32,44}", x) for x in (destination, mint)), "test fixture addresses")
        print("PASS zero prior history,", network, "0.01 SOL and 1.234567 SPL confirmed before Android review", flush=True)
        extra = ("-e endpoint local " if local else "") + "-e mint " + mint

    def inspect(action):
        return adb("shell", "am instrument -w -r -e screen settlement " + extra +
                   " -e destination " + destination + " -e rpcAction " + action + " " + m.CLIENT + "/.LockProbe").splitlines()

    def enter(name):
        wait(name)
        check("INSTRUMENTATION_RESULT: performed=yes" in inspect(name), "test field " + name)
        time.sleep(1.5)
    try:
        if local:
            local_network(password)
            connect()
        else:
            connect()
            cold_unlock(password)
        if bitcoin:
            os.environ["TEST_BTC_REVIEW"] = "1"
        else:
            os.environ["TEST_SOLANA_MINT"] = mint
        wait("balance-as-of", timeout=110)
        if bitcoin:
            wait("funded-btc")
            print("PASS Android shows exact 50 BTC in the imported Regtest account via local Esplora", flush=True)
        else:
            wait("token-row-SOL")
            wait("test-spl")
            print("PASS Release shows the test mint and SOL with only the selected ledger allowed", flush=True)
        tap("home-send-button")
        enter("send-recipient-input")
        tap("send-continue-button")
        enter("send-amount-input")
        tap("send-review-button")
        wait("send-review-screen")
        controls=wait("send-confirm-button","send-review-insufficient","send-failure",timeout=60)
        check("send-confirm-button" in controls, "no approved fee preview")
        time.sleep(2)
        controls=wait("send-confirm-button","send-failure")
        check("send-confirm-button" in controls, "no enabled confirmation")
        evidence=inspect("review")
        # Android can flatten the KeyValueRow children into sibling accessibility
        # nodes. Require all four rows, then match their full visible values inside
        # the single review scroll view. No partial recipient or ticker matching.
        fields = {"send-confirm-address","send-confirm-amount","send-review-network","send-review-fee"}
        check(fields <= controls.keys(), "missing review row")
        for field in ("reviewAmount", "reviewRecipient", "reviewNetwork"):
            check("INSTRUMENTATION_RESULT: "+field+"=yes" in evidence, "review mismatch "+field)
        fees=[int(match[1]) for s in evidence if (match:=re.fullmatch(r"INSTRUMENTATION_RESULT: reviewFee=([0-9]{1,4})",s))]
        check(len(fees)==1 and (fees[0]==446 if bitcoin else 5000<=fees[0]<10000), "unexpected fee")
        print("PASS four visible review rows, exact amount, recipient, network, fee", fees[0],
              "sat" if bitcoin else "lamports", flush=True)
        tally,blocked=report()
        check(not tally["blocked"] and not tally["salmon"] and not blocked, "test network isolation")
        if local:
            stats = json.loads((Path(os.environ["LEDGER_DIR"]) / "local-counts").read_text())
            check(stats["rpc"] > 1 and not any(tally.values()), "only the local tunnel allowed")
            print("Local RPC and subscription connections", stats, flush=True)
        else:
            check(tally["api.devnet.solana.com"] > 0, "Devnet isolation")
        # Exactly one click. On any ambiguity verify the original account; do
        # not create another transaction or tap a retry control.
        print("PASS Android review matched", network, "0.001 units and test recipient", flush=True)
        x,y,*_=controls["send-confirm-button"]
        adb("shell",f"input tap {x} {y}")
        finished=wait("tx-success-continue-button","send-failure",timeout=105)
        check("tx-success-continue-button" in finished,"Android reported transfer failure")
        if bitcoin:
            subprocess.run([sys.executable, "-I", "tests/ledger/bitcoin.py", "verify"], check=True, timeout=100)
        else:
            check(fixture("verify", destination, str(fees[0])).startswith("PASS checked test payer"),"chain settlement")
        print("PASS Release transfer confirmed once, exact recipient, amount and network fee", flush=True)
    finally:
        disconnect()
        tally, blocked = report()
        check(not tally["blocked"] and not tally["salmon"] and not blocked, "unexpected destination during payment")
    if local:
        cold_unlock(password)
        reveal_tab(network)
        wait("balance-as-of", timeout=90)
        m.offline()
        print("PASS local network still available after offline cold unlock, cached balance timestamp present", flush=True)


def audit_log(password):
    # The only credentials generated here are this AVD's disposable password
    # and an imported public test vector. No raw log bytes leave the device.
    m.require_test_avd()
    _, uid = m.smoke.installed()
    check(uid.isdecimal() and int(uid)>=10000, "log audit UID")
    # Some Android 13 tools send usage to stderr or omit --uid. Keep the
    # filter entirely on the disposable AVD. On that image scanning all
    # buffers is stricter than scanning only the wallet's retained records.
    command = r"""read -r fixture || exit 1
set -o pipefail
scope=avd
set --
if logcat --help 2>&1 | grep -F -e '--uid' >/dev/null; then
    scope=wallet
    set -- --uid=APP_UID
fi
hits=$(logcat -b main -b system -b crash -d -v brief "$@" 2>/dev/null | {
  grep -Eic -e "$fixture|abandon abandon abandon|[?&](api[_-]?key|access[_-]?token)=[a-zA-Z0-9_-]{8,}|(private[_-]?key|mnemonic|seed[_-]?phrase|secret[_-]?key)[^[:alnum:]]{1,8}[a-z0-9+/ ]{28,}|https?://([a-z0-9.-]+\.)?salmonwallet\.io/"
  code=$?
  [ "$code" = 0 ] || [ "$code" = 1 ]
}) || { echo "failed-$scope"; exit 0; }
echo "$scope $hits" """.replace("APP_UID", uid)
    try:
        count = adb("shell", "-T", command, data=password+b"\n")
    except m.smoke.Unverified:
        raise SystemExit("Log marker command unavailable on disposable device") from None
    check(count not in ("failed-wallet", "failed-avd"), "logcat or marker filter unavailable")
    check(count in ("wallet 0", "avd 0"), "log marker present or UID inspection unavailable")
    scope = "wallet UID" if count == "wallet 0" else "all AVD processes"
    print("PASS on-device log marker scan of retained main, system and crash buffers for", scope, flush=True)


def main():
    configure()
    password = secrets.token_hex(16).encode("ascii")
    if local:
        audit_log(password)
    if bitcoin:
        check(local and os.getenv("DIRECT_PAYMENT") == "true", "unexpected BTC flow")
        if migration:
            migrate_btc(password)
        else:
            import_public_vector(password)
    elif local and os.getenv("DIRECT_PAYMENT") == "true":
        # Use an already backed up public test vector for the live payment.
        # A new real wallet requires a user phrase check before its first send.
        # Its words must not be read by the instrumentation.
        import_public_vector(password)
    else:
        m.create(password, defer=os.getenv("DIRECT_BIOMETRIC") == "true")
    m.offline()
    if not migration:
        wait("wallet-header-copy-address")
    if os.getenv("DIRECT_BIOMETRIC") == "true":
        m.require_test_avd()
        wait("phrase-reminder-later")
        tap("phrase-reminder-later")
        time.sleep(1)
        check("phrase-reminder-later" not in m.screen(launcher=True), "dismissed banner")
        print("PASS deferred recovery banner dismissed", flush=True)
        before = time.monotonic()
        adb("shell", "input keyevent KEYCODE_HOME")
        time.sleep(3)
        check(adb("shell", "dumpsys window | grep -E 'mCurrentFocus=|mFocusedApp=' | "
                  "grep -Eq 'com.android.launcher3/' && echo home") == "home", "expected Android launcher")
        m.smoke.start()
        time.sleep(2)
        m.foreground("MainActivity")
        check(time.monotonic()-before < 15, "short switch elapsed")
        check(m.fingerprint_prompt() == "absent", "unexpected system prompt on short return")
        controls = m.screen(launcher=True)
        check("wallet-header-copy-address" in controls and not
              {m.smoke.LOCK, "lock-overlay", "lock-screen"} & controls.keys(), "unexpected wallet lock")
        print("PASS no password or biometric prompt on quick return with biometrics enabled", flush=True)
        adb("shell", "input keyevent KEYCODE_HOME")
        time.sleep(17)
        m.smoke.start()
        # The framework can schedule the sensor before SystemUI opens the
        # session. Wait for the actual OS dialog, not only a sensor name.
        m.require_test_avd()
        def visible_prompt():
            return adb("shell", "uiautomator dump /proc/self/fd/1 2>/dev/null | "
                       "grep -Eiq 'com.android.systemui:id/(biometric|fingerprint|auth_)' && echo visible || echo absent") == "visible"

        for _ in range(8):
            if visible_prompt():
                break
            print("Awaiting SystemUI biometric dialog", m.fingerprint_prompt(), flush=True)
            time.sleep(0.8)
        else:
            raise SystemExit("No visible OS prompt after long absence")
        print("PASS SystemUI biometric dialog visible after long absence", flush=True)
        time.sleep(1.5)
        m.touch_virtual_sensor()
        for turn in range(18):
            controls = m.screen(launcher=True)
            if "wallet-header-copy-address" in controls and not {
                    m.smoke.LOCK, "lock-screen", "lock-overlay"} & controls.keys():
                m.foreground("MainActivity")
                break
            if turn in (2, 5, 10):
                visible = visible_prompt()
                print("Post-touch system prompt visible", visible, "known controls", sorted(controls), flush=True)
                if visible and turn == 2:
                    print("Retrying one virtual touch on the same visible OS dialog", flush=True)
                    m.touch_virtual_sensor()
            time.sleep(1.25)
        else:
            m.ui_status()
            raise SystemExit("Expected Home after biometric prompt, without typing a password")
        print("PASS elapsed deadline prompted Android biometrics and virtual fingerprint unlocked", flush=True)
        adb("shell", "am force-stop " + m.WALLET)
        m.smoke.start()
        for _ in range(20):
            if m.fingerprint_prompt() in {"session", "focus", "sensor", "systemui"}:
                break
            time.sleep(0.8)
        else:
            raise SystemExit("No biometric prompt to cancel")
        time.sleep(1)
        adb("shell", "input keyevent BACK")
        wait(m.smoke.LOCK)
        m.foreground("MainActivity")
        check("lock-biometric-button" in m.screen(launcher=True), "missing retry after cancellation")
        m.enter(m.smoke.LOCK, password, launcher=True)
        tap("lock-unlock-button")
        wait("wallet-header-copy-address", timeout=95)
        time.sleep(3)
        check("phrase-reminder-later" not in m.screen(launcher=True), "dismissal did not persist")
        print("PASS cancelled Android prompt, password unlocked wallet and banner stayed dismissed", flush=True)
        audit_log(password)
        qr()
        tally, denied = report()
        check(not any(tally.values()) and not denied, "biometric offline traffic")
        return
    if os.getenv("DIRECT_PAYMENT") == "true":
        payment_flow(password)
        audit_log(password)
        return
    if os.getenv("DIRECT_ACCOUNTS") == "true":
        account_flow(password)
        audit_log(password)
        return
    if os.getenv("DIRECT_POLICY") == "true":
        settings_flow(password)
        audit_log(password)
        return
    qr()
    print("Testing cold unlock and native balance with only RPC reachable", flush=True)
    try:
        connect()
        cold_unlock(password)
        wait("balance-as-of", timeout=125)
        print("PASS new live balance snapshot rendered in fresh app with RPC only", flush=True)
        time.sleep(6)
    finally:
        disconnect()
        tally, denied = report()
    cold_unlock(password)
    m.offline()
    wait("balance-as-of")
    print("PASS offline cold unlock retained timestamped snapshot and address", flush=True)
    qr()
    import_public_vector(password)
    cold_unlock(password)
    tap("wallet-header-account-switcher")
    wait("wallets-screen")
    wait("wallets-add-wallet")
    print("PASS offline wallets list and account management controls", flush=True)
    adb("shell", "input keyevent BACK")
    tap("wallet-header-settings-button")
    wait("settings-screen")
    tap("rpc-endpoints")
    wait("rpc-test-0")
    m.offline()
    print("PASS offline settings and default RPC test control reachable", flush=True)
    check(tally["api.mainnet-beta.solana.com"] >= 1 and tally["salmon"] == 0
          and tally["blocked"] == 0 and denied == 0, "network policy or traffic expectation failed")
    print("PASS no blocked or Salmon destinations during observed Release flow", flush=True)
    audit_log(password)


if __name__ == "__main__":
    try:
        main()
    except (m.smoke.Unverified, ValueError, OSError):
        sys.exit("Direct AVD operation unavailable")
