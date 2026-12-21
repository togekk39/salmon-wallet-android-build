"""Exercise real Android Build Tools on a disposable, non-wallet APK."""
import base64
import hashlib
import json
import os
import runpy
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / "scripts/verify-apk.py"
SIGN = ROOT / "scripts/sign-apk.sh"
SDK = Path(os.getenv("ANDROID_HOME", "missing"))
TOOLS = SDK / "build-tools/37.0.0"
PLATFORM = SDK / "platforms/android-37.0/android.jar"
PACKAGE = "io.github.togekk39.salmonwallet"
IDENTITY = [PACKAGE, "1.5.0", "77"]
TEST_PACKAGE = PACKAGE + ".mwatest"
TEST_IDENTITY = [TEST_PACKAGE, *IDENTITY[1:]]
TEST_LABEL = "Salmon Wallet (Unofficial MWA Test)"
MANIFEST = f"""
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{PACKAGE}"
          android:versionCode="77" android:versionName="1.5.0">
  <uses-sdk android:minSdkVersion="24" android:targetSdkVersion="37"/>
  <uses-permission android:name="android.permission.INTERNET"/>
  <uses-permission android:name="android.permission.CAMERA"/>
  <uses-permission android:name="android.permission.USE_BIOMETRIC"/>
  <uses-permission android:name="com.solanamobile.seedvault.ACCESS_SEED_VAULT"/>
  <application android:label="@string/app_name" android:allowBackup="false">
    <meta-data android:name="expo.modules.updates.ENABLED" android:value="false"/>
    <activity android:name=".MainActivity" android:exported="true">
      <intent-filter>
        <action android:name="android.intent.action.MAIN"/>
        <category android:name="android.intent.category.LAUNCHER"/>
      </intent-filter>
    </activity>
    <activity android:name=".MwaActivity" android:exported="true">
      <intent-filter>
        <action android:name="android.intent.action.VIEW"/>
        <category android:name="android.intent.category.DEFAULT"/>
        <category android:name="android.intent.category.BROWSABLE"/>
        <data android:scheme="solana-wallet"/>
      </intent-filter>
      <intent-filter>
        <category android:name="android.intent.category.DEFAULT"/>
        <data android:scheme="solana-wallet"/>
      </intent-filter>
    </activity>
  </application>
</manifest>
"""
JS = """
const fixture = ["https://te4x28v8e0.execute-api.us-east-1.amazonaws.com/prod",
                 "https://d1fh2pwo7kzely.cloudfront.net", "https://api.mainnet-beta.solana.com"];
"""


DIRECT_JS = """
const direct = ["https://api.mainnet-beta.solana.com", "https://api.devnet.solana.com",
                "https://api.testnet.solana.com", "https://blockstream.info/api", "https://mempool.space/api"];
"""


def bundle_fixture(path, apk, cert, *, changes=None, extra=None, symlink=False, tamper=None):
    info = dict(schema=1, channel="mwa-test", repository="togekk39/salmon-wallet-android-build",
                upstream="Salmon-HQ/salmon-wallet-frontend", sha="b" * 40, recipe="c" * 40,
                packageId=TEST_PACKAGE, certificateSha256=cert, versionName="1.6.0", versionCode=7,
                previousCode=6, sha256=hashlib.sha256(apk).hexdigest(), runId=106,
                mwaVerified=True, upgradeVerified=True, signed=False, tools={}, sourceOfPrevious="archived",
                abi=["arm64-v8a"], warnings=["JS bundle contains endpoint marker devnet",
                    "JS bundle contains endpoint marker testnet"], permissions=sorted([
                    "android.permission.CAMERA", "android.permission.INTERNET", "android.permission.USE_BIOMETRIC",
                    "com.solanamobile.seedvault.ACCESS_SEED_VAULT"]))
    info.update(changes or {})
    review = {k: info[k] for k in ("repository", "upstream", "sha", "recipe", "runId", "versionName",
                                   "versionCode", "previousCode")}
    review.update(previousSha="a" * 40, files=[], sensitiveFiles=[], reviewBeforeSigning=True,
                  sourceOfPrevious="archived", ref="refs/heads/staging",
                  compareUrl=f"https://github.com/{info['upstream']}/compare/{'a' * 40}...{info['sha']}")
    if changes and changes.get("unreported"):
        review["files"] = ["apps/mobile/app.json"]
    if changes and changes.get("wrongReview"):
        review["runId"] = 808
    files = {"build-info.json": json.dumps(info).encode(), "unsigned.apk": apk, "review.json": json.dumps(review).encode(),
             "LICENSE": b"license", "NOTICE": b"notice", "tools.json": b"{}"}
    files["SHA256SUMS.txt"] = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                                     for name, data in files.items()).encode()
    if extra:
        files.update(extra)
    if tamper:
        files[tamper] += b" "
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            if symlink and name == "unsigned.apk":
                name = zipfile.ZipInfo(name)
                name.external_attr = 0o120777 << 16
            z.writestr(name, data)
    return info


class OfflineBundles(unittest.TestCase):
    def test_reject_unverified_bundle_without_extracting_paths(self):
        mod = runpy.run_path(str(ROOT / "scripts/sign-mwa-update.py"))
        cert = mod["POLICY"]["certificateSha256"]
        raw = b"fixture data"
        digest = hashlib.sha256(raw).hexdigest()
        cases = [{"changes": {k: v}} for k, v in [
            ("schema", True), ("channel", "stable"), ("repository", "untrusted/fork"),
            ("upstream", "untrusted/source"), ("recipe", "latest"), ("sha", "staging"),
            ("packageId", PACKAGE), ("certificateSha256", "0" * 64), ("versionName", "tag"),
            ("sha256", "0" * 64), ("versionCode", 6), ("previousCode", 3), ("versionCode", 2_100_000_001),
            ("runId", False), ("mwaVerified", 1), ("upgradeVerified", False),
            ("signed", True), ("tools", {"sdk": 36}), ("wrongReview", True),
            ("warnings", None), ("abi", {}), ("permissions", "none"), ("previousCode", 5),
            ("sourceOfPrevious", "unverified"), ("unreported", True),
        ]]
        cases += [{"extra": {"../escape": b"x"}}, {"symlink": True}, {"tamper": "review.json"},
                  {"extra": {"SHA256SUMS.txt": b"bad data"}}]
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            bundle, apk = folder / "verified.zip", folder / "unsigned.apk"
            for fields in cases:
                with self.subTest(fields=fields):
                    bundle_fixture(bundle, raw, cert, **fields)
                    with self.assertRaises(SystemExit):
                        mod["read_bundle"](bundle, apk, digest, hashlib.sha256(bundle.read_bytes()).hexdigest())
                    self.assertFalse(apk.exists())
            bundle_fixture(bundle, raw, cert)
            checksum = hashlib.sha256(bundle.read_bytes()).hexdigest()
            with self.assertRaisesRegex(SystemExit, "Bundle SHA-256"):
                mod["read_bundle"](bundle, apk, digest, None)
            with self.assertRaisesRegex(SystemExit, "Bundle SHA-256"):
                mod["read_bundle"](bundle, apk, digest, "5" * 64)
            with self.assertRaisesRegex(SystemExit, "APK digest differs"):
                mod["read_bundle"](bundle, apk, "0" * 64, checksum)
            mod["read_bundle"](bundle, apk, digest, checksum)
            self.assertEqual(apk.read_bytes(), raw)


class ManifestPolicy(unittest.TestCase):
    def test_mwa_identity_and_discovery(self):
        check = runpy.run_path(str(VERIFY))["check_manifest"]
        badge = (f"application-label:'{TEST_LABEL}'\n"
                 f"launchable-activity: name='{TEST_PACKAGE}.MainActivity'  label=''\n")
        dynamic = f'<uses-permission android:name="{TEST_PACKAGE}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"/>'
        manifest = MANIFEST.replace(PACKAGE, TEST_PACKAGE).replace(
            "<application ", dynamic + "<application ")
        with patch.dict(check.__globals__, sdk=lambda tool, *_: badge if tool == "aapt" else xml):
            xml = manifest
            check(None, "1.5.0", 77, True)
            with self.assertRaisesRegex(ValueError, "display name"):
                check(None, "1.5.0", 77)
            for old, new, reason in [
                (TEST_PACKAGE, PACKAGE, "package"),
                ('<category android:name="android.intent.category.DEFAULT"/>\n        <data', '<data', "secondary MWA"),
                ("android.intent.category.BROWSABLE", "other", "MWA"),
                ("android.intent.action.VIEW", "other", "MWA"),
                ('".MwaActivity" android:exported="true"', '".MwaActivity" android:exported="false"', "MWA"),
                (".MwaActivity", PACKAGE + ".MwaActivity", "MWA"),
                (TEST_PACKAGE + ".DYNAMIC", PACKAGE + ".DYNAMIC", "unapproved"),
                ("</application>", f'<provider android:authorities="{PACKAGE}.provider"/></application>', "provider"),
            ]:
                xml = manifest.replace(old, new)
                with self.subTest(old=old), self.assertRaisesRegex(ValueError, reason):
                    check(None, "1.5.0", 77, True)
            badge = badge.replace(TEST_LABEL, "Salmon Wallet (Unofficial Community Build)").replace(TEST_PACKAGE, PACKAGE)
            xml = MANIFEST.replace("</application>", f'<provider android:authorities="{TEST_PACKAGE}.provider"/></application>')
            with self.assertRaisesRegex(ValueError, "provider"):
                check(None, "1.5.0", 77)

    def test_reject_unsafe_manifest(self):
        check = runpy.run_path(str(VERIFY))["check_manifest"]
        badge = ("application-label:'Salmon Wallet (Unofficial Community Build)'\n"
                 f"launchable-activity: name='{PACKAGE}.MainActivity'  label=''\n")
        for change, reason in [
            (("allowBackup=", 'debuggable="true" android:allowBackup='), "debuggable"),
            (("allowBackup=", 'testOnly="true" android:allowBackup='), "testOnly"),
            (("allowBackup=", 'usesCleartextTraffic="true" android:allowBackup='), "Cleartext"),
            (("value=\"false\"", "value=\"true\""), "OTA"),
            (("solana-wallet", "other"), "MWA"),
            (('versionCode="77"', 'versionCode="76"'), "version"),
            ((PACKAGE, "io.salmonwallet.app"), "package"),
            (("<application ", '<uses-permission-sdk-23 android:name="android.permission.READ_SMS"/><application '),
             "unapproved"),
        ]:
            xml = MANIFEST.replace(*change)
            ET.fromstring(xml)
            with self.subTest(reason=reason), patch.dict(check.__globals__, sdk=lambda tool, *_: badge if tool == "aapt" else xml):
                with self.assertRaisesRegex(ValueError, reason):
                    check(None, "1.5.0", 77)

    def test_missing_secrets_rejected(self):
        result = subprocess.run([SIGN, "in", "out", *IDENTITY, "0" * 64],
                                env={"ANDROID_HOME": str(SDK)}, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"missing keystore", result.stderr)


@unittest.skipUnless((TOOLS / "aapt2").is_file() and PLATFORM.is_file(), "needs Android 37 SDK")
class AndroidTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        res = cls.work / "res/values"
        res.mkdir(parents=True)
        (res / "strings.xml").write_text('<resources><string name="app_name">'
                                         'Salmon Wallet (Unofficial Community Build)</string></resources>')
        (cls.work / "AndroidManifest.xml").write_text(MANIFEST)
        (cls.work / "MainActivity.java").write_text(
            f"package {PACKAGE}; public class MainActivity extends android.app.Activity {{}}")
        for command in [
            [TOOLS / "aapt2", "compile", "--dir", "res", "-o", "compiled.zip"],
            [TOOLS / "aapt2", "link", "-I", PLATFORM, "--manifest", "AndroidManifest.xml",
             "compiled.zip", "-o", "base.apk"],
            ["javac", "--release", "11", "-classpath", PLATFORM, "MainActivity.java"],
            [TOOLS / "d8", "--min-api", "24", "--lib", PLATFORM, "MainActivity.class"],
        ]:
            subprocess.run(command, cwd=cls.work, check=True)

    def fixture(self, js=JS, arm=True, base="base.apk"):
        raw = self.work / "raw.apk"
        raw.write_bytes((self.work / base).read_bytes())
        with zipfile.ZipFile(raw, "a") as z:
            z.write(self.work / "classes.dex", "classes.dex")
            z.writestr("assets/index.android.bundle", js)
            if arm:
                lib = "lib/arm64-v8a/librsjni.so"
                z.write(TOOLS / "renderscript/lib/packaged/arm64-v8a/librsjni.so", lib)
        app = self.work / "aligned.apk"
        subprocess.run([TOOLS / "zipalign", "-f", "-P", "16", "4", raw, app], check=True)
        return app

    def build_mwa_base(self, code, version="1.5.0"):
        (self.work / "res/values/strings.xml").write_text(
            f'<resources><string name="app_name">{TEST_LABEL}</string></resources>')
        manifest = MANIFEST.replace(PACKAGE, TEST_PACKAGE).replace('versionCode="77"', f'versionCode="{code}"')
        manifest = manifest.replace('versionName="1.5.0"', f'versionName="{version}"')
        (self.work / "AndroidManifest.xml").write_text(manifest)
        subprocess.run([TOOLS / "aapt2", "compile", "--dir", "res", "-o", "mwa.zip"],
                       cwd=self.work, check=True)
        subprocess.run([TOOLS / "aapt2", "link", "-I", PLATFORM, "--manifest", "AndroidManifest.xml",
                        "mwa.zip", "-o", "mwa.apk"], cwd=self.work, check=True)

    def test_mwa_release_profile(self):
        self.build_mwa_base(TEST_IDENTITY[2])
        apk = self.fixture("no production config", base="mwa.apk")
        missing = subprocess.run([VERIFY, "mwa-unsigned", apk, *TEST_IDENTITY], capture_output=True)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn(b"missing expected production", missing.stderr)
        for retired in (JS, 'https://api.salmonwallet.io', '/v1/events', 'mobile-release.json'):
            apk = self.fixture(DIRECT_JS + retired, base="mwa.apk")
            bad = subprocess.run([VERIFY, "mwa-unsigned", apk, *TEST_IDENTITY], capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn(b"retired endpoint", bad.stderr)
        apk = self.fixture(DIRECT_JS, base="mwa.apk")
        data = json.loads(subprocess.check_output([VERIFY, "mwa-unsigned", apk, *TEST_IDENTITY]))
        self.assertEqual(data["packageId"], TEST_PACKAGE)
        self.assertTrue(data["warnings"])
        key, signed = self.work / "mwa.p12", self.work / "mwa-signed.apk"
        env = dict(os.environ, TEST_PASSWORD=secrets.token_hex(24))
        options = ["-keystore", key, "-alias", "mwa", "-storepass:env", "TEST_PASSWORD"]
        subprocess.run(["keytool", "-genkeypair", *options, "-keyalg", "RSA", "-keysize", "2048",
                        "-dname", "CN=Disposable MWA fixture", "-validity", "1"],
                       env=env, check=True, capture_output=True)
        pin = hashlib.sha256(subprocess.check_output(["keytool", "-exportcert", *options], env=env)).hexdigest()
        subprocess.run([TOOLS / "apksigner", "sign", "--ks", key, "--ks-pass", "env:TEST_PASSWORD",
                        "--v1-signing-enabled", "false", "--v4-signing-enabled", "false",
                        "--out", signed, apk], env=env, check=True)
        result = json.loads(subprocess.check_output([VERIFY, "mwa-signed", signed, *TEST_IDENTITY, pin]))
        self.assertEqual(result["certificateSha256"], pin)
        self.assertEqual(result["warnings"], data["warnings"])
        for mode, file, identity, cert in [
            ("mwa-signed", signed, TEST_IDENTITY, ["0" * 64]),
            ("mwa-signed", signed, IDENTITY, [pin]),
            ("signed", signed, TEST_IDENTITY, [pin]),
            ("unsigned", apk, TEST_IDENTITY, []),
            ("candidate", apk, TEST_IDENTITY, []),
            ("mwa-unsigned", apk, IDENTITY, []),
        ]:
            with self.subTest(mode=mode):
                self.assertNotEqual(subprocess.run([VERIFY, mode, file, *identity, *cert],
                                                   capture_output=True).returncode, 0)

    def test_mwa_offline_signer(self):
        # Run a clean copy of the recipe with no user credentials or real signing policy.
        recipe = self.work / "recipe"
        (recipe / "scripts").mkdir(parents=True)
        (recipe / "config").mkdir()
        for script in ("sign-mwa-update.py", "verify-apk.py"):
            shutil.copyfile(ROOT / "scripts" / script, recipe / "scripts" / script)
        build = dict(applicationId=TEST_PACKAGE, version=TEST_IDENTITY[1], sha="a" * 40,
                     versionCode=1, upgradeVersionCode=2)
        (recipe / "config/mwa-test.json").write_text(json.dumps(build))
        env = {k: os.environ[k] for k in ("PATH", "JAVA_HOME", "ANDROID_HOME") if k in os.environ}
        env.update(HOME=str(self.work), TMPDIR=str(self.work))
        key, password = self.work / "update.p12", self.work / "password"
        password.write_text(secrets.token_hex(24) + "\n")
        password.chmod(0o600)
        options = ["-keystore", key, "-storetype", "PKCS12", "-alias", "mwatest", "-storepass:file", password]
        subprocess.run(["keytool", "-genkeypair", *options, "-keyalg", "RSA", "-keysize", "2048",
                        "-dname", "CN=Disposable offline fixture", "-validity", "1"],
                       env=env, check=True, capture_output=True)
        key.chmod(0o600)
        pin = hashlib.sha256(subprocess.check_output(["keytool", "-exportcert", *options], env=env)).hexdigest()
        history = self.work / "signed-versions.json"
        output = self.work / "update.apk"

        def sign(code, digest, minimum, error=None, cert=pin, bundle=None, approve=True):
            policy = dict(applicationId=TEST_PACKAGE, certificateSha256=cert, lastSignedCode=minimum)
            (recipe / "config/mwa-signer.json").write_text(json.dumps(policy))
            previous = history.read_bytes() if history.exists() else None
            source = (["--bundle", bundle, "--bundle-sha256", hashlib.sha256(bundle.read_bytes()).hexdigest()]
                      if bundle else ["--input", apk, "--code", str(code)])
            proc = subprocess.run([sys.executable, "-I", recipe / "scripts/sign-mwa-update.py",
                                   "--keystore", key, "--password-file", password, *source,
                                   "--sha256", digest, "--output", output],
                                  cwd=recipe, env=env, capture_output=True, text=True,
                                  input=f"SIGN {code}\n" if approve else "")
            if password.read_text().strip() in proc.stdout + proc.stderr:
                self.fail("offline signing command leaked a test secret")
            self.assertFalse((self.work / ".signing-lock").exists())
            if error:
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(error, proc.stderr)
                self.assertFalse(output.exists())
                self.assertEqual(history.read_bytes() if history.exists() else None, previous)
                return
            self.assertEqual(proc.returncode, 0, proc.stderr)
            row = json.loads(proc.stdout)
            self.assertEqual(row["versionCode"], code)
            self.assertEqual(row["certificateSha256"], pin)
            self.assertEqual(row["unsigned_sha256"], digest)
            self.assertEqual(row["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
            self.assertEqual(row["upstream_sha"], "b" * 40 if bundle else build["sha"])
            output.unlink()
            return row

        self.build_mwa_base(1)
        apk = self.fixture(base="mwa.apk")
        first_digest = hashlib.sha256(apk.read_bytes()).hexdigest()
        sign(1, first_digest, 0, "Wrong signing certificate", cert="0" * 64)
        first = sign(1, first_digest, 0)
        sign(1, first_digest, 1, "next unused versionCode")
        self.build_mwa_base(2)
        apk = self.fixture(base="mwa.apk")
        original = apk.read_bytes()
        second_digest = hashlib.sha256(original).hexdigest()
        sign(2, second_digest, 2, "stale history")
        # Keep the altered APK structurally valid so that the digest check catches the change.
        self.fixture(JS + "// modified", base="mwa.apk")
        sign(2, second_digest, 1, "APK digest differs")
        apk.write_bytes(original)
        second = sign(2, second_digest, 1)
        self.assertEqual(json.loads(history.read_text())["versions"], [first, second])

        # Restore a synthetic c1..c4 history, then skip c5/c6. The static recipe remains pinned at c1.
        self.build_mwa_base(7, "1.6.0")
        apk = self.fixture(DIRECT_JS, base="mwa.apk")
        bundle = self.work / "verified.zip"
        info = bundle_fixture(bundle, apk.read_bytes(), pin)
        sign(7, info["sha256"], 4, "stale history", bundle=bundle)
        ledger = json.loads(history.read_text())
        ledger["versions"].extend([dict(second, versionCode=code) for code in (3, 4)])
        history.write_text(json.dumps(ledger))
        bundle_fixture(bundle, apk.read_bytes(), pin, changes={"versionCode": 8, "previousCode": 7})
        sign(8, info["sha256"], 4, "Failed", bundle=bundle)  # Actual Android manifest must agree.
        bundle_fixture(bundle, apk.read_bytes(), pin, tamper="unsigned.apk")
        sign(7, info["sha256"], 4, "APK digest differs", bundle=bundle)
        bundle_fixture(bundle, apk.read_bytes(), pin, changes={"warnings": ["changed"]})
        sign(7, info["sha256"], 4, "Bundled report does not match", bundle=bundle)
        bundle_fixture(bundle, apk.read_bytes(), pin)
        sign(7, info["sha256"], 4, "Signing cancelled", bundle=bundle, approve=False)
        row = sign(7, info["sha256"], 4, bundle=bundle)
        self.assertEqual((row["versionName"], row["run_id"], row["recipe_sha"], row["tested_from"]),
                         ("1.6.0", 106, info["recipe"], 6))
        self.assertEqual([x["versionCode"] for x in json.loads(history.read_text())["versions"]], [1, 2, 3, 4, 7])
        sign(7, info["sha256"], 4, "Duplicate or downgraded", bundle=bundle)
        bundle_fixture(bundle, apk.read_bytes(), pin, changes={"versionCode": 6, "previousCode": 5})
        sign(6, info["sha256"], 4, "Duplicate or downgraded", bundle=bundle)

    def test_quarantine(self):
        apk = self.fixture(JS + 'const unsafe = "http://127.0.0.1:8081/staging";')
        data = json.loads(subprocess.check_output([VERIFY, "candidate", apk, *IDENTITY]))
        self.assertTrue(data["warnings"])
        self.assertIsNone(data["certificateSha256"])
        strict = subprocess.run([VERIFY, "unsigned", apk, *IDENTITY], capture_output=True)
        self.assertNotEqual(strict.returncode, 0)
        self.assertIn(b"production checks failed", strict.stderr)

    def test_missing_arm(self):
        apk = self.fixture(arm=False)
        result = subprocess.run([VERIFY, "unsigned", apk, *IDENTITY], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"missing arm64", result.stderr)

    def test_isolated_sign_and_verify(self):
        unsigned = self.fixture()
        signed = self.work / "signed.apk"
        password = secrets.token_hex(24)
        env = dict(os.environ, ANDROID_KEYSTORE_PASSWORD=password, ANDROID_KEY_PASSWORD=password,
                   ANDROID_KEY_ALIAS="fixture", RUNNER_TEMP=str(self.work))
        key = self.work / "fixture.p12"
        key_options = ["-keystore", key, "-alias", "fixture", "-storepass:env", "ANDROID_KEYSTORE_PASSWORD"]
        subprocess.run(["keytool", "-genkeypair", *key_options, "-keyalg", "RSA", "-keysize", "2048",
                        "-dname", "CN=Disposable SDK fixture", "-validity", "1"], env=env,
                       check=True, capture_output=True)
        der = subprocess.check_output(["keytool", "-exportcert", *key_options], env=env)
        pin = hashlib.sha256(der).hexdigest()
        env["ANDROID_KEYSTORE_BASE64"] = base64.b64encode(key.read_bytes()).decode()
        for expected in ("0" * 64, pin):
            result = subprocess.run([SIGN, unsigned, signed, *IDENTITY, expected], env=env,
                                    capture_output=True, text=True)
            if password in result.stdout + result.stderr or env["ANDROID_KEYSTORE_BASE64"] in result.stdout + result.stderr:
                self.fail("signing command leaked a test secret")
            self.assertFalse(list(self.work.glob("sign.*")))
            if expected != pin:
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(signed.exists())
                self.assertIn("does not match approved pin", result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["certificateSha256"], pin)
        self.assertEqual(data["sha256"], hashlib.sha256(signed.read_bytes()).hexdigest())
        self.assertEqual(data["abi"], ["arm64-v8a"])
        self.assertEqual(data["warnings"], [])
        for mode, pins in [("signed", ["0" * 64]), ("unsigned", [])]:
            self.assertNotEqual(subprocess.run([VERIFY, mode, signed, *IDENTITY, *pins],
                                               capture_output=True).returncode, 0)
        with zipfile.ZipFile(signed, "a") as z:
            z.writestr("unexpected.txt", b"edited after signing")
        self.assertNotEqual(subprocess.run([VERIFY, "signed", signed, *IDENTITY, pin],
                                           capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
