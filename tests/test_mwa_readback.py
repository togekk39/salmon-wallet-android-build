import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from test_apk import bundle_fixture

spec = importlib.util.spec_from_file_location("reader", Path("scripts/recheck-mwa-bundle.py").resolve())
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)


class Readback(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = folder / "verified.zip"
        apk = folder / "test.apk"
        with zipfile.ZipFile(apk, "w") as z:
            z.writestr("assets/index.android.bundle", b"example")
            z.writestr("classes.dex", b"test")
        info = bundle_fixture(self.archive, apk.read_bytes(), reader.track.IDENTITY["certificateSha256"])
        self.row = dict(reader.track.IDENTITY, versionCode=7, versionName="1.6.0", runId=106,
                        recipe="c" * 40, sha="b" * 40, artifact=1234, sha256=info["sha256"],
                        zipSha256=hashlib.sha256(self.archive.read_bytes()).hexdigest())
        self.report = {k: info[k] for k in ("abi", "warnings", "permissions", "versionName", "versionCode",
                                            "sha256", "packageId")}
        self.report["certificateSha256"] = None

    def test_actual_archive_is_bound_to_run_and_local_report(self):
        with patch.dict(reader.SIGNER, verify=lambda *args: self.report.copy()):
            actual = reader.inspect(self.archive, self.row)
            self.assertEqual(actual["jsSha256"], hashlib.sha256(b"example").hexdigest())
            self.assertEqual(actual["dexFiles"], 1)
            with self.assertRaisesRegex(ValueError, "Wrong recorded"):
                reader.inspect(self.archive, dict(self.row, runId=107))
            self.report.update(warnings=["changed"])
            with self.assertRaisesRegex(ValueError, "Mismatch"):
                reader.inspect(self.archive, self.row)
            with self.assertRaisesRegex(SystemExit, "Bundle SHA-256"):
                reader.inspect(self.archive, dict(self.row, zipSha256="0" * 64))

    def test_manual_and_automatic_are_separate(self):
        r = self.row
        source = dict(head_sha=r["recipe"], head_branch="main", path=reader.track.WORKFLOW,
                      conclusion="success", head_repository={"full_name": reader.track.REPO})
        with patch.object(reader.track, "check_run"), patch.object(reader.track, "archived", return_value=True), \
                patch.object(reader, "github", return_value=source), \
                patch.object(reader.track, "history", return_value=("token", r)) as old:
            self.assertEqual(reader.select(dict(CURRENT_ID="1234", GITHUB_RUN_ID="106", PIN=r["sha"], CODE="7",
                             VERSION="1.6.0", GITHUB_SHA=r["recipe"], ZIP_DIGEST=r["zipSha256"],
                             EXPECTED_DIGEST=r["sha256"])), r)
            old.assert_not_called()
            env = dict(GITHUB_EVENT_NAME="workflow_dispatch",
                       GITHUB_WORKFLOW_REF=f"{reader.track.REPO}/.github/workflows/mwa-inspect.yml@refs/heads/main")
            self.assertEqual(reader.select(env), r)
            source["conclusion"] = "failure"
            with self.assertRaises(ValueError):
                reader.select(env)
            with self.assertRaises(ValueError):
                reader.select(dict(env, GITHUB_EVENT_NAME="schedule"))

    def test_record_depends_on_readback(self):
        auto = Path(".github/workflows/mwa-auto.yml").read_text()
        self.assertIn("needs.readback.result == 'success'", auto.split("\n  record:\n")[1])
        inspect = Path(".github/workflows/mwa-inspect.yml").read_text()
        self.assertNotIn(": write", inspect)
        self.assertNotIn("secrets.", inspect)
        self.assertEqual(inspect.count("GH_TOKEN"), 1)
