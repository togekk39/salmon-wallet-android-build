"""Independently inspect unsigned build output on a fresh read-only runner."""
import json
import os
from pathlib import Path
import subprocess
import sys
from provenance import CONFIG, INPUT, digest, read_tools
from releases import checked_sha, require, UPSTREAM, VERSION


def main(env):
    sha, version, code = checked_sha(env["PIN"]), env["VERSION"], env["CODE"]
    require(VERSION.fullmatch(version) and code.isdigit(), "Invalid version")
    require(env["CHANNEL"] in {"pr", "stable", "development"}, "Unknown channel")
    tools = read_tools()
    apk = json.loads(subprocess.check_output([
        sys.executable, "-I", "scripts/verify-apk.py", "candidate", INPUT / "unsigned.apk",
        CONFIG["applicationId"], version, code,
    ]))
    metadata = {
        "repository": UPSTREAM, "sha": sha, "version": version, "version_code": int(code),
        "recipe_sha": checked_sha(env["GITHUB_SHA"]), "channel": env["CHANNEL"],
        "run_url": f"https://github.com/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}",
        "run_attempt": int(env["GITHUB_RUN_ATTEMPT"]), "tools": tools, "apk": apk,
        "public_config": CONFIG["public_config"], "installable": False,
        "patches": {str(p): digest(p) for p in sorted(Path("patches").glob("*.patch"))},
    }
    if env["CHANNEL"] == "pr":
        lock = Path("patches/mwa/06-reviewed-lock.patch")
        metadata["patches"][str(lock)] = digest(lock)
    Path("work/verification.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(json.dumps(apk))
    with open(env["GITHUB_OUTPUT"], "a") as output:
        print("digest=" + apk["sha256"], file=output)
    with open(env["GITHUB_STEP_SUMMARY"], "a") as summary:
        print("### Unofficial unsigned candidate · not installable\n", file=summary)
        print("    " + json.dumps(apk), file=summary)


if __name__ == "__main__":
    main(os.environ)
