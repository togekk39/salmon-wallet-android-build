"""Exercise real branch APKs and the original phone validator. No publication or signing."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import zipfile

BASE = Path(__file__).resolve().parents[2]
os.chdir(BASE)
sys.path.insert(0, str(BASE / "scripts"))
from releases import DIGEST, UPSTREAM, require
import mwa_track

package = runpy.run_path(str(BASE / "scripts/package-mwa.py"))["package"]
PREVIOUS_PIN = "22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1"
PIN = "7400656b72a9a9bd58364e3165eb5b5c24dd8bcb"
PAIR = {
    7: (50906309194, "93b786daa9f2f67d0ee7dc7adc6b6fdeea9bfc58", "direct-build"),
    8: (50906357397, "245e78f00e3e8f31ac9a398987c2d3a13074c282", "direct-step"),
}
PHONE = {
    "build/android-json.jar": "dfb7bae2f404cfe0b72b4d23944698cb716b7665171812a0a4d0f5926c0fac79",
    "build/lib/apksig.jar": "562cd0a88890960d2ece48e116c61f12872222f1dcc306890799382bc019b201",
    "build/lib/bc.jar": "0f1ae1e90adbdf1804f53c5bd3b5e43085ae367c0bd82f1035911a810d9e796d",
    "src/tw/local/salmon/BundleCheck.java": "6af8731f2d583112ce8708c90c92c5981918009d8989c0eea2648e7185816f55",
    "src/tw/local/salmon/Signer.java": "fc3647a09507157f44910698154c780657de04710c4760886761a8cdba02ddde",
    "src/tw/local/salmon/ApkPolicy.java": "8533fa26695070c137accee31fdc101aeda91f44f1b67c039645e7121d54156b",
    "src/tw/local/salmon/Records.java": "47ea5cc63e0e16960f6e448d5f7311975ba863b0e609fa7a4abba76ae7b865c3",
}


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def get(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{mwa_track.REPO}/{path}"], timeout=45))


def evidence(code):
    run, commit, workflow = PAIR[code]
    item = get(f"actions/runs/{run}")
    require(item["head_repository"]["full_name"] == mwa_track.REPO and
            item["head_branch"] == "codex/direct-rpc" and item["head_sha"] == commit and
            item["path"] == f".github/workflows/{workflow}.yml" and
            item["event"] == "push" and item["run_attempt"] == (1 if code == 7 else 2) and
            item["conclusion"] == "success", "Not a successful isolated upgrade")
    jobs = get(f"actions/runs/{run}/jobs")["jobs"]
    first = get(f"actions/runs/{run}/attempts/1/jobs")["jobs"]
    compile_id, verify_id = (157139300020, 157169068116) if code == 7 else (157139463543, 157174588712)
    for records, job_id, name in ((first, compile_id, "compile" if code == 7 else "candidate / compile"),
                                  (jobs, verify_id, "verify")):
        require(any(j["id"] == job_id and j["name"] == name and j["head_sha"] == commit
                    and j["conclusion"] == "success" for j in records), "Wrong compile or verify job")
    expected = {"compile", "verify"} if code == 7 else {
        "candidate / compile", "candidate / recipe", "candidate / quality", "verify"}
    require({job["name"] for job in jobs if job["conclusion"] == "success"} == expected,
            "Incomplete build, test or MWA evidence")
    subprocess.run(["git", "diff", "--exit-code", "--quiet", commit, "--",
                    "scripts/package-mwa.py", "scripts/provenance.py", "scripts/verify-apk.py",
                    "LICENSE", "NOTICE", "config", "patches", "tests/mwa/identity.patch"],
                   cwd=BASE, check=True)


def check_one(args, code, old, cp, target):
    run, recipe, _ = PAIR[code]
    folder = args.input / f"c{code}"
    digest = args.c7 if code == 7 else args.c8
    pinned = {7: "be543439c2e2ff6337b8d059add3b7c6e421e039b41abb81ecdaa40558fcdb48",
              8: "b8d367e1fe1d18c9118aeeaf54d427a0a2e753f04e2572f11296bc8b3d7b080a"}
    require(DIGEST.fullmatch(digest) and pinned[code] == digest == sha(folder / "unsigned.apk"),
            "APK differs from the pair verified on Android")
    previous = PREVIOUS_PIN if code == 7 else PIN
    files = mwa_track.resolver.changed_files(previous, PIN)
    sensitive = [f for f in files if not (f.startswith("docs/") and f.endswith(".md"))]
    if code == 7:
        # Pin the entire diff, including deletions. GitHub's compare page stops at 300 paths.
        require(len(files) == 1048 and len(sensitive) == 1031 and
                hashlib.sha256("\0".join(files).encode()).hexdigest() ==
                "249f42e99a9561bb616aa046f0ef1b074dfe7e24557ce7fd3c35e3f71a8a8f62",
                "Unexpected upstream review set")
    else:
        require(not files and not sensitive, "Same-pin upgrade changed upstream files")
    print(f"c{code} checked {len(files)} upstream paths, {len(sensitive)} sensitive", flush=True)
    review = dict(repository=mwa_track.REPO, upstream=UPSTREAM, sha=PIN, recipe=recipe,
                  runId=run, ref="refs/heads/staging", versionCode=code, versionName="1.5.0",
                  previousCode=code - 1, previousRecipe=old, previousSha=previous, previousVersion="1.5.0",
                  files=files, sensitiveFiles=sensitive,
                  sourceOfPrevious="archived", reviewBeforeSigning=True, isolatedFormatTest=True,
                  compareUrl=f"https://github.com/{UPSTREAM}/compare/{previous}...{PIN}")
    # This is the *actual* branch run and SHA. No main-branch run, release
    # ledger, artifact id or trusted release ZIP digest is synthesized here.
    binding = dict(GITHUB_REPOSITORY=mwa_track.REPO, GITHUB_RUN_ID=str(run),
                   GITHUB_SHA=recipe, CODE=str(code), OLD_CODE=str(code - 1),
                   VERSION="1.5.0", PIN=PIN, EXPECTED_DIGEST=digest)
    with tempfile.TemporaryDirectory(dir=target) as scratch:
        os.chdir(scratch)
        try:
            shutil.copytree(folder, "work/input")
            Path("work/review.json").write_text(json.dumps(review, sort_keys=True))
            package(binding)
            path = Path("isolated-format-test.zip")
            with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_STORED) as local:
                for member in sorted(Path("work/verified").iterdir()):
                    local.write(member, member.name)
            # A round trip verifies format, not a release origin. Never display
            # this local ZIP's digest, expose the ZIP, or accept it in the app.
            subprocess.run(["java", "-Xmx256m", "-cp", cp, "tw.local.salmon.VerifyCandidate",
                            path, "readback.apk", sha(path), digest, str(code), recipe, str(run)],
                           check=True, timeout=180)
        finally:
            os.chdir(BASE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Phone signer public Java project")
    parser.add_argument("input", type=Path, help="Two validated original input directories c7 and c8")
    parser.add_argument("c7", help="APK SHA-256 printed in the successful upgrade job")
    parser.add_argument("c8", help="APK SHA-256 printed in the successful upgrade job")
    args = parser.parse_args()
    args.input = args.input.resolve(strict=True)
    os.umask(0o077)
    state = json.loads(base64.b64decode(get("contents/state.json?ref=mwa-history")["content"]))
    mwa_track.validate(state)
    require(state["versionCode"] == 6 and state["sha"] == PREVIOUS_PIN and state["artifact"] == 17439033660
            and state["sha256"] == "e997f2ab31f2ab7bc2ca322a977b116401ec27509e4dc524de260cc06a6f5a3f",
            "The official predecessor changed; recheck the full pair")
    # Freeze the inspected upstream pair. A readback must never follow a
    # moving ref. The original scheduler decision is in rc8-plan.txt.
    pinned_version = mwa_track.resolver.upstream_json(PIN, "app.json")["expo"]["version"]
    require(mwa_track.archived(state) and pinned_version == "1.5.0"
            and mwa_track.next_code(state["versionCode"], state["sha"] != PIN) == 7
            and mwa_track.next_code(7, False) == 8,
            "Recorded predecessor, pinned version or allocation policy changed")
    print("PASS archived c6, fixed upstream version and adjacent scheduler codes", flush=True)
    for code in PAIR:
        evidence(code)
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp)
        jars, java = [], []
        for name, expected in PHONE.items():
            copied = target / Path(name).name
            shutil.copyfile(args.source / name, copied)
            require(sha(copied) == expected, "Phone validator changed")
            (jars if name.endswith(".jar") else java).append(str(copied))
        cp = os.pathsep.join([*jars, tmp])
        subprocess.run(["javac", "-proc:none", "-encoding", "UTF-8", "-cp", cp, "-d", tmp,
                        *java, BASE / "tests/phone/VerifyCandidate.java"], check=True)
        for code in PAIR:
            check_one(args, code, state["recipe"] if code == 7 else PAIR[7][1], cp, target)
    print("PASS temporary format fixtures removed. No release ledger, signing key or personal device used.")


if __name__ == "__main__":
    main()
