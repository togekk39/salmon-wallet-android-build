"""Build the offline-signing bundle only after the emulator job has passed."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from provenance import CONFIG, INPUT, REPO, checksums, digest, read_tools
from releases import DIGEST, MAX_CODE, UPSTREAM, VERSION, checked_sha, require

PACKAGE = "io.github.togekk39.salmonwallet.mwatest"
PATCHES = ("patches/01-community.patch", "tests/mwa/identity.patch",
           "patches/02-unsigned.patch", "patches/mwa/03-r8.patch")
SEED_PATCH = "patches/mwa/04-seed-length.patch"
REVIEW = Path("work/review.json")
OUTPUT = Path("work/verified")


def validate_review(env, policy, review):
    require(env["GITHUB_REPOSITORY"] == REPO and policy["applicationId"] == PACKAGE
            and DIGEST.fullmatch(policy["certificateSha256"]), "Unexpected MWA identity")
    require(re.fullmatch("[1-9][0-9]*", env["GITHUB_RUN_ID"])
            and re.fullmatch("[1-9][0-9]*", env["CODE"]) and VERSION.fullmatch(env["VERSION"])
            and DIGEST.fullmatch(env["EXPECTED_DIGEST"]), "Invalid job binding")
    expected = {
        "repository": REPO, "upstream": UPSTREAM, "sha": checked_sha(env["PIN"]),
        "recipe": checked_sha(env["GITHUB_SHA"]), "runId": int(env["GITHUB_RUN_ID"]),
        "versionName": env["VERSION"], "versionCode": int(env["CODE"]),
    }
    require(all(type(review[k]) is type(v) and review[k] == v for k, v in expected.items()),
            "Review does not belong to this candidate")
    old = review["previousCode"]
    require(type(old) is int and policy["lastSignedCode"] <= old
            and old + 1 == expected["versionCode"] <= MAX_CODE
            and ("OLD_CODE" not in env or env["OLD_CODE"] == str(old)), "Invalid update sequence")
    require(isinstance(review["files"], list) and all(isinstance(p, str) for p in review["files"]),
            "Invalid change list")
    expected["previousCode"] = old
    if "sourceOfPrevious" in review:
        require(review["sourceOfPrevious"] in ("archived", "rebuilt"), "Unknown predecessor source")
        expected["sourceOfPrevious"] = review["sourceOfPrevious"]
    return expected


def package(env):
    require(not OUTPUT.exists() and not OUTPUT.is_symlink(), "Existing output")
    require(not INPUT.parent.is_symlink() and not INPUT.is_symlink() and REVIEW.is_file()
            and not REVIEW.is_symlink() and REVIEW.stat().st_size < 16 * 1024 * 1024,
            "Invalid review or input path")
    policy = json.loads((ROOT / "config/mwa-signer.json").read_text())
    raw = REVIEW.read_bytes()
    expected = validate_review(env, policy, json.loads(raw))
    tools = read_tools()
    # Only the trusted verifier is executed. Its expectations come from job outputs.
    apk = json.loads(subprocess.check_output([
        sys.executable, "-I", ROOT / "scripts/verify-apk.py", "mwa-unsigned",
        INPUT / "unsigned.apk", PACKAGE, env["VERSION"], env["CODE"],
    ], timeout=600))
    require(apk["sha256"] == env["EXPECTED_DIGEST"] and apk["certificateSha256"] is None
            and apk["packageId"] == PACKAGE and apk["versionName"] == env["VERSION"]
            and apk["versionCode"] == expected["versionCode"], "APK differs from emulator input")
    # The pin identifies the owner's future signing key. CI's emulator key is disposable.
    patches = PATCHES + ((SEED_PATCH,) if expected["versionCode"] >= 6 else ())
    public = CONFIG["public_config"]
    if expected["versionCode"] >= 7:
        patches += ("patches/mwa/05-direct-rpc.patch", "patches/mwa/06-reviewed-lock.patch",
                    "patches/mwa/07-direct-recovery.patch")
        public = {k: v for k, v in public.items() if k not in {
            "EXPO_PUBLIC_API_URL", "EXPO_PUBLIC_STATIC_API_URL", "EXPO_PUBLIC_ANALYTICS_URL"}}
    if expected["versionCode"] >= 9:
        patches += ("patches/mwa/08-android-access.patch",)
    if expected["versionCode"] >= 10:
        patches += ("patches/mwa/09-return-grace.patch",)
    if expected["versionCode"] >= 11:
        fork = json.loads(raw)["fork"]
        require(fork["source"] == checked_sha(env["FORK_SOURCE"])
                and fork["snapshot"] == checked_sha(env["FORK_SNAPSHOT"]) and fork["repository"] == REPO,
                "Fork review mismatch")
        expected["fork"] = fork
        patches = ("patches/02-unsigned.patch", "patches/mwa/03-r8.patch")
    info = dict(expected, schema=1, channel="mwa-test", packageId=PACKAGE,
                certificateSha256=policy["certificateSha256"], sha256=apk["sha256"], signed=False,
                abi=apk["abi"], permissions=apk["permissions"], warnings=apk["warnings"],
                tools=tools, publicConfig=public,
                patches={name: digest(ROOT / name) for name in patches},
                runUrl=f"https://github.com/{REPO}/actions/runs/{expected['runId']}",
                mwaVerified=True, upgradeVerified=True,
                scope="Android 36 AOSP x86_64, disposable signing key, Devnet MWA authorization, "
                      "in-place upgrade, retained lock, same-account authorization and launcher unlock.")
    with tempfile.TemporaryDirectory(dir=OUTPUT.parent) as directory:
        stage = Path(directory)
        for filename in ("LICENSE", "NOTICE"):
            shutil.copyfile(ROOT / filename, stage / filename)
        for filename in ("unsigned.apk", "tools.json"):
            shutil.copyfile(INPUT / filename, stage / filename)
        require(digest(stage / "unsigned.apk") == info["sha256"]
                and json.loads((stage / "tools.json").read_text()) == tools, "Input changed while copying")
        (stage / REVIEW.name).write_bytes(raw)
        (stage / "build-info.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")
        (stage / "SHA256SUMS.txt").write_text(checksums(sorted(stage.iterdir())))
        stage.rename(OUTPUT)
    print("Verified unsigned MWA APK SHA-256 " + info["sha256"])


if __name__ == "__main__":
    try:
        package(os.environ)
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"MWA bundle rejected ({type(exc).__name__}). Check the run, review and APK inputs.")
