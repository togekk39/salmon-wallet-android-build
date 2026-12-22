"""Exercises real three-way Git merges and atomic pushes to an isolated bare repository."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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
