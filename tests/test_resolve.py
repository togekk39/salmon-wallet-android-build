"""Tracker decisions against an offline, mutable GitHub fixture. No wallets or credentials."""

import base64
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("resolver", SCRIPTS / "resolve-upstream.py")
tracker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tracker)
import releases

REPO = "example/community"
SOURCE = "1" * 40
NEXT = "2" * 40
RECIPE = "a" * 40
TAG = "mobile/v1.5.0"


class ResolveTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "repository": tracker.UPSTREAM,
            "development": {"ref": "refs/heads/staging", "baseline": SOURCE},
            "stable": None,
        }
        self.approval = {
            "ref": f"refs/tags/{TAG}", "sha": SOURCE, "version": "1.5.0",
            "evidence": "https://docs.salmonwallet.io/getting-started/release-notes",
        }
        self.head = SOURCE
        self.run = {
            "path": tracker.WORKFLOW, "event": "schedule", "conclusion": "success",
            "head_branch": "main", "head_repository": {"full_name": REPO},
            "head_sha": RECIPE, "run_attempt": 1,
        }
        self.markers = []
        self.tags = [{"name": TAG, "commit": {"sha": SOURCE}}]
        self.status = "ahead"
        self.files = []
        self.native_version = "1.5.0"
        self.get = self.enterContext(patch.object(tracker, "github", side_effect=self.api))
        self.enterContext(patch.object(tracker, "pages", side_effect=self.listing))
        self.history = self.enterContext(patch.object(tracker, "ledger", return_value=[]))

    def api(self, repository, path):
        if repository == REPO:
            if not path:
                return {"default_branch": "main"}
            if path == "actions/runs/7":
                return self.run
        self.assertEqual(repository, tracker.UPSTREAM)
        if not path:
            return {"full_name": tracker.UPSTREAM, "id": tracker.UPSTREAM_ID,
                    "default_branch": "staging"}
        if path in ("git/ref/heads/staging", "git/ref/heads/main"):
            return {"ref": "refs/heads/" + path.split("/")[-1],
                    "object": {"sha": self.head, "type": "commit"}}
        if path.startswith("contents/apps/mobile/"):
            self.assertIn(path.split("?ref=")[-1], {SOURCE, NEXT})
            data = ({"version": self.native_version} if "fingerprint" in path
                    else {"expo": {"version": "1.5.0"}})
            return {"type": "file", "encoding": "base64",
                    "content": base64.b64encode(json.dumps(data).encode()).decode()}
        if path == f"compare/{SOURCE}...{NEXT}?per_page=1":
            return {"status": self.status, "base_commit": {"sha": SOURCE},
                    "merge_base_commit": {"sha": SOURCE}, "files": self.files}
        self.fail(f"Unexpected GET {path}")

    def listing(self, repository, path, *, key=None):
        if (repository, path, key) == (REPO, "actions/artifacts", "artifacts"):
            return self.markers
        if (repository, path, key) == (tracker.UPSTREAM, "tags", None):
            return self.tags
        self.fail(f"Unexpected listing {path}")

    def resolve(self, channel="development", recipe=RECIPE, rebuild=False):
        return tracker.resolve(self.config, channel, REPO, recipe, rebuild)

    def success(self):
        self.markers.append({"name": f"success-development-{SOURCE}-{RECIPE}-1",
                             "expired": False, "workflow_run": {"id": 7}})

    def test_baseline_no_update_rebuild_and_recipe_change(self):
        result = self.resolve()
        self.assertTrue(result["build"] and result["review_required"])
        self.assertEqual(result["previous_sha"], SOURCE)
        self.success()
        self.assertFalse(self.resolve()["build"])
        self.assertTrue(self.resolve(rebuild=True)["build"])
        self.assertTrue(self.resolve(recipe="b" * 40)["build"])

    def test_failed_expired_or_forged_history_never_suppresses_build(self):
        self.success()
        for key, bad in [("event", "pull_request"), ("path", ".github/workflows/other.yml"),
                         ("head_branch", "feature"), ("head_repository", {"full_name": "bad/fork"}),
                         ("head_sha", NEXT), ("run_attempt", 2), ("conclusion", "failure")]:
            with self.subTest(key=key), patch.dict(self.run, {key: bad}):
                self.assertTrue(self.resolve()["build"])
        self.markers[0]["expired"] = True
        self.assertTrue(self.resolve()["build"])

    def test_changed_sensitive_paths_rename_and_summary_isolation(self):
        self.success()
        self.head = NEXT
        self.files = [{"filename": "docs/README.md"}]
        self.assertFalse(self.resolve()["review_required"])
        self.files += [{"filename": "docs/moved.md", "previous_filename": "pnpm-lock.yaml"},
                       {"filename": "foo\nbuild=false"}]
        result = self.resolve()
        self.assertTrue(result["build"] and result["review_required"])
        self.assertEqual(result["sensitive_files"], ["foo\nbuild=false", "pnpm-lock.yaml"])
        self.assertTrue(result["compare_url"].endswith(f"{SOURCE}...{NEXT}"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(path / "out"),
                                         "GITHUB_STEP_SUMMARY": str(path / "summary")}), redirect_stdout(io.StringIO()):
                tracker.emit(result, path / "candidate.json")
            self.assertNotIn("build=false", (path / "out").read_text())
            self.assertEqual(json.loads((path / "candidate.json").read_text()), result)

    def test_compare_cap_falls_back_to_full_trees(self):
        self.files = [{"filename": "partial"}] * 300
        self.head = NEXT
        before = {"old": ("100644", SOURCE), "script": ("100644", SOURCE)}
        after = {"script": ("100755", SOURCE), "new": ("100644", NEXT)}
        with patch.object(tracker, "tree", side_effect=[before, after]):
            self.assertEqual(self.resolve()["files"], ["new", "old", "script"])

    def test_force_push_wrong_repo_and_api_failure_stop(self):
        self.head = NEXT
        self.status = "diverged"
        with self.assertRaisesRegex(ValueError, "fast-forward"):
            self.resolve()
        with patch.dict(self.config, {"repository": "fork/wallet"}), self.assertRaises(ValueError):
            self.resolve()
        self.get.side_effect = RuntimeError("GitHub unavailable")
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            self.resolve()

    def test_observation_does_not_approve_mobile_tag(self):
        result = self.resolve("stable")
        self.assertFalse(result["build"])
        self.assertEqual(result["observed_mobile_tags"], {TAG: SOURCE})
        self.history.assert_not_called()
        self.tags.append({"name": "mobile/v1.5.0-rc", "commit": {"sha": NEXT}})
        with self.assertRaisesRegex(ValueError, "Unknown mobile tag"):
            self.resolve("stable")

    def test_reject_unapproved_refs_moved_tags_and_native_mismatch(self):
        self.config["stable"] = self.approval
        for update in [{"ref": "refs/heads/staging"}, {"ref": "refs/tags/extension/v1.5.0"},
                       {"evidence": "https://example.com/"}, {"sha": NEXT}]:
            with self.subTest(update=update), patch.dict(self.approval, update), self.assertRaises(ValueError):
                self.resolve("stable")
        self.native_version = "1.4.0"
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            self.resolve("stable")
        self.tags.clear()
        with self.assertRaisesRegex(ValueError, "disappeared"):
            self.resolve("stable")

    def test_raw_sha_must_be_on_production_history(self):
        self.config["stable"] = dict(self.approval, ref=SOURCE)
        self.head = NEXT
        self.assertEqual(self.resolve("stable")["sha"], SOURCE)
        self.status = "behind"
        with self.assertRaisesRegex(ValueError, "fast-forward"):
            self.resolve("stable")

    def test_stable_dedup_and_next_code(self):
        self.config["stable"] = self.approval
        first = self.resolve("stable")
        self.assertTrue(first["build"] and first["review_required"])
        self.assertEqual(first["version_code"], 1)
        self.history.return_value = [first]
        self.assertFalse(self.resolve("stable", rebuild=True)["build"])
        changed = self.resolve("stable", recipe="b" * 40)
        self.assertTrue(changed["build"])
        self.assertEqual(changed["version_code"], 2)
        self.history.return_value.append(changed)
        self.assertEqual(self.resolve("stable")["version_code"], 1)
        self.approval["sha"] = self.tags[0]["commit"]["sha"] = NEXT
        with self.assertRaisesRegex(ValueError, "previously published"):
            self.resolve("stable")

    def test_orphaned_tag_and_code_overflow_block_publication(self):
        refs = [{"ref": "refs/tags/android-v1", "object": {"type": "commit", "sha": RECIPE}}]
        with patch.object(releases, "github", return_value=refs), patch.object(releases, "pages", return_value=[]):
            with self.assertRaisesRegex(ValueError, "Orphaned"):
                releases.ledger(REPO, self.config)
        with self.assertRaisesRegex(ValueError, "version code"):
            releases.tag_name("1.5.0", SOURCE, RECIPE, releases.MAX_CODE + 1)


class GithubTransportTests(unittest.TestCase):
    def test_retries_transient_error_and_rejects_tampered_metadata(self):
        error = urllib.error.HTTPError("api", 503, "Retry", {}, None)
        with patch("urllib.request.build_opener") as opener, patch("time.sleep") as sleep:
            opener.return_value.open.side_effect = [error, io.BytesIO(b"[]"), io.BytesIO(b"{}")]
            self.assertEqual(releases.github(REPO, "releases"), [])
            sleep.assert_called_once_with(1)
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                releases.github(REPO, "releases/assets/1", asset=True, digest="sha256:" + "0" * 64)

    def test_redirect_to_asset_cdn_drops_token_and_rejects_foreign_domain(self):
        request = urllib.request.Request("https://api.github.com/repos/example/community/releases/assets/1",
                                         headers={"Accept": "application/octet-stream"})
        request.add_unredirected_header("Authorization", "Bearer placeholder")
        handler = releases.AssetRedirect()
        cdn = "https://release-assets.githubusercontent.com/asset"
        redirected = handler.redirect_request(request, None, 302, "", {}, cdn)
        self.assertFalse(redirected.has_header("Authorization"))
        with self.assertRaisesRegex(ValueError, "redirect"):
            handler.redirect_request(request, None, 302, "", {}, "https://example.com/asset")
