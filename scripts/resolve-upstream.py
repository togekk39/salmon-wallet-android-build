#!/usr/bin/env python3
"""Resolve public V3 refs once, then reason only about immutable source and recipe SHAs."""

import argparse
import base64
import json
import os
from pathlib import Path
import re
import sys

from releases import MAX_CODE, UPSTREAM, VERSION, checked_sha, github, ledger, pages, require

UPSTREAM_ID = 1236067958
DEVELOPMENT_REF = "refs/heads/staging"
MOBILE_TAG = re.compile(r"mobile/v[0-9]+\.[0-9]+\.[0-9]+")
MARKER = re.compile(r"success-development-([0-9a-f]{40})-([0-9a-f]{40})-([1-9][0-9]*)")
WORKFLOW = ".github/workflows/track-upstream.yml"


def upstream_json(sha, filename):
    data = github(UPSTREAM, f"contents/apps/mobile/{filename}?ref={sha}")
    require(data["type"] == "file" and data["encoding"] == "base64", "Unexpected mobile config")
    return json.loads(base64.b64decode(data["content"]))


def branch_sha(branch):
    ref = github(UPSTREAM, "git/ref/heads/" + branch)
    require(ref["ref"] == "refs/heads/" + branch and ref["object"]["type"] == "commit",
            "Unexpected branch identity")
    return checked_sha(ref["object"]["sha"])


def comparison(base, head):
    data = github(UPSTREAM, f"compare/{base}...{head}?per_page=1")
    require(data["status"] == "ahead" and data["base_commit"]["sha"] == base
            and data["merge_base_commit"]["sha"] == base,
            "Upstream is not a fast-forward; review possible history rewrite")
    return data


def tree(sha):
    data = github(UPSTREAM, f"git/trees/{sha}?recursive=1")
    require(data["truncated"] is False, "Tree too large for a complete change review")
    return {item["path"]: (item["mode"], item["sha"])
            for item in data["tree"] if item["type"] != "tree"}


def changed_files(base, head):
    if not base or base == head:
        return []
    files = comparison(base, head)["files"]
    if len(files) >= 300:
        # GitHub compare silently caps its changed file list at 300.
        before, after = tree(base), tree(head)
        return sorted(path for path in before.keys() | after.keys()
                      if before.get(path) != after.get(path))
    paths = {item["filename"] for item in files}
    paths.update(item["previous_filename"] for item in files if "previous_filename" in item)
    return sorted(paths)


def last_development(repository):
    """Only successful default-branch tracking runs count. PR artifact names are untrusted."""
    default = github(repository, "")["default_branch"]
    for artifact in pages(repository, "actions/artifacts", key="artifacts"):
        marker = MARKER.fullmatch(artifact["name"])
        if not marker or artifact["expired"]:
            continue
        sha, recipe, attempt = marker.groups()
        run_id = artifact["workflow_run"]["id"]
        require(type(run_id) is int, "Invalid artifact run")
        run = github(repository, f"actions/runs/{run_id}")
        if (run["path"] == WORKFLOW and run["event"] in ("schedule", "workflow_dispatch")
                and run["conclusion"] == "success" and run["head_branch"] == default
                and (run.get("head_repository") or {}).get("full_name") == repository
                and run["head_sha"] == recipe and str(run["run_attempt"]) == attempt):
            return {"sha": sha, "recipe_sha": recipe}
    return None


def production_source(approval, tags):
    sha = checked_sha(approval["sha"])
    ref, version = approval["ref"], approval["version"]
    require(VERSION.fullmatch(version), "Stable approval requires a numeric Expo version")
    require(approval["evidence"].startswith((
        f"https://github.com/{UPSTREAM}/", "https://docs.salmonwallet.io/",
        "https://www.salmonwallet.io/")), "Link the upstream mobile release evidence")
    if ref == sha:
        # A raw commit reachable through the forks network alone is insufficient.
        main = branch_sha("main")
        if main != sha:
            comparison(sha, main)
    else:
        require(ref == f"refs/tags/mobile/v{version}", "Unknown or non-mobile release ref")
        require(tags.get(ref.removeprefix("refs/tags/")) == sha, "Approved tag moved or disappeared")
    baseline = upstream_json(sha, "native-fingerprint.json")
    require(baseline["version"] == version, "Stale native fingerprint version")
    return sha


def resolve(config, channel, repository, recipe, rebuild=False):
    checked_sha(recipe)
    require(config["repository"] == UPSTREAM and repository.lower() != UPSTREAM.lower(),
            "Unexpected source or destination repository")
    upstream = github(UPSTREAM, "")
    require(upstream["full_name"] == UPSTREAM and upstream["id"] == UPSTREAM_ID,
            "Official repository identity changed")
    dev = config["development"]
    require(dev["ref"] == DEVELOPMENT_REF and upstream["default_branch"] == "staging",
            "Recheck upstream development branch policy")
    approved = config["stable"]
    result = {"repository": UPSTREAM, "channel": channel, "recipe_sha": recipe, "build": False}
    if channel == "stable":
        tags = {}
        for item in pages(UPSTREAM, "tags"):
            name = item["name"]
            if name.startswith("mobile/"):
                require(MOBILE_TAG.fullmatch(name), "Unknown mobile tag; inspect upstream tags")
                tags[name] = checked_sha(item["commit"]["sha"])
        result["observed_mobile_tags"] = tags
        if approved is None:
            return result
        sha = production_source(approved, tags)
        ref = approved["ref"]
        history = ledger(repository, config)
        for release in history:
            if release["ref"].startswith("refs/tags/"):
                name = release["ref"].removeprefix("refs/tags/")
                require(tags.get(name) == release["sha"],
                        "A previously published mobile tag moved or disappeared")
        previous = history[-1] if history else None
        published = next((r for r in history if r["sha"] == sha and r["recipe_sha"] == recipe), None)
        duplicate = published is not None
        code = published["version_code"] if published else len(history) + 1
    else:
        require(channel == "development", "Unknown channel")
        ref = dev["ref"]
        sha = branch_sha("staging")
        previous = last_development(repository)
        code = 1  # Development artifacts are never signed or installed.
        duplicate = bool(previous and previous["sha"] == sha and previous["recipe_sha"] == recipe)
    version = upstream_json(sha, "app.json")["expo"]["version"]
    require(VERSION.fullmatch(version), "Unknown Expo app version")
    if channel == "stable":
        require(version == approved["version"], "Approved version does not match Expo")
    base = previous["sha"] if previous else None
    if channel == "development" and not base:
        base = checked_sha(dev["baseline"])
    files = changed_files(base, sha)
    # Default to review for every change except plain documentation.
    sensitive = [p for p in files if not (p.startswith("docs/") and p.endswith(".md"))]
    comparison_path = f"compare/{base}...{sha}" if base else f"commit/{sha}"
    build = not duplicate or (rebuild and channel == "development")
    require(not build or code <= MAX_CODE, "Android versionCode exhausted")
    result.update(
        build=build, ref=ref, sha=sha, version=version,
        version_code=code,
        previous_sha=base, files=files, sensitive_files=sensitive,
        compare_url=f"https://github.com/{UPSTREAM}/{comparison_path}",
        review_required=bool(channel == "stable" or sensitive or not previous
                             or previous["recipe_sha"] != recipe),
    )
    return result


def emit(result, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    # Never interpolate uncontrolled filenames or JSON into workflow commands.
    summary = {k: v for k, v in result.items() if k not in ("files", "sensitive_files")}
    print(json.dumps(summary, sort_keys=True))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as output:
            print(f'### {result["channel"]} upstream check', file=output)
            if "sha" not in result:
                print("No stable approval. Review observed mobile tags before proposing a pin.", file=output)
            else:
                print(f'[Compare source]({result["compare_url"]}) · '
                      f'{len(result["files"])} paths · {len(result["sensitive_files"])} sensitive', file=output)
            print("\n    " + json.dumps(summary, sort_keys=True), file=output)
            for filename in result.get("files", [])[:100]:
                print("    " + json.dumps(filename), file=output)
            if len(result.get("files", [])) > 100:
                print("\nSee candidate.json for all paths.", file=output)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            for key in ("build", "channel", "sha", "ref", "version", "version_code", "recipe_sha",
                        "review_required", "compare_url"):
                if key in result:
                    value = result[key]
                    print(f"{key}={str(value).lower() if isinstance(value, bool) else value}", file=output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", required=True, choices=("stable", "development"))
    parser.add_argument("--rebuild", action="store_true", help="Rebuild development even if unchanged")
    parser.add_argument("--output", type=Path, default=Path("work/candidate.json"))
    args = parser.parse_args()
    config = json.loads(Path("config/upstream.json").read_text())
    result = resolve(config, args.channel, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"],
                     args.rebuild)
    emit(result, args.output)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, RuntimeError, TypeError) as exc:
        sys.exit(f"Stopped tracking: {exc}")
