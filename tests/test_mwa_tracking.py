"""Scheduled MWA updates must remain monotonically versioned independently of artifact retention."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import mwa_track as m

SHA = m.PROOF["upstream"]
NEXT = "b" * 40
RECIPE = "c" * 40
TOKEN = "1" * 40
ORIGINAL = dict(m.IDENTITY, sha=SHA, versionName="1.5.0", versionCode=4,
                recipe=m.PROOF["recipe"], artifact=m.PROOF["second"]["artifact"],
                sha256=m.PROOF["second"]["unsigned"], zipSha256="2"*64, runId=m.PROOF["buildRun"])
LATEST = dict(ORIGINAL, recipe=RECIPE, artifact=5432, versionCode=5, runId=9876)


def artifact(row):
    return dict(id=row["artifact"], name=f"MWA-verified-c{row['versionCode']}-{row['sha'][:12]}-1",
                expired=False, digest="sha256:" + row["zipSha256"],
                workflow_run=dict(id=row["runId"], head_branch="main", repository_id=1504871383,
                                  head_repository_id=1504871383, head_sha=row["recipe"]))


def phone_state(row):
    data = (json.dumps(row, sort_keys=True, indent=2) + "\n").encode()
    return dict(artifact(row), id=5433, name=f"MWA-state-c{row['versionCode']}-{row['sha'][:12]}-1.json",
                size_in_bytes=len(data), digest="sha256:" + hashlib.sha256(data).hexdigest())


class Tracking(unittest.TestCase):
    def setUp(self):
        self.repo = self.enterContext(patch.object(m, "github"))
        self.repo.return_value = dict(full_name=m.UPSTREAM, id=m.resolver.UPSTREAM_ID, default_branch="staging")
        self.tip = self.enterContext(patch.object(m.resolver, "branch_sha", return_value=SHA))
        self.enterContext(patch.object(m.resolver, "upstream_json", return_value={"expo": {"version": "1.5.1"}}))
        self.env = dict(PRIOR_STATE=TOKEN, GITHUB_SHA=RECIPE, PIN=SHA, CODE="5", VERSION="1.5.0",
                        GITHUB_RUN_ID="9876", ARTIFACT_ID="5432", EXPECTED_DIGEST=LATEST["sha256"],
                        GITHUB_RUN_ATTEMPT="1", ZIP_DIGEST=LATEST["zipSha256"], GITHUB_EVENT_NAME="schedule",
                        STATE_ARTIFACT_ID="5433")

    def test_first_candidate_then_no_change(self):
        with patch.object(m, "archived", return_value=True):
            self.assertEqual(m.plan(ORIGINAL, RECIPE, 9876)["versionCode"], 5)
            self.assertIsNone(m.plan(LATEST, RECIPE, 9877))
            self.assertIsNone(m.plan(LATEST, "e"*40, 9878))
            self.assertEqual(m.plan(LATEST, RECIPE, 9879, rebuild=True)["versionCode"], 6)

    def test_manual_recipe_change_keeps_recorded_source(self):
        with patch.object(m, "archived", return_value=True), patch.object(m.resolver, "upstream_json") as read:
            row = dict(LATEST, versionCode=8)
            result = m.plan(row, NEXT, 9988, recorded=True)
            self.assertEqual((result["sha"], result["versionName"], result["versionCode"], result["files"]),
                             (row["sha"], row["versionName"], 9, []))
            self.assertEqual(result["recipe"], NEXT)
            self.repo.assert_not_called()
            self.tip.assert_not_called()
            read.assert_not_called()

    def test_update_retries_and_expired_artifact(self):
        self.tip.return_value = NEXT
        with patch.object(m.resolver, "comparison", return_value={"files": [{"filename": "pnpm-lock.yaml"}]}), \
                patch.object(m, "archived", return_value=False):
            for run in (9877, 9878):
                result = m.plan(LATEST, RECIPE, run)
                self.assertEqual((result["versionCode"], result["versionName"], result["previousCode"]),
                                 (6, "1.5.1", 5))
                self.assertEqual(result["sourceOfPrevious"], "rebuilt")
                self.assertEqual(result["sensitiveFiles"], ["pnpm-lock.yaml"])
                self.assertEqual(result["sha"], NEXT)

    def test_ref_rewrite_or_overflow_stops(self):
        self.tip.return_value = NEXT
        with patch.object(m.resolver, "github", return_value={"status": "diverged"}):
            with self.assertRaisesRegex(ValueError, "fast-forward"):
                m.plan(LATEST, RECIPE, 9877)
        with patch.object(m.resolver, "changed_files", return_value=[]):
            with self.assertRaisesRegex(ValueError, "limit"):
                m.plan(dict(LATEST, versionCode=m.MAX_CODE), RECIPE, 9877)

    def test_invalid_or_missing_history_stops(self):
        for update in (dict(sha="staging"), dict(versionCode=3), dict(certificateSha256="0"*64),
                       dict(versionCode=4), dict(packageId="invalid"), dict(artifact=0)):
            with self.assertRaises(ValueError):
                m.validate(dict(LATEST, **update))
        self.repo.side_effect = RuntimeError("not found")
        with self.assertRaises(RuntimeError):
            m.history()

    def test_expiry_rebuilds_but_wrong_source_or_outage_blocks(self):
        self.repo.return_value = artifact(LATEST)
        self.assertTrue(m.archived(LATEST))
        for delta in (dict(id=23), dict(digest="sha256:"+"e"*64), dict(name="unsigned-pr")):
            self.repo.return_value = artifact(LATEST) | delta
            with self.assertRaises(ValueError):
                m.archived(LATEST)
        self.repo.return_value = dict(artifact(LATEST), expired=True)
        self.assertFalse(m.archived(LATEST))
        self.repo.side_effect = RuntimeError("GET returned 404")
        self.assertFalse(m.archived(LATEST))
        self.repo.side_effect = RuntimeError("GET returned 503")
        with self.assertRaises(RuntimeError):
            m.archived(LATEST)

    def test_only_verified_current_artifact_can_advance_history(self):
        run = dict(head_sha=RECIPE, head_branch="main", path=m.WORKFLOW,
                   event="schedule", head_repository={"full_name": m.REPO})
        with patch.object(m, "history", return_value=(TOKEN, ORIGINAL)), patch.object(m, "summary"), patch("builtins.print"), \
                patch.object(m.subprocess, "run") as write:
            for delta in (dict(PRIOR_STATE="e"*40), dict(CODE="4"), dict(CODE="6")):
                with self.assertRaises(ValueError):
                    m.record(self.env | delta)
            self.repo.side_effect = [artifact(LATEST), phone_state(LATEST), dict(run, event="pull_request")]
            with self.assertRaises(ValueError):
                m.record(self.env)
            write.assert_not_called()
            self.repo.side_effect = [artifact(LATEST), phone_state(LATEST), run]
            m.record(self.env)
            write.assert_called_once()
            data = json.loads(write.call_args.kwargs["input"])
            self.assertEqual(data["branch"], "mwa-history")
            self.assertEqual(data["sha"], TOKEN)
            self.assertEqual(json.loads(base64.b64decode(data["content"])), LATEST)
            self.assertEqual(base64.b64decode(data["content"]), m.state_bytes(LATEST))

    def test_missing_or_unrelated_phone_download_cannot_advance_history(self):
        state = phone_state(LATEST)
        wrong_digest = phone_state(dict(LATEST, zipSha256="3" * 64))["digest"]
        with patch.object(m, "history", return_value=(TOKEN, ORIGINAL)), patch.object(m.subprocess, "run") as write:
            self.repo.side_effect = [artifact(LATEST)]
            with self.assertRaises(ValueError):
                m.record(self.env | {"STATE_ARTIFACT_ID": ""})
            for change in (dict(id=5432), dict(expired=True), dict(name="state.json"),
                           dict(name=state["name"].replace("-1.json", "-2.json")),
                           dict(size_in_bytes=state["size_in_bytes"] + 1), dict(digest=wrong_digest),
                           dict(workflow_run=dict(state["workflow_run"], id=9875)),
                           dict(workflow_run=dict(state["workflow_run"], head_sha="0"*40))):
                with self.subTest(change=change):
                    self.repo.side_effect = [artifact(LATEST), state | change]
                    with self.assertRaisesRegex(ValueError, "Phone state"):
                        m.record(self.env)
            write.assert_not_called()

    def test_credential_boundaries_and_gates(self):
        workflow = Path(".github/workflows/mwa-auto.yml").read_text()
        readonly, write = workflow.split("\n  record:\n")
        self.assertNotIn(": write", readonly)
        self.assertEqual(write.count("contents: write"), 1)
        self.assertNotIn("download-artifact@", write)
        self.assertNotIn("actions/source", write)
        self.assertIn("needs.bundle.result == 'success'", write)
        self.assertIn("STATE_ARTIFACT_ID: ${{ needs.readback.outputs.state_id }}", write)
        self.assertIn("needs.verify.result == 'success'", readonly.split("\n  bundle:\n")[1])
        self.assertIn("needs.candidate.outputs.artifact_id", readonly)
        self.assertNotIn("secrets.", workflow)
