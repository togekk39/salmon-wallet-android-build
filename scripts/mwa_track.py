"""Resolve the MWA update and advance its separate, durable, compare-and-swap ledger."""
import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from releases import MAX_CODE, DIGEST, UPSTREAM, VERSION, checked_sha, github, require

spec = importlib.util.spec_from_file_location("resolver", ROOT / "scripts/resolve-upstream.py")
resolver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(resolver)
REPO = "togekk39/salmon-wallet-android-build"
BRANCH = "mwa-history"
PATH = "contents/state.json"
POLICY = json.loads((ROOT / "config/mwa-signer.json").read_text())
PROOF = json.loads((ROOT / "tests/mwa-proof/inputs.json").read_text())
WORKFLOW = ".github/workflows/track-upstream.yml"
RUN_URL = f"https://github.com/{REPO}/actions/runs/"
IDENTITY = dict(schema=1, channel="mwa-test", packageId=POLICY["applicationId"],
                certificateSha256=POLICY["certificateSha256"])


def validate(row):
    require(all(type(row[k]) is type(v) and row[k] == v for k, v in IDENTITY.items()),
            "Unexpected MWA update family")
    checked_sha(row["sha"])
    checked_sha(row["recipe"])
    require(type(row["versionCode"]) is int and POLICY["lastSignedCode"] <= row["versionCode"] <= MAX_CODE
            and all(type(row[k]) is int and row[k] > 0 for k in ("runId", "artifact"))
            and all(DIGEST.fullmatch(row[k]) for k in ("sha256", "zipSha256"))
            and VERSION.fullmatch(row["versionName"]), "Invalid MWA history")
    if row["versionCode"] == 4:
        require(row["sha"] == PROOF["upstream"] and row["runId"] == PROOF["buildRun"]
                and row["artifact"] == PROOF["second"]["artifact"] and row["recipe"] == PROOF["recipe"]
                and row["sha256"] == PROOF["second"]["unsigned"] and row["versionName"] == "1.5.0",
                "Wrong signed baseline")


def history():
    # Never reset the counter if the branch is absent or unreadable.
    response = github(REPO, f"{PATH}?ref={BRANCH}")
    require(response["type"] == "file" and response["encoding"] == "base64", "Invalid history file")
    row = json.loads(base64.b64decode(response["content"]))
    validate(row)
    return checked_sha(response["sha"]), row


def candidate(env, artifact_id):
    """Bind the phone record to the verified ZIP, never to the JSON artifact itself."""
    row = dict(IDENTITY, versionCode=int(env["CODE"]), versionName=env["VERSION"], sha=env["PIN"],
               recipe=env["GITHUB_SHA"], runId=int(env["GITHUB_RUN_ID"]), artifact=int(artifact_id),
               sha256=env["EXPECTED_DIGEST"], zipSha256=env["ZIP_DIGEST"].removeprefix("sha256:"))
    validate(row)
    return row


def state_bytes(row):
    """Use identical bytes for the phone download and the durable version ledger."""
    validate(row)
    require(row.keys() == IDENTITY.keys() | {"versionCode", "versionName", "sha", "recipe", "runId",
                                             "artifact", "sha256", "zipSha256"}, "Unexpected state fields")
    return (json.dumps(row, sort_keys=True, indent=2) + "\n").encode()


def artifact_tag(row, attempt):
    require(re.fullmatch("[1-9][0-9]*", attempt), "Invalid workflow attempt")
    return f"c{row['versionCode']}-{row['sha'][:12]}-{attempt}"


def check_run(env):
    require(env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REF"] == "refs/heads/main"
            and env["GITHUB_EVENT_NAME"] in ("schedule", "workflow_dispatch")
            and re.fullmatch("[1-9][0-9]*", env["GITHUB_RUN_ID"])
            and github(REPO, "")["default_branch"] == "main", "Expected a main-branch tracking run")
    require(github(REPO, "git/ref/heads/main")["object"]["sha"] == checked_sha(env["GITHUB_SHA"]),
            "This run is obsolete. Start a fresh check on main.")


def check_artifact(item, row):
    wf = item["workflow_run"]
    expected = (f"upgrade-test-mwa-test-{row['sha']}-{row['runId']}-1" if row["versionCode"] == 4
                else f"MWA-verified-c{row['versionCode']}-{row['sha'][:12]}-")
    require(item["id"] == row["artifact"] and wf["id"] == row["runId"]
            and wf["head_repository_id"] == wf["repository_id"] == 1504871383
            and wf["head_sha"] == row["recipe"]
            and wf["head_branch"] == ("codex/android-community-release" if row["versionCode"] == 4 else "main")
            and item["digest"] == "sha256:" + row["zipSha256"]
            and (item["name"] == expected if row["versionCode"] == 4 else
                 re.fullmatch(re.escape(expected) + r"[1-9][0-9]*", item["name"])),
            "Artifact provenance mismatch")


def check_state_artifact(item, state_id, bundle, row, attempt):
    # The read-only job uploaded a raw file. Recompute its digest independently
    # in the ledger job without fetching or executing any artifact there.
    data = state_bytes(row)
    tag = artifact_tag(row, attempt)
    require(item["id"] == state_id and state_id != row["artifact"] and not item["expired"]
            and item["workflow_run"] == bundle["workflow_run"]
            and bundle["name"] == f"MWA-verified-{tag}" and item["name"] == f"MWA-state-{tag}.json"
            and item["size_in_bytes"] == len(data)
            and item["digest"] == "sha256:" + hashlib.sha256(data).hexdigest(),
            "Phone state artifact does not match this verified ZIP")
    return data


def archived(row):
    try:
        item = github(REPO, f"actions/artifacts/{row['artifact']}")
    except RuntimeError as e:
        if str(e).endswith(" returned 404"):
            return False
        raise
    if item["expired"]:
        return False
    check_artifact(item, row)
    return True


# c7 was also used for independent developer builds. A c7 phone cannot
# accept another c7. The phone's bundle reader requires prior == code - 1,
# so publishing an untested jump from c6 to c8 would break that invariant.
# Only an actual verified, recorded c7 unlocks the second scheduled build.
def next_code(previous, changed, rebuild=False):
    require(type(previous) is int and POLICY["lastSignedCode"] <= previous <= MAX_CODE,
            "Invalid previous versionCode")
    if previous > 4 and not changed and not rebuild and previous not in (6, 7):
        return None
    require(previous < MAX_CODE, "Android versionCode limit")
    return previous + 1


def plan(row, recipe, run, rebuild=False, recorded=False, pinned=None):
    validate(row)
    config = json.loads((ROOT / "config/upstream.json").read_text())
    require(config["repository"] == UPSTREAM and config["development"]["ref"] == resolver.DEVELOPMENT_REF,
            "Development repository or ref changed")
    if pinned:
        sha = checked_sha(pinned)
        require(not recorded or row["sha"] == sha, "Recorded pin changed")
    elif recorded:
        sha = row["sha"]
    else:
        src = github(UPSTREAM, "")
        require(src["full_name"] == UPSTREAM and src["id"] == resolver.UPSTREAM_ID
                and src["default_branch"] == "staging", "Official upstream or development ref changed")
        sha = resolver.branch_sha("staging")
    code = next_code(row["versionCode"], row["sha"] != sha, rebuild or recorded)
    if code is None:
        return None
    files = resolver.changed_files(row["sha"], sha)
    version = row["versionName"] if recorded else resolver.upstream_json(sha, "app.json")["expo"]["version"]
    require(VERSION.fullmatch(version) and row["versionCode"] < MAX_CODE, "Check app version or code limit")
    return dict(repository=REPO, upstream=UPSTREAM, sha=sha, recipe=checked_sha(recipe), runId=run,
                ref=resolver.DEVELOPMENT_REF, previousCode=row["versionCode"], previousSha=row["sha"],
                previousVersion=row["versionName"], previousRecipe=row["recipe"],
                versionCode=code, versionName=version, files=files,
                sourceOfPrevious="archived" if archived(row) else "rebuilt",
                compareUrl=f"https://github.com/{UPSTREAM}/compare/{row['sha']}...{sha}",
                sensitiveFiles=[p for p in files if not (p.startswith("docs/") and p.endswith(".md"))],
                reviewBeforeSigning=True)


def summary(line):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        print(line, file=f)


def link(row):
    return f"{RUN_URL}{row['runId']}/artifacts/{row['artifact']}"


def resolve(env):
    token, old = history()
    recorded = env.get("RECORDED") == "true"
    require(not recorded or env["GITHUB_EVENT_NAME"] == "workflow_dispatch", "Manual rebuild only")
    pending = plan(old, env["GITHUB_SHA"], int(env["GITHUB_RUN_ID"]), env.get("REBUILD") == "true", recorded, env.get("FORK_PIN"))
    outputs = {"build": "true" if pending else "false"}
    if pending:
        if env.get("FORK_SOURCE"):
            pending["fork"] = dict(source=checked_sha(env["FORK_SOURCE"]), snapshot=checked_sha(env["FORK_SNAPSHOT"]),
                                   previous=checked_sha(env["OLD_FORK_SOURCE"]),
                                   repository=REPO)
            pending["forkCompareUrl"] = f"https://github.com/{REPO}/compare/{pending['fork']['previous']}...{pending['fork']['source']}"
            summary(f"[Review integrated source]({pending['forkCompareUrl']})")
        Path("work").mkdir(exist_ok=True)
        Path("work/review.json").write_text(json.dumps(pending, indent=2, sort_keys=True) + "\n")
        cached = pending["sourceOfPrevious"] == "archived"
        # c4 predates the automated single-APK recipe. If necessary, build it with
        # the current MWA rules. Later expired APKs use their recorded build recipe.
        outputs.update(sha=pending["sha"], code=pending["versionCode"], version=pending["versionName"],
                       old_sha=old["sha"], old_code=old["versionCode"], old_version=old["versionName"],
                       old_run=old["runId"], old_artifact=old["artifact"], old_digest=old["sha256"] if cached else "",
                       old_recipe=old["recipe"] if old["versionCode"] > 4 else pending["recipe"],
                       previous=pending["sourceOfPrevious"], state=token)
        if pending["versionCode"] == 7:
            summary("**c7 is an intermediate upgrade check. Wait for the independently verified c8 or newer "
                    "if c7 was already signed or installed. Never clear the wallet to reuse a code.**\n\n")
        summary(f"### MWA c{old['versionCode']} → c{pending['versionCode']}\n\n"
                f"[Review upstream changes]({pending['compareUrl']}) · {len(pending['files'])} files · "
                f"{len(pending['sensitiveFiles'])} sensitive. Previous APK: {pending['sourceOfPrevious']}.\n\n"
                f"[Review Android build changes](https://github.com/{REPO}/compare/{old['recipe']}...{pending['recipe']}) · "
                "New wallets use 24 words by default and can select 12.\n\n"
                "Use the matching MWA-verified ZIP and MWA-state JSON from a successful run. "
                "Inspect review.json before local signing.")
    else:
        summary(f"### No upstream change · MWA c{old['versionCode']}\n\n"
                f"[Last verified ZIP]({link(old)}) · [Original build and artifacts]({RUN_URL}{old['runId']})\n\n"
                "If the 90-day archive has expired, manually select rebuild to verify a new version.")
        print("No upstream change. Keeping versionCode", old["versionCode"])
    with open(env["GITHUB_OUTPUT"], "a") as f:
        for name, value in outputs.items():
            require(re.fullmatch(r"[a-z0-9.]*", str(value)), "Invalid workflow output")
            print(f"{name}={value}", file=f)


def record(env):
    token, old = history()
    code = int(env["CODE"])
    require(token == env["PRIOR_STATE"] and old["versionCode"] + 1 == code,
            "History advanced. Do not sign this run. Start a fresh check.")
    row = candidate(env, env["ARTIFACT_ID"])
    item = github(REPO, f"actions/artifacts/{row['artifact']}")
    check_artifact(item, row)
    require(not item["expired"] and item["name"].endswith("-" + env["GITHUB_RUN_ATTEMPT"]),
            "Stale upload")
    state_id = int(env["STATE_ARTIFACT_ID"])
    require(state_id > 0, "Missing phone state upload")
    state = github(REPO, f"actions/artifacts/{state_id}")
    data = check_state_artifact(state, state_id, item, row, env["GITHUB_RUN_ATTEMPT"])
    run = github(REPO, f"actions/runs/{row['runId']}")
    require(run["head_sha"] == row["recipe"] and run["head_branch"] == "main" and run["path"] == WORKFLOW
            and run["event"] == env["GITHUB_EVENT_NAME"] and run["head_repository"]["full_name"] == REPO,
            "Wrong workflow")
    # GitHub rejects a stale blob SHA atomically. No upstream programs, APKs or
    # archives are present in this small, write-authorized job.
    if env.get("FORK_SOURCE"):
        import fork_sync
        fork_sync.publish(env, row, old, token, data)
    else:
        require(code < 11, "Missing source history for fork release")
        payload = dict(branch=BRANCH, sha=token, message=f"Verified MWA c{code} from {row['sha']}",
                       content=base64.b64encode(data).decode())
        subprocess.run(["gh", "api", "--silent", "--method", "PUT", f"repos/{REPO}/{PATH}", "--input", "-"],
                       input=json.dumps(payload), text=True, check=True, timeout=60)
    summary(f"### MWA c{code} · 手機簽署下載\n\n"
            f"[① 匯入 state.json]({RUN_URL}{row['runId']}/artifacts/{state_id}) · "
            f"[② 選取驗證 ZIP]({link(row)})\n\n"
            "請下載兩份原檔。先匯入 JSON，再選擇未解壓的 ZIP。\n\n"
            f"Version {row['versionName']} · Android 36 · Devnet · c{code-1} → c{code} · same account\n\n"
            f"JSON SHA-256: `{hashlib.sha256(data).hexdigest()}`\n\n"
            f"APK SHA-256: `{row['sha256']}`\n\nZIP SHA-256: `{row['zipSha256']}`\n\n"
            "Unofficial test build. Check the isolated dependency audit, source changes and APK warnings "
            "before local signing. The MWA test policy permits specific existing moderate advisories "
            "for empty test wallets only. Do not import a real wallet or use mainnet funds.")
    print(f"Recorded MWA c{code} · APK SHA-256 {row['sha256']} · ZIP SHA-256 {row['zipSha256']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("resolve", "record"))
    action = parser.parse_args().action
    check_run(os.environ)
    (resolve if action == "resolve" else record)(os.environ)
