"""Test packaging without real signing keys, wallet contents or external services."""
from contextlib import chdir
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import provenance

spec = importlib.util.spec_from_file_location("package_mwa", Path("scripts/package-mwa.py").resolve())
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


class VerifiedBundle(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(chdir(folder))
        bundle.INPUT.mkdir(parents=True)
        self.apk = bundle.INPUT / "unsigned.apk"
        self.apk.write_bytes(b"fixture")
        self.tools = {k: v for k, v in provenance.TOOLS.items() if k != "pnpmSha512"}
        self.tools.update(javac="21.0.13", rnJavac="17.0.21")
        tools = bundle.INPUT / "tools.json"
        tools.write_text(json.dumps(self.tools))
        (bundle.INPUT / "SHA256SUMS.txt").write_text(bundle.checksums([self.apk, tools]))
        self.review = {
            "repository": bundle.REPO, "upstream": bundle.UPSTREAM, "recipe": "a" * 40,
            "sha": "b" * 40, "versionName": "1.5.1", "versionCode": 7, "runId": 1234,
            "previousCode": 6, "sourceOfPrevious": "archived", "files": ["apps/mobile/app.json"],
        }
        bundle.REVIEW.write_text(json.dumps(self.review))
        self.env = {
            "PIN": "b" * 40, "VERSION": "1.5.1", "CODE": "7", "GITHUB_SHA": "a" * 40,
            "GITHUB_RUN_ID": "1234", "GITHUB_REPOSITORY": bundle.REPO, "OLD_CODE": "6",
            "EXPECTED_DIGEST": bundle.digest(self.apk),
        }
        self.report = dict(sha256=bundle.digest(self.apk), packageId=bundle.PACKAGE,
                           versionCode=7, versionName="1.5.1", certificateSha256=None,
                           warnings=["testnet marker"], abi=["arm64-v8a"], permissions=[])
        self.inspect = self.enterContext(patch.object(bundle.subprocess, "check_output",
                                                       return_value=json.dumps(self.report)))

    def test_verified_flat_bundle(self):
        bundle.package(self.env)
        command = self.inspect.call_args.args[0]
        self.assertEqual(command[1:4], ["-I", bundle.ROOT / "scripts/verify-apk.py", "mwa-unsigned"])
        self.assertEqual(command[-3:], [bundle.PACKAGE, "1.5.1", "7"])
        out = bundle.OUTPUT
        expected = {"unsigned.apk", "build-info.json", "review.json", "tools.json", "LICENSE", "NOTICE"}
        self.assertEqual({p.name for p in out.iterdir()}, expected | {"SHA256SUMS.txt"})
        self.assertEqual((out / "SHA256SUMS.txt").read_text(),
                         bundle.checksums([out / name for name in sorted(expected)]))
        self.assertEqual(json.loads((out / "review.json").read_text()), self.review)
        info = json.loads((out / "build-info.json").read_text())
        policy = json.loads((bundle.ROOT / "config/mwa-signer.json").read_text())
        for key in self.review.keys() - {"files"}:
            self.assertEqual(info[key], self.review[key])
        self.assertEqual(info["certificateSha256"], policy["certificateSha256"])
        self.assertEqual(info["sha256"], self.env["EXPECTED_DIGEST"])
        self.assertEqual(info["warnings"], self.report["warnings"])
        self.assertEqual(info["tools"], self.tools)
        self.assertTrue(info["mwaVerified"] and info["upgradeVerified"])
        self.assertFalse(info["signed"])
        self.assertEqual(info["channel"], "mwa-test")
        self.assertIn("patches/mwa/03-r8.patch", info["patches"])
        seed = "patches/mwa/04-seed-length.patch"
        self.assertEqual(info["patches"][seed], bundle.digest(bundle.ROOT / seed))
        for path in ("patches/mwa/05-direct-rpc.patch", "patches/mwa/06-reviewed-lock.patch",
                    "patches/mwa/07-direct-recovery.patch"):
            self.assertEqual(info["patches"][path], bundle.digest(bundle.ROOT / path))
        for key in ("EXPO_PUBLIC_API_URL", "EXPO_PUBLIC_STATIC_API_URL", "EXPO_PUBLIC_ANALYTICS_URL"):
            self.assertNotIn(key, info["publicConfig"])

    def test_reject_version_gap_even_if_review_and_job_agree(self):
        # The phone requires prior == current - 1, even if the package was
        # never signed on the owner's phone. Do not publish an unusable ZIP.
        with self.assertRaises(ValueError):
            bundle.validate_review(self.env | {"OLD_CODE": "5"},
                json.loads((bundle.ROOT / "config/mwa-signer.json").read_text()),
                self.review | {"previousCode": 5})

    def test_access_patch_in_next_release(self):
        self.review.update(previousCode=8, versionCode=9)
        bundle.REVIEW.write_text(json.dumps(self.review))
        self.report.update(versionCode=9)
        self.inspect.return_value = json.dumps(self.report)
        bundle.package(self.env | {"CODE": "9", "OLD_CODE": "8"})
        info = json.loads((bundle.OUTPUT / "build-info.json").read_text())
        path = "patches/mwa/08-android-access.patch"
        self.assertEqual(info["patches"][path], bundle.digest(bundle.ROOT / path))
        self.assertNotIn("patches/mwa/09-return-grace.patch", info["patches"])

    def test_return_grace_digest_and_access_in_c10(self):
        self.review.update(previousCode=9, versionCode=10)
        bundle.REVIEW.write_text(json.dumps(self.review))
        self.report.update(versionCode=10)
        self.inspect.return_value = json.dumps(self.report)
        bundle.package(self.env | {"CODE": "10", "OLD_CODE": "9"})
        info = json.loads((bundle.OUTPUT / "build-info.json").read_text())
        for path in ("patches/mwa/08-android-access.patch", "patches/mwa/09-return-grace.patch"):
            self.assertEqual(info["patches"][path], bundle.digest(bundle.ROOT / path))

    def test_reject_wrong_run_or_source(self):
        for update in [
            {"sha": "a" * 40}, {"recipe": "b" * 40}, {"versionCode": 7.0}, {"versionName": "2.0.0"},
            {"upstream": "mirror/mobile"}, {"repository": "fork/test"}, {"runId": 1235},
            {"previousCode": 7}, {"previousCode": 3}, {"sourceOfPrevious": "other"}, {"files": "file"},
        ]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                bundle.REVIEW.write_text(json.dumps(self.review | update))
                bundle.package(self.env)
        self.inspect.assert_not_called()
        self.assertFalse(bundle.OUTPUT.exists())

    def test_reject_wrong_apk(self):
        for update in [{"sha256": "e" * 64}, {"versionCode": 6}, {"packageId": "other"},
                       {"certificateSha256": "a" * 64}]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.inspect.return_value = json.dumps(self.report | update)
                bundle.package(self.env)
        self.assertFalse(bundle.OUTPUT.exists())

    def test_reject_modified_build_outputs(self):
        self.apk.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "checksums"):
            bundle.package(self.env)
        self.inspect.assert_not_called()
        self.assertFalse(bundle.OUTPUT.exists())
