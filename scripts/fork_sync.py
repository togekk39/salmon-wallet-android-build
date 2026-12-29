"""Git object operations only. Never check out, import or execute upstream code in this job."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fork_input import CONFIG
import mwa_track as track
from releases import UPSTREAM, checked_sha, github, require

URL = "https://github.com/" + track.REPO + ".git"
UPSTREAM_URL = "https://github.com/" + UPSTREAM + ".git"
SOURCE = "refs/heads/mwa-source"
STAGING = "refs/heads/upstream-staging"
LEDGER = "refs/heads/mwa-history"


class Objects:
    def __init__(self, directory):
        self.path = directory
        self.git("init", "--bare", "-q")

    def git(self, *args, data=None, raw=False):
        out = subprocess.check_output(["git", "-c", "credential.helper=!gh auth git-credential",
            "-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            *args], cwd=self.path, input=data, timeout=240)
        return out if raw else out.decode().strip()

    def fetch(self, *refs):
        self.git("fetch", "--no-tags", "-q", URL, *refs)

    def commit(self, tree, title, *parents):
        args = [arg for parent in parents for arg in ("-p", checked_sha(parent))]
        return checked_sha(self.git("commit-tree", checked_sha(tree), *args, "-m", title))

    def snapshot(self, pin, previous):
        # Relocate upstream workflows as inert source so no foreign Action is installed.
        rows = self.git("ls-tree", "-rz", checked_sha(pin), raw=True)
        require(b"\t.github/upstream-workflows/" not in rows, "Reserved archive path")
        self.git("read-tree", "--empty")
        self.git("update-index", "-z", "--index-info",
                 data=rows.replace(b"\t.github/workflows/", b"\t.github/upstream-workflows/"))
        tree = self.git("write-tree")
        require(self.git("ls-tree", "-rz", tree, raw=True).replace(
            b"\t.github/upstream-workflows/", b"\t.github/workflows/") == rows, "Incomplete snapshot")
        return self.commit(tree, f"Snapshot {UPSTREAM} {pin} (upstream workflows archived)", previous)

    def inspect(self, source):
        entries = self.git("ls-tree", "-rz", checked_sha(source), raw=True).split(b"\0")[:-1]
        for entry in entries:
            meta, path = entry.split(b"\t", 1)
            require(meta.split()[0] in (b"100644", b"100755") and
                    not path.lower().startswith(b".github/workflows/") and
                    all(c >= 32 and c != 127 for c in path), "Disallowed source entry")

    def merge(self, base, other):
        result = subprocess.run(["git", "merge-tree", "--write-tree", "--no-messages",
                                 checked_sha(base), checked_sha(other)], cwd=self.path,
                                capture_output=True, timeout=120)
        if result.returncode == 1:
            return None
        result.check_returncode()
        return self.commit(result.stdout.decode().strip(), "Integrate Salmon staging into MWA", base, other)

    def check_pair(self, base, candidate):
        for key in ("source", "snapshot"):
            self.git("merge-base", "--is-ancestor", base[key], candidate[key])
        self.git("merge-base", "--is-ancestor", candidate["snapshot"], candidate["source"])
        header = self.git("log", "-1", "--format=%s", candidate["snapshot"])
        require(header == f"Snapshot {UPSTREAM} {candidate['pin']} (upstream workflows archived)",
                "Wrong upstream snapshot")
        self.inspect(candidate["source"])
        self.inspect(candidate["snapshot"])

    def push(self, *refs):
        self.git("push", "--atomic", URL, *refs)


def ref(branch):
    return checked_sha(github(track.REPO, "git/ref/" + branch.removeprefix("refs/"))["object"]["sha"])


def last(row):
    if row["versionCode"] == 10:
        previous = CONFIG["baseline"]
    else:
        previous = {key: ref("refs/tags/mwa-" + key + "-c" + str(row["versionCode"]))
                    for key in ("source", "snapshot")}
        previous["pin"] = row["sha"]
    require(row["sha"] == previous["pin"] and previous["source"] == ref(SOURCE)
            and previous["snapshot"] == ref(STAGING), "Published fork and ledger diverged")
    return previous


def open_draft(refname, reason, pin):
    result = subprocess.run(["gh", "pr", "create", "--repo", track.REPO, "--draft", "--base", "mwa-source",
                             "--head", refname, "--title", "Review upstream " + pin[:12],
                             "--body", reason + ". Do not merge directly. Pin the reviewed resolution in the build recipe."])
    if result.returncode:
        print("::warning::Could not open the draft PR. Use the comparison in the job summary.")


def review(env, git, refname, snapshot, reason, pin):
    branch = "refs/heads/" + refname
    existing = git.git("ls-remote", "--refs", URL, branch)
    if existing:
        # A fresh snapshot may differ in timestamp. Check the proposed contents and ancestry.
        proposal = checked_sha(existing.split("\t")[0])
        git.fetch(proposal)
        fmt = "--format=%T %P %s"
        require(git.git("log", "-1", fmt, proposal) == git.git("log", "-1", fmt, snapshot),
                "Pending review branch changed")
    else:
        git.push(snapshot + ":" + branch)
        # GitHub may require the owner to enable PR creation. Always provide a comparison link.
        open_draft(refname, reason, pin)
    url = f"https://github.com/{track.REPO}/compare/mwa-source...{refname}"
    track.summary(f"### MWA build paused for review · {reason}\n\n"
                  f"[Review upstream `{pin}`]({url}) and pin the resolution in `config/mwa-fork.json`. "
                  "The published wallet and version are unchanged.\n")
    if env["GITHUB_EVENT_NAME"] != "schedule":
        raise ValueError("Pending review: " + refname)
    print(f"::warning::MWA build skipped pending review of {refname}")
    with open(env["GITHUB_OUTPUT"], "a") as f:
        print("ready=false", file=f)


def stage(env, git):
    _, row = track.history()
    base = last(row)
    resolution = CONFIG.get("resolution", {})
    recorded = env.get("RECORDED") == "true"
    require(not recorded or env["GITHUB_EVENT_NAME"] == "workflow_dispatch", "Manual rebuild only")
    if resolution.get("previous") == base["source"] and (not recorded or resolution["pin"] == row["sha"]):
        # Explicitly reviewed merge, including the initial c11 migration. Never substitute a newer tip.
        candidate = {k: checked_sha(resolution[k]) for k in ("pin", "snapshot", "source")}
        git.fetch(candidate["source"])
        git.check_pair(base, candidate)
    elif recorded:
        candidate = base.copy()
    else:
        upstream = github(UPSTREAM, "")
        require(upstream["id"] == track.resolver.UPSTREAM_ID and upstream["full_name"] == UPSTREAM and
                upstream["default_branch"] == "staging", "Wrong upstream")
        pin = checked_sha(track.resolver.branch_sha("staging"))
        candidate = base.copy()
        if pin != base["pin"]:
            track.resolver.comparison(base["pin"], pin)
            git.fetch(base["source"])
            git.git("fetch", "--no-tags", "--depth=1", UPSTREAM_URL, pin)
            snapshot = git.snapshot(pin, base["snapshot"])
            git.inspect(snapshot)
            source = git.merge(base["source"], snapshot)
            refname = "mwa-integration/" + base["source"][:12] + "-" + pin
            changes = git.git("diff", "--name-only", "-z", base["snapshot"], snapshot, raw=True).split(b"\0")
            protected = {b"pnpm-lock.yaml", b"package.json", b"pnpm-workspace.yaml", b".npmrc",
                         b"eas.json", b".nvmrc", b"app.json", b".gitattributes"}
            if source is None or any(f.split(b"/")[-1] in protected for f in changes):
                reason = "Merge conflict" if source is None else "Installation policy changed"
                return review(env, git, refname, snapshot, reason, pin)
            candidate = dict(pin=pin, snapshot=snapshot, source=source)
            git.check_pair(base, candidate)
            git.push(source + ":refs/heads/mwa-candidate/" + source)
    with open(env["GITHUB_OUTPUT"], "a") as f:
        for prefix, entry in (("", candidate), ("old_", base)):
            for name, value in entry.items():
                print(prefix + name + "=" + checked_sha(value), file=f)
        print("ready=true", file=f)
    print("Upstream / fork source", candidate["pin"], candidate["source"])


def publish(env, row, old, token, data):
    base = last(old)
    candidate = dict(source=checked_sha(env["FORK_SOURCE"]), snapshot=checked_sha(env["FORK_SNAPSHOT"]),
                     pin=checked_sha(row["sha"]))
    publish_pair(base, candidate, row["versionCode"], token, data)


def publish_pair(base, candidate, version, token, data):
    code = str(version)
    with tempfile.TemporaryDirectory() as directory:
        git = Objects(directory)
        git.fetch(candidate["source"], LEDGER + ":" + LEDGER)
        git.check_pair(base, candidate)
        require(git.git("rev-parse", LEDGER + ":state.json") == token, "Ledger moved")
        git.git("read-tree", LEDGER)
        blob = git.git("hash-object", "-w", "--stdin", data=data)
        git.git("update-index", "--add", "--cacheinfo", "100644," + checked_sha(blob) + ",state.json")
        commit = git.commit(git.git("write-tree"), "Verified MWA c" + code + " from " + candidate["source"],
                            git.git("rev-parse", LEDGER))
        # Non-forced fast forwards only. One failure rejects all refs, including the phone record.
        git.push(commit + ":" + LEDGER, candidate["source"] + ":" + SOURCE,
                 candidate["snapshot"] + ":" + STAGING,
                 candidate["source"] + ":refs/tags/mwa-source-c" + code,
                 candidate["snapshot"] + ":refs/tags/mwa-snapshot-c" + code)


if __name__ == "__main__":
    track.check_run(os.environ)
    with tempfile.TemporaryDirectory() as temporary:
        stage(os.environ, Objects(temporary))
