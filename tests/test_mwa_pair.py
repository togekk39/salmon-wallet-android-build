"""Check the actual APK pair the isolated MWA emulator job will install."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import test_apk as apk
else:
    import test_apk as apk


@unittest.skipUnless((apk.TOOLS / "aapt2").is_file() and apk.PLATFORM.is_file(), "needs Android 37 SDK")
class MWAPair(unittest.TestCase):
    def test_upgrade_from_previous_artifact(self):
        # Isolate all fixtures, including the generated test certificate.
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            for folder in ("config", "scripts", "work/input", "work/previous"):
                (root / folder).mkdir(parents=True)
            for path in ("config/toolchain.json", "config/upstream.json", "config/mwa-test.json",
                         "scripts/sign-mwa-test.sh", "scripts/provenance.py", "scripts/releases.py",
                         "scripts/verify-apk.py"):
                shutil.copy(apk.ROOT / path, root / path)
            env = {key: os.environ[key] for key in ("PATH", "JAVA_HOME", "ANDROID_HOME") if key in os.environ}
            env.update(HOME=tempdir, RUNNER_TEMP=tempdir, GITHUB_ACTIONS="true", SMOKE_RUNNER="github-hosted",
                       RUNNER_OS="Linux", GITHUB_REPOSITORY="togekk39/salmon-wallet-android-build",
                       CHANNEL="mwa-test", MWA_AUTOMATIC="true", PIN="a" * 40, VERSION="1.6.0", CODE="6",
                       OLD_VERSION="1.5.0", OLD_CODE="4")
            src, dst = root / "work/previous/previous.apk", root / "work/input/unsigned.apk"
            # Use the same tiny, synthetic dex + JS fixture as the APK policy tests.
            apk.AndroidTools.setUpClass()
            self.addCleanup(apk.AndroidTools.doClassCleanups)
            fixture = apk.AndroidTools()
            for path, code, version in ((src, 4, "1.5.0"), (dst, 6, "1.6.0")):
                with patch.object(apk, "MANIFEST", apk.MANIFEST.replace("1.5.0", version)):
                    fixture.build_mwa_base(code)
                    shutil.copyfile(fixture.fixture(base="mwa.apk"), path)

            def digest(path):
                return hashlib.sha256(path.read_bytes()).hexdigest()

            env["OLD_DIGEST"] = digest(src)
            metadata = json.loads((root / "config/toolchain.json").read_text())
            metadata.pop("pnpmSha512")
            tools = dst.with_name("tools.json")
            tools.write_text(json.dumps(dict(metadata, javac="21.0.13", rnJavac="17.0.21")))
            dst.with_name("SHA256SUMS.txt").write_text("".join(f"{digest(f)}  {f.name}\n" for f in (dst, tools)))

            def run(**changes):
                return subprocess.run([root / "scripts/sign-mwa-test.sh"], cwd=root, env=env | changes,
                                      capture_output=True, text=True, timeout=240)

            signed = root / "work/mwa-signed"
            for changes in ({"OLD_DIGEST": "b" * 64}, {"OLD_CODE": "6"}, {"OLD_CODE": "7"},
                            {"OLD_CODE": "invalid"}, {"MWA_AUTOMATIC": "false"}, {"CODE": "2100000001"}):
                with self.subTest(changes=changes):
                    self.assertNotEqual(run(**changes).returncode, 0)
                    self.assertFalse(signed.exists())
            proc = run()
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(list(root.rglob("*.p12")))
            self.assertTrue((signed / "first.apk").is_file() and (signed / "second.apk").is_file())
            subprocess.run(["sha256sum", "--check", "--strict", "SHA256SUMS.txt"], cwd=signed,
                           check=True, capture_output=True)
            for name, code in (("first.apk", 4), ("second.apk", 6)):
                report = subprocess.check_output([apk.TOOLS / "aapt", "dump", "badging", signed / name], text=True)
                self.assertIn(f"versionCode='{code}'", report.splitlines()[0])
