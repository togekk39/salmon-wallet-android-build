#!/usr/bin/env python3
"""Local-only signing for one dedicated MWA test installation family. Never a production release."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "io.github.togekk39.salmonwallet.mwatest"
POLICY = json.loads((ROOT / "config/mwa-signer.json").read_text())
BUILD = json.loads((ROOT / "config/mwa-test.json").read_text())


def require(value, msg):
    if not value:
        raise SystemExit(msg)


def run(command):
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    require(proc.returncode == 0, f"Failed {Path(command[0]).name} check. No credentials logged.")
    return proc.stdout


def verify(apk, code, signed=False):
    args = [sys.executable, "-I", ROOT / "scripts/verify-apk.py", "mwa-signed" if signed else "mwa-unsigned",
            apk, PACKAGE, BUILD["version"], str(code)]
    if signed:
        args.append(POLICY["certificateSha256"])
    return json.loads(run(args))


@contextmanager
def locked_history(folder, cert):
    # Serialize local runs. Always restore this file with the key on a new machine.
    path = folder / "signed-versions.json"
    lock = folder / ".signing-lock"
    lock.mkdir()
    try:
        history = json.loads(path.read_text()) if path.exists() else {
            "applicationId": PACKAGE, "certificateSha256": cert, "versions": []}
        require(history["applicationId"] == PACKAGE and history["certificateSha256"] == cert,
                "Wrong local signing history")
        rows = history["versions"]
        codes = [row["versionCode"] for row in rows]
        require(codes == list(range(1, len(codes) + 1)) and len(codes) >= POLICY["lastSignedCode"],
                "Missing or stale history. Restore the latest backup before signing.")
        yield rows
        tmp = path.with_suffix(".new")
        tmp.write_text(json.dumps(history, indent=2) + "\n")
        os.replace(tmp, path)
    finally:
        lock.rmdir()


def sign(args):
    os.umask(0o077)
    require("GITHUB_ACTIONS" not in os.environ and not (ROOT / "work/upstream").exists(),
            "Use a clean offline recipe checkout with no upstream scripts")
    code, cert = args.code, POLICY["certificateSha256"]
    require(POLICY["applicationId"] == BUILD["applicationId"] == PACKAGE and
            re.fullmatch(r"[0-9a-f]{64}", cert), "Wrong MWA test identity")
    require(code in (BUILD["versionCode"], BUILD["upgradeVersionCode"]) and 1 <= code <= 2100000000,
            "Expected a reviewed test build code")
    require(args.input.is_file() and not args.input.is_symlink() and not args.output.exists()
            and not args.output.is_symlink(), "Missing input or existing output")
    for file in (args.keystore, args.password_file):
        require(file.is_file() and not file.is_symlink() and not file.resolve().is_relative_to(ROOT),
                "Keep credentials outside the checkout")
        if os.name == "posix":
            require(file.stat().st_mode & 0o077 == 0, "Restrict credential access to its owner (chmod 600)")
    with locked_history(args.keystore.parent, cert) as history, tempfile.TemporaryDirectory() as tmp:
        require(code == len(history) + 1, "Only the next unused versionCode may be signed")
        unsigned, signed = Path(tmp) / "unsigned.apk", Path(tmp) / "signed.apk"
        shutil.copyfile(args.input, unsigned)
        before = verify(unsigned, code)
        require(before["sha256"] == args.sha256, "APK digest differs from the independently checked input")
        der = run(["keytool", "-exportcert", "-keystore", args.keystore, "-alias", "mwatest",
                   "-storepass:file", args.password_file])
        require(hashlib.sha256(der).hexdigest() == cert, "Wrong signing certificate")
        signer = Path(os.environ["ANDROID_HOME"]) / "build-tools/37.0.0/apksigner"
        password = "file:" + str(args.password_file.resolve())
        run([signer, "sign", "--ks", args.keystore, "--ks-key-alias", "mwatest",
             "--ks-pass", password, "--alignment-preserved", "true", "--v1-signing-enabled", "false",
             "--v2-signing-enabled", "true", "--v3-signing-enabled", "true", "--v4-signing-enabled",
             "false", "--out", signed, unsigned])
        after = verify(signed, code, True)
        require(all(after[k] == before[k] for k in ("abi", "packageId", "versionCode", "versionName",
                                                      "permissions", "warnings")), "Signed APK changed")
        row = dict(after, upstream_sha=BUILD["sha"], unsigned_sha256=before["sha256"])
        with args.output.open("xb") as target, signed.open("rb") as source:
            shutil.copyfileobj(source, target)
        history.append(row)
    print(json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("input", "output", "keystore", "password-file"):
        parser.add_argument("--" + field, required=True, type=Path)
    parser.add_argument("--code", required=True, type=int)
    parser.add_argument("--sha256", required=True)
    sign(parser.parse_args())
