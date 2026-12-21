#!/usr/bin/env python3
"""Read an APK as data only. Expectations come from the trusted recipe, never the APK."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

PACKAGE = "io.github.togekk39.salmonwallet"
LABEL = "Salmon Wallet (Unofficial Community Build)"
MWA_PACKAGE = PACKAGE + ".mwatest"
MWA_LABEL = "Salmon Wallet (Unofficial MWA Test)"
ANDROID = "{http://schemas.android.com/apk/res/android}"
BUNDLE = "assets/index.android.bundle"
REQUIRED = {
    "android.permission.CAMERA",
    "android.permission.INTERNET",
    "android.permission.USE_BIOMETRIC",
    "com.solanamobile.seedvault.ACCESS_SEED_VAULT",
}
ALLOWED = REQUIRED | {
    "android.permission.ACCESS_NETWORK_STATE",
    "android.permission.USE_FINGERPRINT",
    "android.permission.VIBRATE",
    "android.permission.DETECT_SCREEN_CAPTURE",
}
# Cross-check packages/shared/src/api/config.ts and blockchain/solana/networks.ts.
PRODUCTION = {
    b"https://te4x28v8e0.execute-api.us-east-1.amazonaws.com/prod",
    b"https://d1fh2pwo7kzely.cloudfront.net",
    b"https://api.mainnet-beta.solana.com",
}
DIRECT = {
    b"https://api.mainnet-beta.solana.com", b"https://api.devnet.solana.com",
    b"https://api.testnet.solana.com", b"https://blockstream.info/api", b"https://mempool.space/api",
}
RETIRED = (b"te4x28v8e0.execute-api", b"vdlgzf8qjd.execute-api", b"d1fh2pwo7kzely.cloudfront",
           b"static.salmonwallet.io", b"api.salmonwallet.io", b"mobile-release.json", b"/v1/events")
NONPROD = re.compile(
    rb"(?:https?|wss?)://[a-z0-9/:._%?&=~@-]{0,256}"
    rb"(localhost|127\.[0-9]+\.|10\.0\.2\.2|\[::1\]|0\.0\.0\.0|"
    rb"staging|devnet|testnet|debug|vdlgzf8qjd\.execute-api|u\.expo\.dev)"
)
PROFILE_RECEIVER = "androidx.profileinstaller.ProfileInstallReceiver"
MWA_DEX = re.compile(r"classes(?:[2-9]|[1-9][0-9]+)?\.dex")
ELF_ABIS = {
    "arm64-v8a": (2, 183), "armeabi-v7a": (1, 40), "x86": (1, 3), "x86_64": (2, 62),
}
UNEXPECTED_PAYLOAD = re.compile(
    r"\.(?:apk|apks|xapk|aab|aar|jar|class|dex|odex|vdex|oat|so|exe|dll|bat|cmd|ps1|sh|"
    r"keystore|jks|p12|pfx|pkcs12|pk8|pem|key|kdbx)$", re.I
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sdk(tool, *args, expect=0):
    folder = "cmdline-tools/latest/bin" if tool == "apkanalyzer" else "build-tools/37.0.0"
    command = Path(os.environ["ANDROID_HOME"]) / folder / tool
    result = subprocess.run([command, *args], capture_output=True,
                            text=True, errors="replace", timeout=120, check=False)
    # Avoid printing arbitrary APK strings or Actions workflow commands.
    require(result.returncode == expect, f"{tool} validation failed")
    return result.stdout if expect == 0 else result.stdout + result.stderr


def check_mwa_surface(root, app):
    """Review changes to the public Android entry points of the MWA test family."""
    sdk_nodes = root.findall("uses-sdk")
    require(len(sdk_nodes) == 1, "missing or ambiguous Android SDK policy")
    target = sdk_nodes[0].get(ANDROID + "targetSdkVersion", "")
    require(re.fullmatch("[0-9]+", target) and int(target) >= 36, "review MWA target SDK downgrade")
    require(not any(root.findall(t) for t in ("instrumentation", "permission-tree", "permission-group")),
            "review Android instrumentation or permissions")
    for perm in root.findall("permission"):
        require(perm.get(ANDROID + "name") == MWA_PACKAGE + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
                and perm.get(ANDROID + "protectionLevel") in ("signature", "0x2", "2"),
                "review MWA permission declaration")
    for component in app:
        if component.tag not in ("activity", "activity-alias", "service", "provider", "receiver"):
            continue
        exported = component.get(ANDROID + "exported")
        filters = component.findall("intent-filter")
        if component.tag == "provider":
            require(exported == "false", "MWA provider must explicitly be private")
            continue
        if exported == "false" or (exported is None and not filters):
            continue
        # Components with filters must declare their visibility. Treat aliases as
        # independent entry points, even when the target activity is approved.
        require(exported == "true", "review implicit or unresolved MWA export")
        name = component.get(ANDROID + "name", "")
        if name.startswith("."):
            name = MWA_PACKAGE + name
        if component.tag == "receiver" and name == PROFILE_RECEIVER:
            require(component.get(ANDROID + "permission") == "android.permission.DUMP",
                    "unprotected MWA profile receiver")
            allowed = set()
        else:
            require(component.tag == "activity" and name in
                    (MWA_PACKAGE + ".MainActivity", MWA_PACKAGE + ".MwaActivity"),
                    "unexpected exported MWA component")
            allowed = {"solana-wallet"} if name.endswith(".MwaActivity") else {"salmonwallet", "exp+salmon-wallet"}
        for intent in filters:
            for data in intent.iter("data"):
                require(data.get(ANDROID + "scheme") in allowed, "unexpected external MWA URI scheme")


def check_manifest(apk, name, code, mwa_test=False):
    package, label = (MWA_PACKAGE, MWA_LABEL) if mwa_test else (PACKAGE, LABEL)
    badging = sdk("aapt", "dump", "badging", apk)
    labels = re.findall(r"^application-label[^:]*:'(.*)'$", badging, re.M)
    require(labels and set(labels) == {label}, "unexpected display name")
    launchers = re.findall(r"^launchable-activity: name='([^']+)' +label='([^']*)'", badging, re.M)
    require(len(launchers) == 1 and launchers[0][0] == package + ".MainActivity"
            and launchers[0][1] in ("", label), "unexpected launcher")

    root = ET.fromstring(sdk("apkanalyzer", "manifest", "print", apk))
    require(root.tag == "manifest" and root.get("package") == package, "wrong package ID")
    require(root.get(ANDROID + "versionName") == name and root.get(ANDROID + "versionCode") == str(code)
            and root.get(ANDROID + "versionCodeMajor", "0") == "0", "wrong version")
    require("split" not in root.attrib and ANDROID + "sharedUserId" not in root.attrib,
            "split APK or shared user")
    require(len(root.findall("application")) == 1, "expected one application")
    app = root.find("application")
    require(app.get(ANDROID + "allowBackup") == "false", "backups must be disabled")
    for attr in ("debuggable", "testOnly", "usesCleartextTraffic", "isSplitRequired"):
        require(app.get(ANDROID + attr, "false") == "false", f"unsafe android:{attr}")
    require(ANDROID + "networkSecurityConfig" not in app.attrib, "review custom network security config")
    require("application-debuggable" not in badging, "debuggable APK")
    metadata = app.findall("meta-data")
    enabled = [m.get(ANDROID + "value") for m in metadata if m.get(ANDROID + "name") == "expo.modules.updates.ENABLED"]
    require(enabled == ["false"] and not any(m.get(ANDROID + "name") == "expo.modules.updates.EXPO_UPDATE_URL"
                                              for m in metadata), "Expo OTA must be explicitly disabled")
    for provider in app.findall("provider"):
        for authority in provider.get(ANDROID + "authorities", "").split(";"):
            require(authority.startswith(package + ".")
                    and (mwa_test or not authority.startswith(MWA_PACKAGE + ".")), "review provider authority")
    # Check discovery on the same exported activity/filter, not a scheme literal elsewhere.
    activities = [a for a in app.findall("activity")
                  if a.get(ANDROID + "name") in (".MwaActivity", package + ".MwaActivity")]
    require(len(activities) == 1 and activities[0].get(ANDROID + "exported") == "true"
            and activities[0].get(ANDROID + "enabled", "true") == "true", "missing exported MWA activity")
    filters = set()
    for intent in activities[0].findall("intent-filter"):
        if [d.attrib for d in intent.findall("data")] == [{ANDROID + "scheme": "solana-wallet"}]:
            actions = frozenset(a.get(ANDROID + "name") for a in intent.findall("action"))
            categories = frozenset(c.get(ANDROID + "name") for c in intent.findall("category"))
            filters.add((actions, categories))
    default = "android.intent.category.DEFAULT"
    require((frozenset(["android.intent.action.VIEW"]),
             frozenset([default, "android.intent.category.BROWSABLE"])) in filters,
            "missing MWA discovery intent")
    if mwa_test:
        require((frozenset(), frozenset([default])) in filters, "missing secondary MWA discovery intent")
    permissions = {e.get(ANDROID + "name", "") for e in root if e.tag.startswith("uses-permission")}
    require(REQUIRED <= permissions, "missing wallet permissions")
    extra = sorted(permissions - ALLOWED - {package + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"})
    require(not extra, "unapproved permissions " + json.dumps(extra))
    if mwa_test:
        check_mwa_surface(root, app)
    return sorted(permissions)


def check_mwa_entry(entry, header):
    """Reject obvious packaged keys or extra programs before signing a test build."""
    name = entry.filename
    if name == "assets/expo-root.pem":
        # The Expo runtime ships a public CA even with OTA disabled.
        require(entry.file_size <= 16384 and re.fullmatch(
            rb"-----BEGIN CERTIFICATE-----\r?\n(?:[A-Za-z0-9+/=]+\r?\n)+-----END CERTIFICATE-----\s*",
            header), "unexpected Expo public certificate format")
        return
    if MWA_DEX.fullmatch(name):
        require(header.startswith(b"dex\n"), "bad MWA dex")
        return
    native = re.fullmatch(r"lib/([^/]+)/lib[A-Za-z0-9_.+\-]+\.so", name)
    if native:
        abi = native[1]
        require(abi in ELF_ABIS, "unexpected native ABI")
        kind, machine = ELF_ABIS[abi]
        require(header.startswith(b"\x7fELF" + bytes([kind, 1])) and
                header[16:20] == bytes([3, 0, machine, 0]), "invalid MWA shared library")
        return
    require(not UNEXPECTED_PAYLOAD.search(name) and not name.startswith("lib/"),
            "unexpected MWA executable or key file")
    require(not header.startswith((b"PK\x03\x04", b"dex\n", b"cdex", b"\x7fELF", b"MZ", b"#!")),
            "unexpected embedded MWA executable or archive")
    require(not re.match(rb"\s*-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----", header),
            "unexpected MWA private key material")


def scan(archive, entry, findings, require_production=False, direct=False):
    """Inspect Android UTF-16 strings and ASCII literals without extracting files."""
    name = entry.filename
    kind = "JS bundle" if name == BUNDLE else "DEX" if name.endswith(".dex") else "other resources"
    required_urls = DIRECT if direct else PRODUCTION
    missing = required_urls.copy()
    previous = b""
    with archive.open(entry) as stream:
        while chunk := stream.read(1024 * 1024):
            if require_production and not previous:
                check_mwa_entry(entry, chunk[:16384])
            data = previous + chunk
            previous = data[-1024:]
            normalized = data.lower().replace(b"\0", b"").replace(b"\\/", b"/")
            if name == BUNDLE:
                missing -= {url for url in required_urls if url in normalized}
            if direct:
                for retired in RETIRED:
                    require(retired not in normalized, "retired endpoint marker in " + kind + ": " + retired.decode())
            for match in NONPROD.finditer(normalized):
                findings.add(f"{kind} contains endpoint marker {match[1].decode('ascii')}")
    if name == BUNDLE and missing:
        require(not require_production, "JS bundle missing expected production URL(s)")
        findings.add("JS bundle missing expected production URL(s) " + ", ".join(x.decode() for x in sorted(missing)))


def check_archive(apk, signed, require_production=False, direct=False):
    findings, abis = set(), set()
    with zipfile.ZipFile(apk) as z:
        entries = z.infolist()
        names = set(z.namelist())
        require(len(entries) == len(names) and len(entries) < 50000, "duplicate or excessive ZIP entries")
        require(sum(e.file_size for e in entries) < 2**31, "unreasonable decompressed size")
        require({"AndroidManifest.xml", "classes.dex", "resources.arsc", BUNDLE} <= names, "missing APK payload")
        if require_production:
            dexes = {n for n in names if MWA_DEX.fullmatch(n)}
            require(dexes == {"classes.dex"} | {f"classes{i}.dex" for i in range(2, len(dexes) + 1)},
                    "unexpected MWA multidex layout")
        if not signed:
            with apk.open("rb") as f:
                f.seek(z.start_dir - 16)
                require(f.read(16) != b"APK Sig Block 42", "unexpected APK signing block")
            require(not any(re.fullmatch(r"META-INF/[^/]+\.(SF|RSA|DSA|EC)", n, re.I) for n in names),
                    "unexpected JAR signature")
        for entry in entries:
            n = entry.filename
            require(n == entry.orig_filename and not n.startswith("/") and "\\" not in n
                    and ".." not in n.split("/") and not (entry.flag_bits & 1), "unsafe ZIP entry")
            if require_production and not entry.file_size:
                check_mwa_entry(entry, b"")
            if n == "classes.dex":
                with z.open(entry) as dex:
                    require(dex.read(4) == b"dex\n", "bad dex")
            if lib := re.fullmatch(r"lib/([^/]+)/[^/]+\.so", n):
                abi = lib[1]
                require(abi in {"arm64-v8a", "armeabi-v7a", "x86_64", "x86"}, "unexpected ABI")
                abis.add(abi)
                if abi == "arm64-v8a":
                    with z.open(entry) as so:
                        hdr = so.read(20)
                    require(hdr.startswith(b"\x7fELF\x02\x01") and hdr[16:20] == b"\x03\x00\xb7\x00",
                            "invalid arm64 library header")
            scan(z, entry, findings, require_production, direct)
        require(z.getinfo(BUNDLE).file_size > 0, "empty JS bundle")
        require("arm64-v8a" in abis, "missing arm64-v8a")
    return sorted(abis), sorted(findings)


def verify(args):
    apk = args.apk.absolute()
    mwa_test = args.mode in ("mwa-unsigned", "mwa-signed")
    signed = args.mode in ("signed", "mwa-signed")
    package = MWA_PACKAGE if mwa_test else PACKAGE
    require(apk.is_file() and not apk.is_symlink() and apk.stat().st_size < 2**30, "invalid APK file")
    require(args.package == package and args.version and 1 <= args.code <= 2100000000, "invalid identity")
    if signed:
        require(re.fullmatch(r"[a-f0-9]{64}", args.pin or ""), "expected lowercase certificate SHA-256")
    else:
        require(args.pin is None, "unsigned APK must not have a certificate")
    abis, warnings = check_archive(apk, signed, require_production=mwa_test, direct=mwa_test and args.code >= 7)
    if args.mode != "candidate" and not mwa_test:
        require(not warnings, "production checks failed " + json.dumps(warnings))
    sdk("zipalign", "-c", "-P", "16", "4", apk)
    report = sdk("apksigner", "verify", "--verbose", "--print-certs", apk, expect=0 if signed else 1)
    if signed:
        # Build Tools 37 labels a single v3 signer as "V3.0 Signer:".
        certs = [line for line in report.splitlines() if "certificate SHA-256 digest:" in line]
        require(certs == [f"V3.0 Signer: certificate SHA-256 digest: {args.pin}"]
                and "Number of signers: 1" in report.splitlines(), "wrong signing certificate")
        for scheme in ("v2", "v3"):
            require(f"Verified using {scheme} scheme (APK Signature Scheme {scheme}): true" in report,
                    f"missing {scheme} signature")
        require("android debug" not in report.lower(), "debug signing identity")
    else:
        require("ERROR: Missing META-INF/MANIFEST.MF" in report, "unexpected signature state")
    permissions = check_manifest(apk, args.version, args.code, mwa_test)
    with apk.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return dict(packageId=package, versionName=args.version, versionCode=args.code, abi=abis,
                permissions=permissions, sha256=digest, certificateSha256=args.pin, warnings=warnings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("candidate", "unsigned", "signed", "mwa-unsigned", "mwa-signed"))
    parser.add_argument("apk", type=Path)
    parser.add_argument("package")
    parser.add_argument("version")
    parser.add_argument("code", type=int)
    parser.add_argument("pin", nargs="?")
    try:
        print(json.dumps(verify(parser.parse_args()), sort_keys=True))
    except ValueError as error:
        sys.exit(f"APK rejected: {error}")
    except (KeyError, OSError, ET.ParseError, zipfile.BadZipFile, subprocess.TimeoutExpired) as error:
        sys.exit(f"APK inspection failed ({type(error).__name__}). Check APK and Android SDK installation.")
