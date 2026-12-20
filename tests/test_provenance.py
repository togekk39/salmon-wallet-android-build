import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import provenance as p


class Gates(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(p.CONFIG, stable={"sha": "1"*40, "reviewed": True}, certificateSha256="d"*64)
        self.env = {
            "GITHUB_REPOSITORY": p.REPO, "GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "schedule",
            "GITHUB_WORKFLOW_REF": f"{p.REPO}/{p.WORKFLOW}@refs/heads/main", "GITHUB_RUN_ID": "101",
            "GITHUB_RUN_ATTEMPT": "2", "GITHUB_SHA": "2"*40, "ARTIFACT_ID": "123",
            "PIN": "1"*40, "UNSIGNED_HASH": "a"*64, "CODE": "8",
        }

    def test_requires_stable_approval_and_default_branch_tracker(self):
        p.approve(self.env, self.cfg)
        for overrides in ({"stable": None}, {"stable": {"sha": "1"*40}}, {"certificateSha256": None}):
            with self.assertRaises(ValueError):
                p.approve(self.env, self.cfg | overrides)
        for key, value in [("PIN", "3"*40), ("GITHUB_REF", "refs/heads/topic"),
                           ("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_WORKFLOW_REF", "untrusted"),
                           ("UNSIGNED_HASH", "anything"), ("GITHUB_REPOSITORY", p.UPSTREAM)]:
            with self.assertRaises(ValueError):
                p.approve(self.env | {key: value}, self.cfg)

    def test_requires_same_run_and_protected_environment(self):
        run = dict(path=p.WORKFLOW, head_branch="main", head_repository={"full_name": p.REPO},
                   event="schedule", head_sha="2"*40, run_attempt=2)
        item = dict(name="unsigned-stable-"+"1"*40+"-101-2", id=123, expired=False,
                    workflow_run={"id": 101, "head_sha": "2"*40}, digest="sha256:"+"d"*64)
        head = {"object": {"sha": "2"*40}}
        rules = {"protection_rules": [{"type": "required_reviewers", "reviewers": [1], "prevent_self_review": True}]}
        with patch.object(p, "github", side_effect=[run, item, head, rules]):
            p.artifact(self.env, "unsigned")
        for responses in [[run | {"path": "other.yml"}], [run | {"run_attempt": 1}],
                          [run, item | {"expired": True}], [run, item | {"name": "signed"}],
                          [run, item | {"workflow_run": {"id": 999}}],
                          [run, item, {"object": {"sha": "3"*40}}],
                          [run, item, head, {"protection_rules": []}]]:
            with patch.object(p, "github", side_effect=responses), self.assertRaises(ValueError):
                p.artifact(self.env, "unsigned")

    def test_constrained_build_metadata_and_checksum(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(p, "INPUT", Path(directory)):
            tools = {k: v for k, v in p.TOOLS.items() if k != "pnpmSha512"}
            apk, manifest, sums = (p.INPUT / s for s in ("unsigned.apk", "tools.json", "SHA256SUMS.txt"))
            apk.write_bytes(b"test")
            manifest.write_text(json.dumps(dict(tools, javac="21.0.13", rnJavac="17.0.21.1")))
            sums.write_text(p.checksums([apk, manifest]))
            self.assertEqual(p.read_tools()["javac"], "21.0.13")
            apk.write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                p.read_tools()
            manifest.write_text(json.dumps(dict(tools, javac="21.0.13", rnJavac="17.0.21.1", extra="unapproved")))
            sums.write_text(p.checksums([apk, manifest]))
            with self.assertRaises(ValueError):
                p.read_tools()

    def test_lockfile_inventory(self):
        lock = "lockfileVersion: '9.0'\npackages:\n  '@org/lib@1.2.3':\n  npm@11.0.0:\nsnapshots:\n"
        components = p.sbom(lock)["components"]
        self.assertEqual([c["purl"] for c in components], ["pkg:npm/%40org/lib@1.2.3", "pkg:npm/npm@11.0.0"])
        with self.assertRaises(ValueError):
            p.sbom(lock.replace("npm@11.0.0", "invalid_source"))

    def test_workflow_permissions_and_pins(self):
        root = Path(".github")
        for path in root.rglob("*.yml"):
            code = path.read_text()
            self.assertNotIn("pull_request_target", code)
            self.assertNotIn("secrets: inherit", code)
            for action in re.findall(r"uses: ([^\s]+)", code):
                self.assertRegex(action, r"^(?:\./\.github/[\w./-]+|actions/[\w-]+@[0-9a-f]{40})$")
            self.assertEqual(code.count("actions/checkout@"), code.count("persist-credentials: false"))
            if path.name != "publish-release.yml":
                self.assertNotIn("secrets.", code)
        build = (root / "workflows/build-android.yml").read_text()
        self.assertNotIn(": write", build)
        release = (root / "workflows/publish-release.yml").read_text()
        sign, rest = release.split("\n  attest:\n")
        self.assertIn("environment: android-signing", sign)
        self.assertNotIn(": write", sign)
        self.assertNotIn("secrets.", rest)
        self.assertNotIn("work/upstream", release)
        self.assertEqual(release.count("contents: write"), 1)
        self.assertIn("contents: write", rest.split("\n  publish:\n")[1])
        self.assertIn("17 */6 * * *", (root / "workflows/track-upstream.yml").read_text())
