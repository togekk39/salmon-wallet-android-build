"""Read back the actual Actions ZIP. Never access a signing key in this workflow."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import mwa_track as track
from releases import github, require

SIGNER = runpy.run_path(str(ROOT / "scripts/sign-mwa-update.py"))
ARCHIVE = Path("work/readback.zip")
RECORD = Path("work/expected.json")


def select(env):
    track.check_run(env)
    if env.get("CURRENT_ID") or env.get("PIN"):
        row = track.candidate(env, env["CURRENT_ID"])
    else:
        require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["GITHUB_WORKFLOW_REF"] ==
                f"{track.REPO}/.github/workflows/mwa-inspect.yml@refs/heads/main", "Manual recheck only")
        _, row = track.history()
        run = github(track.REPO, f"actions/runs/{row['runId']}")
        require(run["conclusion"] == "success" and run["path"] == track.WORKFLOW
                and run["head_branch"] == "main" and run["head_sha"] == row["recipe"]
                and run["head_repository"]["full_name"] == track.REPO, "Unverified source run")
    require(row["versionCode"] > 4 and track.archived(row), "Verified ZIP unavailable")
    return row


def download(env):
    row = select(env)
    ARCHIVE.parent.mkdir(exist_ok=True)
    RECORD.write_text(json.dumps(row))
    with ARCHIVE.open("xb") as stream:
        subprocess.run(["gh", "api", f"repos/{track.REPO}/actions/artifacts/{row['artifact']}/zip"],
                       stdout=stream, stderr=subprocess.DEVNULL, check=True, timeout=300)


def inspect(archive, row):
    track.validate(row)
    require(archive.stat().st_size < 2 << 30, "Unexpected archive size")
    with tempfile.TemporaryDirectory() as folder:
        apk = Path(folder) / "unsigned.apk"
        info, _ = SIGNER["read_bundle"](archive, apk, row["sha256"], row["zipSha256"])
        require(all(row[k] == info[k] for k in ("runId", "sha", "recipe", "versionCode", "versionName",
                                                  "packageId", "certificateSha256")), "Wrong recorded candidate")
        report = SIGNER["verify"](apk, row["versionCode"], row["versionName"])
        require(report["certificateSha256"] is None and all(report[k] == info[k] for k in
                ("packageId", "versionCode", "versionName", "permissions", "abi", "warnings", "sha256")),
                "Mismatch between verified report and downloaded APK")
        with zipfile.ZipFile(apk) as z:
            with z.open("assets/index.android.bundle") as source:
                report["jsSha256"] = hashlib.file_digest(source, "sha256").hexdigest()
            report["nativeLibraries"] = sum(n.endswith(".so") for n in z.namelist())
            report["dexFiles"] = sum(n.endswith(".dex") for n in z.namelist())
    return report


def prepare_downloads(archive, row, env):
    """Export only after the original ZIP and APK have passed the signer checks."""
    data = track.state_bytes(row)
    tag = track.artifact_tag(row, env["GITHUB_RUN_ATTEMPT"])
    with (archive.parent / f"MWA-state-{tag}.json").open("xb") as output:
        output.write(data)
    if int(env["GITHUB_RUN_ID"]) != row["runId"]:
        # A manual recheck has no bundle job. Preserve the exact original ZIP
        # and the original run/artifact IDs in its accompanying state.
        (archive.parent / f"MWA-verified-{tag}.zip").hardlink_to(archive)
    with open(env["GITHUB_OUTPUT"], "a") as outputs:
        print(f"tag={tag}", file=outputs)
        print(f"state_sha={hashlib.sha256(data).hexdigest()}", file=outputs)
        print(f"zip_sha={row['zipSha256']}", file=outputs)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["download"]:
            download(os.environ)
        else:
            require(sys.argv[1:] == ["verify"] and not any(os.environ.get(k) for k in ("GH_TOKEN", "GITHUB_TOKEN")),
                    "Expected a token-free readback verification")
            record = json.loads(RECORD.read_text())
            result = inspect(ARCHIVE, record)
            prepare_downloads(ARCHIVE, record, os.environ)
            print("PASS MWA ZIP readback and unsigned APK inspection")
            print(json.dumps(result, sort_keys=True))
            track.summary(f"### Verified MWA c{record['versionCode']} with offline signer checks\n\n"
                          f"[Original ZIP]({track.link(record)}) · ZIP SHA-256 `{record['zipSha256']}`\n\n```json\n" +
                          json.dumps(result, indent=2, sort_keys=True) + "\n```")
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile):
        sys.exit("MWA readback failed. Check exact run, ZIP, metadata, APK and SDK before signing.")
