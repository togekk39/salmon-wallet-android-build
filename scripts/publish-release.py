#!/usr/bin/env python3
"""Publish only the current protected run's independently verified, signed output."""

import hashlib
import json
import os
import re
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, build_opener

from releases import (
    AssetRedirect, DIGEST, UPSTREAM, github, ledger, pages, require, tag_name,
)


def request(repository, path, *, method="GET", payload=None, upload=None):
    """Hash download streams. Never forward the write token to storage redirects."""
    host = "uploads.github.com" if upload else "api.github.com"
    url = f"https://{host}/repos/{repository}/{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    if upload:
        data = upload.read_bytes()
    req = Request(url, method=method, data=data, headers={
        "Accept": "application/octet-stream" if method == "GET" else "application/vnd.github+json",
        "Content-Type": "application/octet-stream" if upload else "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    req.add_unredirected_header("Authorization", f"Bearer {os.environ['GH_TOKEN']}")
    for attempt in range(3):
        try:
            with build_opener(AssetRedirect).open(req, timeout=180) as response:
                if method == "GET":
                    return hashlib.file_digest(response, "sha256").hexdigest()
                return json.load(response)
        except (OSError, HTTPException) as exc:
            # Do not replay mutations after a lost response, or print a signed URL.
            if method != "GET" or attempt == 2:
                raise RuntimeError(f"{method} {path} failed ({getattr(exc, 'code', type(exc).__name__)})") from None
            time.sleep(2 ** attempt)


def check_bundle(directory, repository, config):
    stable = config["stable"]
    require(stable and stable["evidence"], "No approved upstream release")
    require(not directory.is_symlink() and directory.is_dir(), "Missing signed bundle")
    files = {file.name: file for file in directory.iterdir()}
    require(all(not f.is_symlink() and f.is_file() and f.stat().st_size for f in files.values()),
            "Invalid release file")
    info = json.loads(files["build-info.json"].read_text())
    expected = {
        "repository": UPSTREAM, "channel": "stable", "sha": stable["sha"],
        "ref": stable["ref"], "version": stable["version"], "recipe_sha": os.environ["GITHUB_SHA"],
        "applicationId": config["applicationId"], "certificateSha256": config["certificateSha256"],
        "public_config": config["public_config"],
        "run_url": f"https://github.com/{repository}/actions/runs/{os.environ['GITHUB_RUN_ID']}",
    }
    require(config["repository"] == UPSTREAM and all(v and info[k] == v for k, v in expected.items()),
            "Unsigned, unapproved or foreign build metadata")
    tag = tag_name(info["version"], info["sha"], info["recipe_sha"], info["version_code"])
    require(DIGEST.fullmatch(info["certificateSha256"])
            and re.fullmatch(r"[a-zA-Z0-9_.]+", info["applicationId"]),
            "Invalid release identity")
    require(all(info["tests"][k] == "passed" for k in ("upstream", "emulator", "signed_apk")),
            "Incomplete test or signed APK checks")
    require("arm64-v8a" in info["abi"] and info["tools"] and info["patches"]
            and isinstance(info["files"], list) and all(isinstance(f, str) for f in info["files"]),
            "Incomplete provenance")
    apk = f"salmon-wallet-community-android-{info['version']}-{info['sha'][:12]}.apk"
    required = {"build-info.json", "LICENSE", "NOTICE", apk, "SHA256SUMS.txt"}
    require(set(files) in (required, required | {"sbom.cdx.json"}), "Unexpected release file set")
    digests = {}
    for name, path in files.items():
        with path.open("rb") as stream:
            digests[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    sums = sorted(f"{value}  {name}" for name, value in digests.items() if name != "SHA256SUMS.txt")
    require(sorted(files["SHA256SUMS.txt"].read_text().splitlines()) == sums
            and info["apk_sha256"] == digests[apk], "Release checksum mismatch")
    return info, digests, tag


def notes(repository, info):
    recipe = f"https://github.com/{repository}/tree/{info['recipe_sha']}"
    limitations = f"https://github.com/{repository}/blob/{info['recipe_sha']}/docs/UPSTREAM.md"
    upstream = f"https://github.com/{UPSTREAM}"
    files = info["files"]
    summary = "、".join(f"{label} {sum(f.startswith(prefix) for f in files)} 個" for label, prefix in
                        (("行動版", "apps/mobile/"), ("共用套件", "packages/shared/")))
    return f"""**Salmon Wallet 社群非官方建置**。由社群自行簽署，無法保證與 Google Play 版二進位相同。

[上游 {info['version']}]({upstream}/commit/{info['sha']}) · [來源與變更]({info['compare_url']}) · [建置設定]({recipe}) · [差異檔]({recipe}/patches) · [驗證紀錄]({info['run_url']})

本次比對列出 {len(files)} 個檔案（{summary}）。初次建置以來源提交作為基準。詳細清單與測試結果見 `build-info.json`，測試無法取代安全稽核。

- 套件 `{info['applicationId']}`，versionCode `{info['version_code']}`
- 簽章憑證 SHA-256 `{info['certificateSha256']}`
- APK SHA-256 `{info['apk_sha256']}`

先離線備份錢包，下載本頁 APK，核對校驗碼及獨立取得的憑證指紋，再開啟安裝。同套件、同金鑰才可覆蓋更新。若簽章不符請停止，切勿先解除安裝。

仍依賴上游服務。社群套件識別可能影響推播、App Links、MWA 及 Seed Vault。請先查看[相容性限制]({limitations})。"""


def check_head(repository, sha):
    branch = github(repository, "")["default_branch"]
    require(os.environ["GITHUB_REF"] == f"refs/heads/{branch}", "Only the default branch may publish")
    head = github(repository, "git/ref/heads/" + quote(branch, safe="/"))
    require(head["object"]["sha"] == sha, "Default branch advanced; start a fresh run")


def check_tag(repository, tag, expected_sha):
    refs = github(repository, f"git/matching-refs/tags/{tag}")
    matches = [ref["object"] for ref in refs if ref["ref"] == f"refs/tags/{tag}"]
    if expected_sha:
        require(len(matches) == 1 and matches[0]["type"] == "commit"
                and matches[0]["sha"] == expected_sha, "Missing or mismatched release tag")
    else:
        require(not matches, "Tag already exists; refusing to overwrite")


def preflight(repository, config, info, tag, draft_tag, draft_id=None):
    history = ledger(repository, config)
    for old in history:
        if old["sha"] == info["sha"] and old["recipe_sha"] == info["recipe_sha"]:
            original = tag_name(old["version"], old["sha"], old["recipe_sha"], old["version_code"])
            check_tag(repository, original, old["recipe_sha"])
            return original
    latest = history[-1] if history else None
    comparison = f"compare/{latest['sha']}...{info['sha']}" if latest else f"commit/{info['sha']}"
    require(info["version_code"] == (latest["version_code"] + 1 if latest else 1)
            and info["compare_url"] == f"https://github.com/{UPSTREAM}/{comparison}",
            "Release history changed; rebuild against current baseline")
    for release in pages(repository, "releases"):
        if release["tag_name"] in (tag, draft_tag):
            require(release["id"] == draft_id and release["draft"]
                    and release["tag_name"] == draft_tag, "Conflicting release or draft")
    check_tag(repository, tag, None)
    check_head(repository, info["recipe_sha"])
    return None


def check_assets(repository, assets, digests, *, readback=False):
    require(len(assets) == len(digests) and {a["name"] for a in assets} == set(digests),
            "Draft has extra or missing assets")
    for asset in assets:
        name = asset["name"]
        require(asset["state"] == "uploaded" and type(asset["id"]) is int
                and asset["digest"] == "sha256:" + digests[name], "Incomplete or changed upload")
        if readback:
            digest = request(repository, f"releases/assets/{asset['id']}")
            require(digest == digests[name], f"Readback failed for {name}")


def publish(directory, config):
    env = os.environ
    repository = env["GITHUB_REPOSITORY"]
    require(env["GITHUB_ACTIONS"] == "true" and env["GITHUB_EVENT_NAME"] in {"schedule", "workflow_dispatch"}
            and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
            and repository.lower() != UPSTREAM.lower() and env["GH_TOKEN"]
            and all(re.fullmatch(r"[1-9][0-9]*", env[k]) for k in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")),
            "Unexpected workflow identity")
    info, digests, tag = check_bundle(directory, repository, config)
    # A failed run may leave a private draft. Never replace its files or reuse its ID.
    draft_tag = f"candidate-{env['GITHUB_RUN_ID']}-{env['GITHUB_RUN_ATTEMPT']}"
    existing = preflight(repository, config, info, tag, draft_tag)
    if existing:
        return existing
    draft = {
        "draft": True, "prerelease": False, "tag_name": draft_tag, "target_commitish": info["recipe_sha"],
        "name": f"Salmon Wallet (Community Build) {info['version']} · {info['version_code']}",
        "body": notes(repository, info),
    }
    created = request(repository, "releases", method="POST", payload=draft)
    release_id = created["id"]
    require(type(release_id) is int and created["draft"] and created["tag_name"] == draft_tag,
            "Unexpected draft response")
    path = f"releases/{release_id}"
    for name in sorted(digests):
        request(repository, f"{path}/assets?name={quote(name)}", method="POST", upload=directory / name)
    check_assets(repository, list(pages(repository, f"{path}/assets")), digests, readback=True)
    existing = preflight(repository, config, info, tag, draft_tag, release_id)
    if existing:
        return existing
    current = github(repository, path)
    require(all(current[k] == v for k, v in draft.items()), "Draft changed during publication")
    check_assets(repository, current["assets"], digests)
    # Create the final Git tag at promotion, never by updating an existing ref.
    result = request(repository, path, method="PATCH", payload={
        "draft": False, "prerelease": False, "tag_name": tag,
        "target_commitish": info["recipe_sha"], "make_latest": "true",
    })
    require(result["id"] == release_id and result["tag_name"] == tag
            and not result["draft"] and not result["prerelease"], "Unexpected release response")
    check_tag(repository, tag, info["recipe_sha"])
    return tag


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: publish-release.py SIGNED_DIRECTORY")
    release = publish(Path(sys.argv[1]), json.loads(Path("config/upstream.json").read_text()))
    print(f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/tag/{release}")
