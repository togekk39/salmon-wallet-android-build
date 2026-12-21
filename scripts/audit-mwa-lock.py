"""Audit the checked-out lockfile before installing or running any upstream code."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SEVERITIES = ("info", "low", "moderate", "high", "critical")
GHSA = re.compile(r"GHSA-[23456789cfghjmpqrvwx]{4}(?:-[23456789cfghjmpqrvwx]{4}){2}")
# Test builds only. Keep a reviewed exception specific to the advisory, module,
# version and scope. A severity increase always blocks the build.
CSS = {"GHSA-2xp8-p559-r942", "GHSA-4x64-245j-54h4", "GHSA-9j36-46c5-8qff"}
PROD = {(ghsa, "css-what", "6.2.2") for ghsa in CSS} | {
    ("GHSA-rfgr-cjwv-66j6", "semver", "6.3.1"),
    ("GHSA-rfgr-cjwv-66j6", "semver", "7.8.5"),
}
ALL = PROD | {(ghsa, "css-what", "8.0.0") for ghsa in CSS} | {
    ("GHSA-c6wh-w8c3-cv3g", "glob", "7.2.3"),
}


def require(ok):
    if not ok:
        raise ValueError("Unexpected audit data")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def summarize(raw, status, prod):
    """Return only validated counts, advisory IDs, and a policy verdict."""
    report = json.loads(raw, object_pairs_hook=unique)
    require(set(report) == {"actions", "advisories", "metadata", "muted"} and report["muted"] == [])
    meta, rows = report["metadata"], report["advisories"]
    require(type(meta["totalDependencies"]) is int and meta["totalDependencies"] > 0)
    require(isinstance(rows, dict) and status == int(bool(rows)))
    counts = meta["vulnerabilities"]
    require(set(counts) == set(SEVERITIES) and all(type(n) is int and n >= 0 for n in counts.values()))
    observed = dict.fromkeys(SEVERITIES, 0)
    allowed = (PROD if prod else ALL).copy()
    ids = set()
    blocked = False
    for row in rows.values():
        ghsa, level = row["github_advisory_id"], row["severity"]
        require(GHSA.fullmatch(ghsa) and level in SEVERITIES)
        ids.add(ghsa)
        findings = row["findings"]
        require(isinstance(findings, list) and findings)
        for finding in findings:
            observed[level] += 1
            if level == "moderate":
                key = (ghsa, row["module_name"], finding["version"])
                if key not in allowed:
                    blocked = True
                allowed.discard(key)
    require(counts == observed)
    blocked = blocked or bool(counts["high"] or counts["critical"])
    verdict = "BLOCK" if blocked else "WARN" if ids else "PASS"
    totals = ", ".join(f"{level} {counts[level]}" for level in SEVERITIES)
    return f"{verdict} · {totals} · {', '.join(sorted(ids)) or 'no advisories'}", not blocked


def audit(prod):
    lock = ROOT / "work/upstream/pnpm-lock.yaml"
    pnpm = ROOT / "work/pnpm/bin/pnpm.cjs"  # Extracted by bootstrap.sh after the SHA-512 check.
    for path in (lock, pnpm):
        require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size > 0)
    node = Path(shutil.which("node") or "").resolve(strict=True)
    require(node.is_file() and not node.is_relative_to(ROOT / "work/upstream"))
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="mwa-audit-") as folder:
        project = Path(folder)
        shutil.copyfile(lock, project / lock.name)
        (project / "package.json").write_text('{"name":"mwa-audit","version":"0.0.0","private":true}\n')
        # No caller tokens, npm configuration, node preload hooks or upstream workspace files.
        env = {
            "PATH": str(node.parent) + os.pathsep + os.defpath, "HOME": folder, "CI": "true",
            "TMPDIR": folder, "npm_config_registry": "https://registry.npmjs.org/",
            "npm_config_ignore_scripts": "true", "npm_config_ignore_pnpmfile": "true",
            "npm_config_manage_package_manager_versions": "false",
        }
        # Some managed build hosts require their system proxy for registry access.
        # Do not inherit proxy credentials, custom npm settings or arbitrary CA paths.
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        if proxy:
            parts = urlsplit(proxy)
            require(parts.scheme in ("http", "https") and parts.hostname and parts.username is None
                    and parts.password is None and parts.path in ("", "/") and not parts.query and not parts.fragment)
            env["HTTPS_PROXY"] = proxy
            env["NODE_USE_SYSTEM_CA"] = "1"
        cmd = [str(node), str(pnpm), "audit", "--json"]
        if prod:
            cmd.append("--prod")
        result = subprocess.run(cmd, cwd=project, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=180)
        return summarize(result.stdout, result.returncode, prod)


def main():
    lines = ["### Isolated MWA lockfile audit", ""]
    passed = True
    for prod in (False, True):
        try:
            result, ok = audit(prod)
            # Direct builds never inherit the exception list for archived c6.
            if ((os.getenv("CHANNEL") == "pr" or (os.getenv("MWA_AUTOMATIC") == "true" and int(os.environ["CODE"]) >= 7))
                    and not result.startswith("PASS ")):
                ok = False
                result = "BLOCK · direct build requires a clean audit · " + result
        except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
            # Never forward raw registry responses, errors, dependency names or upstream paths.
            result, ok = "BLOCK · missing input, registry failure or inconsistent audit response", False
        lines.append(f"- {'Production' if prod else 'All dependencies'} · {result}")
        passed = passed and ok
    summary = "\n".join(lines) + "\n"
    print(summary, end="")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(summary)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
