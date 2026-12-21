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
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "io.github.togekk39.salmonwallet.mwatest"
POLICY = json.loads((ROOT / "config/mwa-signer.json").read_text())
BUILD = json.loads((ROOT / "config/mwa-test.json").read_text())
MAX_CODE = 2_100_000_000
BASELINE = 4
UPSTREAM = "Salmon-HQ/salmon-wallet-frontend"
REPOSITORY = "togekk39/salmon-wallet-android-build"
FILES = {"unsigned.apk", "build-info.json", "review.json", "tools.json", "LICENSE", "NOTICE"}
CHECKSUMS = "SHA256SUMS.txt"


def require(value, msg):
    if not value:
        raise SystemExit(msg)


def run(command):
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    require(proc.returncode == 0, f"Failed {Path(command[0]).name} check. No credentials logged.")
    return proc.stdout


def unique_keys(pairs):
    data = dict(pairs)
    require(len(pairs) == len(data), "Duplicate metadata field")
    return data


def read_bundle(bundle, apk, expected, bundle_digest):
    """Never unpack paths or execute tools from a download. Trust the independent digest."""
    with bundle.open("rb") as src:
        require(isinstance(bundle_digest, str) and re.fullmatch(r"[0-9a-f]{64}", bundle_digest)
                and hashlib.file_digest(src, "sha256").hexdigest() == bundle_digest,
                "Bundle SHA-256 does not match the verified GitHub artifact")
        src.seek(0)
        with zipfile.ZipFile(src) as z:
            entries = z.infolist()
            require(len(entries) == len(FILES) + 1 and set(z.namelist()) == FILES | {CHECKSUMS},
                    "Unexpected or duplicate files in the verified ZIP")
            for entry in entries:
                limit = (1 << 30) if entry.filename == "unsigned.apk" else (16 << 20)
                require(entry.orig_filename == entry.filename and 0 < entry.file_size < limit
                        and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
                        and not (entry.flag_bits & 1) and not (entry.external_attr & 0x10)
                        and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                        "Unsafe ZIP member")
            checks = {}
            for line in z.read(CHECKSUMS).decode("ascii").splitlines():
                digest, _, name = line.partition("  ")
                require(name in FILES and name not in checks and re.fullmatch("[0-9a-f]{64}", digest),
                        "Invalid checksum list")
                checks[name] = digest
            require(checks.keys() == FILES and checks["unsigned.apk"] == expected,
                    "Missing checksums or APK digest differs from the independently checked input")
            metadata = {}
            for name in FILES - {"unsigned.apk"}:
                payload = z.read(name)
                require(hashlib.sha256(payload).hexdigest() == checks[name], "Bundled file checksum mismatch")
                if name.endswith(".json"):
                    metadata[name] = json.loads(payload, object_pairs_hook=unique_keys)
                    require(isinstance(metadata[name], dict), "Invalid build metadata")
            info, review = metadata["build-info.json"], metadata["review.json"]
            fields = ("repository", "upstream", "sha", "recipe", "runId", "versionName", "versionCode", "previousCode")
            require(all(type(review[k]) is type(info[k]) and review[k] == info[k] for k in fields)
                    and info["tools"] == metadata["tools.json"] and info["signed"] is False,
                    "Mismatched review or build metadata")
            require(type(info["schema"]) is int and info["schema"] == 1
                    and info["channel"] == "mwa-test" and info["repository"] == REPOSITORY
                    and info["upstream"] == UPSTREAM and info["packageId"] == PACKAGE
                    and info["certificateSha256"] == POLICY["certificateSha256"]
                    and info["sha256"] == expected and info["mwaVerified"] is True
                    and info["upgradeVerified"] is True and type(info["runId"]) is int and info["runId"] > 0
                    and all(re.fullmatch("[0-9a-f]{40}", info[k]) for k in ("sha", "recipe"))
                    and re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", info["versionName"])
                    and type(info["previousCode"]) is int and type(info["versionCode"]) is int
                    and BASELINE <= info["previousCode"] == info["versionCode"] - 1 < MAX_CODE
                    and all(isinstance(info.get(k), list) and all(isinstance(v, str) for v in info[k])
                            for k in ("permissions", "abi", "warnings")),
                    "Unverified or incompatible MWA build information")
            require(review.get("reviewBeforeSigning") is True and review.get("ref") == "refs/heads/staging"
                    and review.get("sourceOfPrevious") in ("archived", "rebuilt")
                    and review["sourceOfPrevious"] == info.get("sourceOfPrevious")
                    and re.fullmatch(r"[0-9a-f]{40}", review.get("previousSha", ""))
                    and review.get("compareUrl") ==
                    f"https://github.com/{UPSTREAM}/compare/{review['previousSha']}...{info['sha']}"
                    and isinstance(review.get("files"), list)
                    and all(isinstance(p, str) and p for p in review["files"])
                    and review.get("sensitiveFiles") == [p for p in review["files"]
                                                         if not (p.startswith("docs/") and p.endswith(".md"))],
                    "Missing or invalid MWA review")
            with z.open("unsigned.apk") as source, apk.open("xb") as output:
                shutil.copyfileobj(source, output)
            return info, review


def confirm_review(info, review, last):
    """Ask only after the bundle and report match the locally inspected APK."""
    code = info["versionCode"]
    print(f"MWA {info['versionName']} / c{code} / {info['sha']}\n"
          f"https://github.com/{REPOSITORY}/actions/runs/{info['runId']}\n"
          f"{review['compareUrl']}\n建置設定 {info['recipe']}\n"
          f"檔案變更 {len(review['files'])}，需審查 {len(review['sensitiveFiles'])}\n"
          f"權限 {json.dumps(info['permissions'])}\n警告 {json.dumps(info['warnings'])}",
          file=sys.stderr)
    if last != info["previousCode"]:
        print(f"注意跳版。只驗證自 c{info['previousCode']} 升級，最後一次本機簽署是 c{last}。", file=sys.stderr)
    if info["sourceOfPrevious"] == "rebuilt":
        print("前版檔案已過期，升級驗證使用重建的前版。", file=sys.stderr)
    print("MWA 測試版允許特定已知的中度相依套件通報。請勿匯入真實助記詞或存入資產。", file=sys.stderr)
    print(f"確認已審查變更、依賴通報和警告後，輸入 SIGN {code} 繼續，其他輸入將停止。",
          file=sys.stderr, flush=True)
    require(sys.stdin.readline(64).strip() == f"SIGN {code}", "Signing cancelled before key access")


def verify(apk, code, version, signed=False):
    args = [sys.executable, "-I", ROOT / "scripts/verify-apk.py", "mwa-signed" if signed else "mwa-unsigned",
            apk, PACKAGE, version, str(code)]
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
        require(not path.is_symlink(), "Invalid signing history path")
        history = json.loads(path.read_text(), object_pairs_hook=unique_keys) if path.exists() else {
            "applicationId": PACKAGE, "certificateSha256": cert, "versions": []}
        require(history["applicationId"] == PACKAGE and history["certificateSha256"] == cert,
                "Wrong local signing history")
        rows = history["versions"]
        codes = [row["versionCode"] for row in rows]
        # Preserve the initial series, then allow newer verified builds to skip unused codes.
        minimum = POLICY["lastSignedCode"]
        first = min(minimum, BASELINE)
        require(codes[:first] == list(range(1, first + 1))
                and all(type(c) is int and 1 <= c <= MAX_CODE for c in codes)
                and all(a < b for a, b in zip(codes, codes[1:]))
                and (codes[-1] if codes else 0) >= minimum
                and all(row["packageId"] == PACKAGE and row["certificateSha256"] == cert for row in rows),
                "Missing or stale history. Restore the latest backup before signing.")
        yield rows
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as tmp:
            tmp.write(json.dumps(history, indent=2) + "\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        lock.rmdir()


def sign(args):
    os.umask(0o077)
    require("GITHUB_ACTIONS" not in os.environ and not (ROOT / "work/upstream").exists(),
            "Use a clean offline recipe checkout with no upstream scripts")
    cert = POLICY["certificateSha256"]
    src = args.bundle or args.input
    require(POLICY["applicationId"] == BUILD["applicationId"] == PACKAGE and
            re.fullmatch(r"[0-9a-f]{64}", cert), "Wrong MWA test identity")
    require(re.fullmatch("[0-9a-f]{64}", args.sha256), "Expected independent lowercase APK SHA-256")
    require(src.is_file() and not src.is_symlink() and src.stat().st_size < (2 << 30) and not args.output.exists()
            and not args.output.is_symlink(), "Missing input or existing output")
    for file in (args.keystore, args.password_file):
        require(file.is_file() and not file.is_symlink() and not file.resolve().is_relative_to(ROOT),
                "Keep credentials outside the checkout")
        if os.name == "posix":
            require(file.stat().st_mode & 0o077 == 0, "Restrict credential access to its owner (chmod 600)")
    with locked_history(args.keystore.parent, cert) as history, tempfile.TemporaryDirectory() as tmp:
        unsigned, signed = Path(tmp) / "unsigned.apk", Path(tmp) / "signed.apk"
        last = history[-1]["versionCode"] if history else 0
        if args.bundle:
            info, review = read_bundle(src, unsigned, args.sha256, args.bundle_sha256)
            code, version, sha = info["versionCode"], info["versionName"], info["sha"]
            require(code > last, "Duplicate or downgraded versionCode")
        else:
            code, version, sha = args.code, BUILD["version"], BUILD["sha"]
            require(code in (BUILD["versionCode"], BUILD["upgradeVersionCode"]) and 1 <= code <= MAX_CODE,
                    "Expected a reviewed test build code")
            require(code == last + 1, "Only the next unused versionCode may be signed")
            shutil.copyfile(src, unsigned)
        with unsigned.open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == args.sha256,
                    "APK digest differs from the independently checked input")
        before = verify(unsigned, code, version)
        require(before["sha256"] == args.sha256, "APK changed during inspection")
        if args.bundle:
            require(all(info[k] == before[k] for k in ("abi", "permissions", "warnings")),
                    "Bundled report does not match local APK inspection")
            confirm_review(info, review, last)
        der = run(["keytool", "-exportcert", "-keystore", args.keystore, "-alias", "mwatest",
                   "-storepass:file", args.password_file])
        require(hashlib.sha256(der).hexdigest() == cert, "Wrong signing certificate")
        signer = Path(os.environ["ANDROID_HOME"]) / "build-tools/37.0.0/apksigner"
        password = "file:" + str(args.password_file.resolve())
        run([signer, "sign", "--ks", args.keystore, "--ks-key-alias", "mwatest",
             "--ks-pass", password, "--alignment-preserved", "true", "--v1-signing-enabled", "false",
             "--v2-signing-enabled", "true", "--v3-signing-enabled", "true", "--v4-signing-enabled",
             "false", "--out", signed, unsigned])
        after = verify(signed, code, version, True)
        require(all(after[k] == before[k] for k in ("abi", "packageId", "versionCode", "versionName",
                                                      "permissions", "warnings")), "Signed APK changed")
        row = dict(after, upstream_sha=sha, unsigned_sha256=before["sha256"])
        if args.bundle:
            row.update(recipe_sha=info["recipe"], run_id=info["runId"], tested_from=info["previousCode"])
        with args.output.open("xb") as target, signed.open("rb") as source:
            shutil.copyfileobj(source, target)
        history.append(row)
    print(json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bundle", type=Path, help="Verified GitHub Actions ZIP (do not extract)")
    source.add_argument("--input", type=Path, help="Legacy manually reviewed unsigned APK")
    for field in ("output", "keystore", "password-file"):
        parser.add_argument("--" + field, required=True, type=Path)
    parser.add_argument("--code", type=int, help="Required for legacy --input only")
    parser.add_argument("--sha256", required=True, help="Independent unsigned APK SHA-256 from trusted workflow")
    parser.add_argument("--bundle-sha256", help="Independent ZIP SHA-256 from GitHub, required with --bundle")
    args = parser.parse_args()
    if args.input and (args.code is None or args.bundle_sha256 is not None):
        parser.error("--input requires --code and cannot use --bundle-sha256")
    if args.bundle and (args.code is not None or not args.bundle_sha256):
        parser.error("--bundle requires --bundle-sha256 and reads the Android versionCode from verified metadata")
    try:
        sign(args)
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, subprocess.TimeoutExpired,
            zipfile.BadZipFile) as exc:
        sys.exit(f"Signing stopped ({type(exc).__name__}). Check the bundle, SDK and current signing history.")
