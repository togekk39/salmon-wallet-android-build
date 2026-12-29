"""Exercises real three-way Git merges and atomic pushes to an isolated bare repository."""
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fork_sync as sync


class ForkIntegration(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.git = sync.Objects(directory)
        self.addCleanup(setattr, sync, 'URL', sync.URL)
        sync.URL = directory
        empty = self.git.git("mktree", data=b"")
        root = self.git.commit(empty, "Initial common tree")
        self.pin = self.revision(root, "apps/mobile/main.ts", b"upstream\n")
        self.pin = self.revision(self.pin, ".github/workflows/example.yml", b"name: example\n")
        snap = self.git.snapshot(self.pin, root)
        self.base = dict(pin=self.pin, snapshot=snap, source=self.revision(snap, "apps/mobile/main.ts", b"offline\n"))
        self.ledger = self.revision(root, "state.json", b'{"versionCode":10}\n')
        self.token = self.git.git("rev-parse", self.ledger + ":state.json")
        for ref, value in ((sync.SOURCE, self.base["source"]), (sync.STAGING, snap), (sync.LEDGER, self.ledger)):
            self.git.git("update-ref", ref, value)

    def revision(self, parent, path, data, mode="100644"):
        self.git.git("read-tree", parent)
        blob = self.git.git("hash-object", "-w", "--stdin", data=data)
        self.git.git("update-index", "--add", "--cacheinfo", mode + "," + blob + "," + path)
        return self.git.commit(self.git.git("write-tree"), "Change " + path, parent)

    def candidate(self):
        pin = self.revision(self.pin, "packages/shared/new.ts", b"new feature\n")
        snapshot = self.git.snapshot(pin, self.base["snapshot"])
        src = self.git.merge(self.base["source"], snapshot)
        self.git.git("update-ref", "refs/heads/candidate", src)
        return dict(pin=pin, source=src, snapshot=snapshot)

    def test_preserves_local_changes_and_archives_workflows(self):
        pair = self.candidate()
        self.git.check_pair(self.base, pair)
        src = pair["source"]
        self.assertEqual(self.git.git("show", src + ":apps/mobile/main.ts"), "offline")
        self.assertEqual(self.git.git("show", src + ":packages/shared/new.ts"), "new feature")
        self.assertEqual(self.git.git("show", src + ":.github/upstream-workflows/example.yml"), "name: example")
        self.assertFalse(self.git.git("ls-tree", src, ".github/workflows"))

    def test_conflicting_changes_stop_before_publication(self):
        changed = self.revision(self.pin, "apps/mobile/main.ts", b"new upstream\n")
        self.assertIsNone(self.git.merge(self.base["source"], self.git.snapshot(changed, self.base["snapshot"])))
        self.assertUnchanged()

    def stage(self, pin, event="schedule", resolution=None):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.output = Path(temp) / "output"
        env = {"GITHUB_EVENT_NAME": event, "GITHUB_OUTPUT": str(self.output)}
        upstream = dict(id=sync.track.resolver.UPSTREAM_ID, full_name=sync.UPSTREAM, default_branch="staging")
        with patch.object(sync.track, "history", return_value=(self.token, {"sha": self.pin})), \
             patch.object(sync, "last", return_value=self.base), \
             patch.object(sync, "UPSTREAM_URL", sync.URL), \
             patch.object(sync, "github", return_value=upstream), \
             patch.object(sync.track.resolver, "branch_sha", return_value=pin), \
             patch.object(sync.track.resolver, "comparison"), \
             patch.dict(sync.CONFIG, resolution=resolution or {}), \
             patch.object(sys, "stdout", new_callable=io.StringIO) as log:
            sync.stage(env, sync.Objects(temp))
            self.log = log.getvalue()
        return dict(line.split("=") for line in self.output.read_text().splitlines())

    def test_scheduled_conflict_waits_without_publishing_or_reopening_draft(self):
        pin = self.revision(self.pin, "apps/mobile/main.ts", b"new upstream\n")
        name = f"mwa-integration/{self.base['source'][:12]}-{pin}"
        with patch.object(sync, "open_draft") as draft, patch.object(sync.track, "summary") as summary:
            for _ in range(2):
                self.assertEqual(self.stage(pin), {"ready": "false"})
                self.assertIn("::warning::MWA build skipped pending review of " + name, self.log)
                self.assertIn("compare/mwa-source..." + name, summary.call_args.args[0])
                self.assertUnchanged()
            self.assertEqual(summary.call_count, 2)
            with self.assertRaisesRegex(ValueError, "Pending review"):
                self.stage(pin, "workflow_dispatch")
            draft.assert_called_once_with(name, "Merge conflict", pin)
            self.git.git("update-ref", "refs/heads/" + name, self.base["source"])
            with self.assertRaisesRegex(ValueError, "branch changed"):
                self.stage(pin)
            self.assertFalse(self.output.exists())
            self.assertUnchanged()

    def test_protected_input_waits_for_pinned_resolution(self):
        pin = self.revision(self.pin, "apps/mobile/package.json", b"{}\n")
        with patch.object(sync, "open_draft") as draft, patch.object(sync.track, "summary"):
            self.assertEqual(self.stage(pin), {"ready": "false"})
            name, reason, _ = draft.call_args.args
            self.assertEqual(reason, "Installation policy changed")
            snapshot = self.git.git("rev-parse", "refs/heads/" + name)
            source = self.git.merge(self.base["source"], snapshot)
            self.git.git("update-ref", "refs/heads/reviewed", source)
            reviewed = dict(previous=self.base["source"], pin=pin, source=source, snapshot=snapshot)
            actual = self.stage(self.pin, resolution=reviewed)
            self.assertEqual(actual, dict(ready="true", pin=pin, source=source, snapshot=snapshot,
                                         **{"old_" + key: val for key, val in self.base.items()}))
            self.assertUnchanged()

    def test_schedule_keeps_normal_updates_and_fails_on_unsafe_input(self):
        pin = self.revision(self.pin, "packages/shared/new.ts", b"feature\n")
        outputs = self.stage(pin)
        self.assertEqual(outputs["ready"], "true")
        self.assertEqual(outputs["pin"], pin)
        self.git.check_pair(self.base, outputs)
        self.assertEqual(self.stage(self.pin)["source"], self.base["source"])
        with self.assertRaisesRegex(ValueError, "Disallowed"):
            self.stage(self.revision(self.pin, "link", b"target", "120000"))
        self.assertFalse(self.output.exists())
        self.assertUnchanged()

    def test_rejects_unrelated_pin_and_executable_inputs(self):
        pair = self.candidate()
        with self.assertRaisesRegex(ValueError, "Wrong upstream"):
            self.git.check_pair(self.base, dict(pair, pin=self.pin))
        for path, mode in ((".github/workflows/build.yml", "100644"), ("link", "120000")):
            changed = self.revision(pair["source"], path, b"other", mode)
            with self.assertRaisesRegex(ValueError, "Disallowed"):
                self.git.check_pair(self.base, dict(pair, source=changed))

    def assertUnchanged(self):
        for ref, key in ((sync.SOURCE, "source"), (sync.STAGING, "snapshot")):
            self.assertEqual(self.git.git("rev-parse", ref), self.base[key])
        self.assertEqual(self.git.git("rev-parse", sync.LEDGER), self.ledger)

    def test_atomic_update_including_phone_state(self):
        pair = self.candidate()
        data = b'{"versionCode":11}\n'
        sync.publish_pair(self.base, pair, 11, self.token, data)
        self.assertEqual(self.git.git("show", sync.LEDGER + ":state.json", raw=True), data)
        for ref, key in ((sync.SOURCE, "source"), (sync.STAGING, "snapshot")):
            self.assertEqual(self.git.git("rev-parse", ref), pair[key])
            self.assertEqual(self.git.git("rev-parse", "refs/tags/mwa-" + key + "-c11"), pair[key])

    def test_consumed_code_or_stale_ledger_cannot_move_any_branch(self):
        pair = self.candidate()
        with self.assertRaisesRegex(ValueError, "Ledger moved"):
            sync.publish_pair(self.base, pair, 11, self.pin, b"stale")
        self.assertUnchanged()
        self.git.git("update-ref", "refs/tags/mwa-source-c11", self.base["source"])
        with self.assertRaises(subprocess.CalledProcessError):
            sync.publish_pair(self.base, pair, 11, self.token, b"collision")
        self.assertUnchanged()
        self.assertFalse(self.git.git("tag", "--list", "mwa-snapshot-c11"))
