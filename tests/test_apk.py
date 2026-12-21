"""Exercise real Android Build Tools on a disposable, non-wallet APK."""
import base64
import hashlib
import json
import os
import runpy
import secrets
import subprocess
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

    def test_mwa_release_profile(self):
        (self.work / "res/values/strings.xml").write_text(
            f'<resources><string name="app_name">{TEST_LABEL}</string></resources>')
        (self.work / "AndroidManifest.xml").write_text(MANIFEST.replace(PACKAGE, TEST_PACKAGE))
        subprocess.run([TOOLS / "aapt2", "compile", "--dir", "res", "-o", "mwa.zip"],
                       cwd=self.work, check=True)
        subprocess.run([TOOLS / "aapt2", "link", "-I", PLATFORM, "--manifest", "AndroidManifest.xml",
                        "mwa.zip", "-o", "mwa.apk"], cwd=self.work, check=True)
        apk = self.fixture("no production config", base="mwa.apk")
        missing = subprocess.run([VERIFY, "mwa-unsigned", apk, *TEST_IDENTITY], capture_output=True)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn(b"missing expected production", missing.stderr)
        apk = self.fixture(JS + '"https://api.devnet.solana.com";', base="mwa.apk")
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
