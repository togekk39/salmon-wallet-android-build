"""Read-only GitHub API and persistent stable history shared by tracking and publication."""

import hashlib
from http.client import HTTPException
import json
import os
import re
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

UPSTREAM = "Salmon-HQ/salmon-wallet-frontend"
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
MAX_CODE = 2_100_000_000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked_sha(value):
    require(SHA.fullmatch(value), "Expected a full lowercase commit SHA")
    return value


class AssetRedirect(urllib.request.HTTPRedirectHandler):
    """Only signed release asset downloads may leave api.github.com."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        require(req.get_method() == "GET" and req.get_header("Accept") == "application/octet-stream"
                and url.scheme == "https"
                and url.netloc in {"release-assets.githubusercontent.com", "objects.githubusercontent.com"},
                "Unexpected GitHub redirect; check repository identity")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def github(repository, path, *, asset=False, digest=None):
    """Fetch bounded JSON. Never forward credentials to a download host."""
    require(re.fullmatch(r"[\w.-]+/[\w.-]+", repository, re.ASCII), "Invalid repository")
    url = "https://api.github.com/repos/" + repository + ("/" + path if path else "")
    req = urllib.request.Request(url, headers={
        "Accept": "application/octet-stream" if asset else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "salmon-community-tracker",
    })
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_unredirected_header("Authorization", "Bearer " + token)
    opener = urllib.request.build_opener(AssetRedirect())
    for attempt in range(3):
        delay = 2 ** attempt
        try:
            with opener.open(req, timeout=30) as response:
                data = response.read(16 * 1024 * 1024 + 1)
            require(len(data) <= 16 * 1024 * 1024, "Oversized GitHub response")
            if digest is not None:
                require(digest == "sha256:" + hashlib.sha256(data).hexdigest(),
                        "Release metadata digest mismatch")
            return json.loads(data)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(f"GitHub GET {url} returned {exc.code}") from None
            delay = int(exc.headers.get("Retry-After", delay))
            require(0 <= delay <= 60, "GitHub rate limited this run; retry later")
        except (OSError, HTTPException):
            if attempt == 2:
                raise RuntimeError(f"GitHub GET {url} failed after retries") from None
        time.sleep(delay)


def pages(repository, path, *, key=None):
    separator = "&" if "?" in path else "?"
    for page in range(1, 101):
        data = github(repository, f"{path}{separator}per_page=100&page={page}")
        items = data[key] if key else data
        require(isinstance(items, list), "Invalid GitHub listing")
        yield from items
        if len(items) < 100:
            return
    raise ValueError("History exceeds pagination budget; review retention before proceeding")


def tag_name(version, sha, recipe_sha, version_code):
    require(VERSION.fullmatch(version), "Invalid Expo version")
    require(type(version_code) is int and 1 <= version_code <= MAX_CODE, "Invalid version code")
    return f"android-v{version}-{checked_sha(sha)[:12]}-r{checked_sha(recipe_sha)[:12]}-c{version_code}"


def ledger(repository, config):
    """Validate releases against independent lightweight recipe tags and asset digests."""
    require(repository.lower() != UPSTREAM.lower(), "Refusing to publish upstream")
    refs = github(repository, "git/matching-refs/tags/android-v")
    tags = {r["ref"].removeprefix("refs/tags/"): r["object"] for r in refs}
    history = []
    for release in pages(repository, "releases"):
        if release["draft"] or release["prerelease"]:
            continue
        tag = release["tag_name"]
        require(tag in tags, "Unexpected public release or missing tag")
        assets = {a["name"]: a for a in release["assets"] if a["state"] == "uploaded"}
        require({"build-info.json", "SHA256SUMS.txt", "LICENSE", "NOTICE"} <= assets.keys()
                and len(assets) == len(release["assets"]), "Incomplete published assets")
        meta = assets["build-info.json"]
        require(meta.get("digest") and type(meta["id"]) is int, "Missing release asset identity")
        info = github(repository, f'releases/assets/{meta["id"]}', asset=True, digest=meta["digest"])
        require(info["channel"] == "stable" and info["repository"] == UPSTREAM,
                "Unexpected source in release history")
        require(info["applicationId"] == config["applicationId"]
                and DIGEST.fullmatch(info["certificateSha256"])
                and info["certificateSha256"] == config["certificateSha256"],
                "Package or certificate changed; manual migration review required")
        require(tag == tag_name(info["version"], info["sha"], info["recipe_sha"], info["version_code"]),
                "Release identity does not match its tag")
        target = tags.pop(tag)
        require(target["type"] == "commit" and target["sha"] == info["recipe_sha"],
                "Published tag moved or is not a recipe commit")
        apk = f'salmon-wallet-community-android-{info["version"]}-{info["sha"][:12]}.apk'
        require([name for name in assets if name.endswith(".apk")] == [apk]
                and DIGEST.fullmatch(info["apk_sha256"])
                and assets[apk]["digest"] == "sha256:" + info["apk_sha256"],
                "Missing published APK or digest mismatch")
        history.append((release["published_at"], release["id"], info))
    require(not tags, "Orphaned community release tag; inspect history before retrying")
    # This project starts at 1. Missing, reused or decreasing codes indicate ledger damage.
    ordered = [row[2] for row in sorted(history)]
    require(all(info["version_code"] == n for n, info in enumerate(ordered, 1)),
            "Release version codes are not consecutive")
    require(len({(info["sha"], info["recipe_sha"]) for info in ordered}) == len(ordered),
            "Duplicate published source and recipe")
    return ordered
