"""Reconstruct provenance on clean runners. Never execute artifacts or upstream scripts."""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

from releases import DIGEST, UPSTREAM, checked_sha, github, require

REPO = "togekk39/salmon-wallet-android-build"
WORKFLOW = ".github/workflows/track-upstream.yml"
CONFIG = json.loads(Path("config/upstream.json").read_text())
TOOLS = json.loads(Path("config/toolchain.json").read_text())
INPUT = Path("work/input")
OUTPUT = Path("work/signed")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checksums(paths):
    return "".join(f"{digest(p)}  {p.name}\n" for p in paths)


def sbom(lock):
    """A flat, repository-wide npm inventory, including development dependencies."""
    require(lock.startswith("lockfileVersion: '9.0'"), "Review changed pnpm format")
    packages = lock.split("\npackages:\n", 1)[1].split("\nsnapshots:\n", 1)[0]
    components = []
    for line in packages.splitlines():
        if not re.match(r"^  \S", line):
            continue
        match = re.fullmatch(r"  '?((?:@[\w.-]+/)?[\w.-]+)@([\w.+-]+)'?:", line)
        require(match, "Unknown lock entry")
        name, version = match.groups()
        components.append({"type": "library", "name": name, "version": version,
                           "purl": f"pkg:npm/{quote(name)}@{quote(version)}"})
    require(components, "Empty npm inventory")
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1, "components": components}


def approve(env, cfg):
    stable = cfg["stable"]
    require(stable and cfg["repository"] == UPSTREAM and cfg["applicationId"] == "io.github.togekk39.salmonwallet"
            and DIGEST.fullmatch(cfg["certificateSha256"] or "") and stable["sha"] == checked_sha(env["PIN"])
            and stable.get("reviewed") is True, "Missing approved identity, stable review or certificate")
    require(env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REF"] == "refs/heads/main"
            and env["GITHUB_EVENT_NAME"] in ("schedule", "workflow_dispatch")
            and env["GITHUB_WORKFLOW_REF"] == f"{REPO}/{WORKFLOW}@refs/heads/main",
            "Only the default-branch tracker may request a signature")
    require(DIGEST.fullmatch(env["UNSIGNED_HASH"]) and env["CODE"].isdigit(), "Bad candidate binding")
    return stable


def artifact(env, kind):
    run_id, attempt, artifact_id = (env[k] for k in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "ARTIFACT_ID"))
    require(all(re.fullmatch("[1-9][0-9]*", n) for n in (run_id, attempt, artifact_id)), "Invalid run identity")
    run = github(REPO, "actions/runs/" + run_id)
    require(run["path"] == WORKFLOW and run["head_branch"] == "main"
            and run["head_repository"]["full_name"] == REPO and run["event"] == env["GITHUB_EVENT_NAME"]
            and run["head_sha"] == env["GITHUB_SHA"] and run["run_attempt"] == int(attempt), "Wrong run")
    item = github(REPO, "actions/artifacts/" + artifact_id)
    name = f"{kind}-stable-{env['PIN']}-{run_id}-{attempt}"
    require(item["name"] == name and item["id"] == int(artifact_id) and item["expired"] is False
            and item["workflow_run"]["id"] == int(run_id) and item["workflow_run"]["head_sha"] == env["GITHUB_SHA"]
            and re.fullmatch("sha256:[a-f0-9]{64}", item["digest"]), "Unbound artifact")
    require(github(REPO, "git/ref/heads/main")["object"]["sha"] == env["GITHUB_SHA"], "Stale recipe")
    rules = github(REPO, "environments/android-signing")["protection_rules"]
    require(any(r["type"] == "required_reviewers" and r.get("reviewers") and r.get("prevent_self_review")
                for r in rules), "Require reviewers and disable self-review on android-signing")


def inspect_apk(path, stable, code, signed):
    command = [sys.executable, "-I", "scripts/verify-apk.py", "signed" if signed else "unsigned",
               path, CONFIG["applicationId"], stable["version"], code]
    if signed:
        command.append(CONFIG["certificateSha256"])
    return json.loads(subprocess.check_output(command))


def read_tools():
    files = [INPUT / filename for filename in ("unsigned.apk", "tools.json", "SHA256SUMS.txt")]
    require(set(INPUT.iterdir()) == set(files) and all(f.is_file() and not f.is_symlink() for f in files),
            "Unexpected unsigned input")
    require(files[1].stat().st_size < 2048 and files[2].stat().st_size < 256
            and checksums(files[:2]) == files[2].read_text(), "Bad build checksums")
    tools = json.loads(files[1].read_text())
    expected = {k: v for k, v in TOOLS.items() if k != "pnpmSha512"}
    require(re.fullmatch(r"21(?:\.\d+){0,3}", tools["javac"])
            and re.fullmatch(r"17(?:\.\d+){0,3}", tools["rnJavac"])
            and tools == dict(expected, javac=tools["javac"], rnJavac=tools["rnJavac"]),
            "Unexpected tools")
    return tools


def source_file(sha, filename):
    payload = github(UPSTREAM, f"contents/{filename}?ref={sha}")
    require(payload["type"] == "file" and payload["encoding"] == "base64", "Unexpected source file")
    return base64.b64decode(payload["content"])


def prepare(env, stable):
    # A fresh resolution must still agree with the immutable candidate.
    info = json.loads(Path("work/approved.json").read_text())
    require(info["build"] and info["channel"] == "stable" and info["sha"] == stable["sha"]
            and info["version"] == stable["version"] and info["ref"] == stable["ref"]
            and info["recipe_sha"] == env["GITHUB_SHA"] and str(info["version_code"]) == env["CODE"],
            "Candidate already published or changed")
    tools = read_tools()
    apk = inspect_apk(INPUT / "unsigned.apk", stable, env["CODE"], False)
    require(apk["sha256"] == env["UNSIGNED_HASH"], "Unsigned APK digest changed")
    OUTPUT.mkdir()
    for filename in ("LICENSE", "NOTICE"):
        require(Path(filename).read_bytes() == source_file(stable["sha"], filename), "Review legal changes")
        shutil.copyfile(filename, OUTPUT / filename)
    lock = source_file(stable["sha"], "pnpm-lock.yaml")
    (OUTPUT / "sbom.cdx.json").write_text(json.dumps(sbom(lock.decode()), indent=2) + "\n")
    info.update(applicationId=CONFIG["applicationId"], community_version=stable["version"] + "+community." + env["CODE"],
                public_config=CONFIG["public_config"], unsigned_sha256=apk["sha256"], abi=apk["abi"],
                permissions=apk["permissions"], tools=tools, evidence=stable["evidence"],
                run_url=f"https://github.com/{REPO}/actions/runs/{env['GITHUB_RUN_ID']}",
                run_attempt=env["GITHUB_RUN_ATTEMPT"], unsigned_artifact_id=env["ARTIFACT_ID"],
                lock_sha256=hashlib.sha256(lock).hexdigest(),
                patches={str(p): digest(p) for p in sorted(Path("patches").glob("*.patch"))})
    Path("work/metadata.json").write_text(json.dumps(info))


def seal(env, stable):
    info = json.loads(Path("work/metadata.json").read_text())
    name = f"salmon-wallet-community-android-{stable['version']}-{stable['sha'][:12]}.apk"
    Path("work/result.apk").rename(OUTPUT / name)
    apk = inspect_apk(OUTPUT / name, stable, env["CODE"], True)
    require(info["abi"] == apk["abi"] and info["permissions"] == apk["permissions"], "Signed APK mismatch")
    info.update(apk_sha256=apk["sha256"], certificateSha256=apk["certificateSha256"],
                tests={"upstream": "passed", "emulator": "passed", "signed_apk": "passed",
                       "scope": "Offline cold launch, test wallet and same-key upgrade on a disposable AVD. "
                                "No real funds, persistent signing credentials or hardware in the emulator test."})
    (OUTPUT / "build-info.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")
    sums = checksums(sorted(OUTPUT.iterdir()))
    (OUTPUT / "SHA256SUMS.txt").write_text(sums)
    with open(env["GITHUB_OUTPUT"], "a") as out:
        print("manifest=" + digest(OUTPUT / "SHA256SUMS.txt"), file=out)


def main(action, env):
    stable = approve(env, CONFIG)
    if action == "prepare":
        artifact(env, "unsigned")
        prepare(env, stable)
    elif action == "seal":
        seal(env, stable)
    elif action == "verify":
        artifact(env, "signed")
        require(digest(OUTPUT / "SHA256SUMS.txt") == env["SIGNED_MANIFEST"], "Signed bundle changed")
        info = json.loads((OUTPUT / "build-info.json").read_text())
        require(info["unsigned_sha256"] == env["UNSIGNED_HASH"] and info["run_attempt"] == env["GITHUB_RUN_ATTEMPT"]
                and str(info["version_code"]) == env["CODE"], "Wrong candidate")
        apk = inspect_apk(next(OUTPUT.glob("*.apk")), stable, env["CODE"], True)
        require(apk["sha256"] == info["apk_sha256"] and apk["abi"] == info["abi"], "Signed APK mismatch")
    else:
        raise ValueError("Unknown action")


if __name__ == "__main__":
    main(sys.argv[1], os.environ)
