"""Static MWA release policy using synthetic manifests and inert ZIP members."""
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch
import zipfile

if __package__:
    from . import test_apk as apk
else:
    import test_apk as apk


VERIFY = runpy.run_path(str(apk.VERIFY))
PACKAGE = apk.TEST_PACKAGE
MANIFEST = apk.MANIFEST.replace(apk.PACKAGE, PACKAGE)
RECEIVER = ('<receiver android:name="androidx.profileinstaller.ProfileInstallReceiver" '
            'android:exported="true" android:permission="android.permission.DUMP"/>')
PROVIDER = (f'<provider android:name=".Provider" android:authorities="{PACKAGE}.files" '
            'android:exported="false"/>')


class MWADefense(unittest.TestCase):
    def check(self, xml=MANIFEST, component=""):
        check = VERIFY["check_manifest"]
        xml = xml.replace("</application>", component + "</application>")
        badge = (f"application-label:'{apk.TEST_LABEL}'\n"
                 f"launchable-activity: name='{PACKAGE}.MainActivity'  label=''\n")
        with patch.dict(check.__globals__, sdk=lambda tool, *_: badge if tool == "aapt" else xml):
            check(None, "1.5.0", 77, True)

    def test_reviewed_entries(self):
        links = ('<intent-filter><action android:name="android.intent.action.VIEW"/>'
                 '<data android:scheme="salmonwallet"/><data android:scheme="exp+salmon-wallet"/>'
                 '</intent-filter>')
        xml = MANIFEST.replace("</activity>", links + "</activity>", 1).replace(
            'targetSdkVersion="37"', 'targetSdkVersion="36"')
        self.check(xml, RECEIVER + PROVIDER + '<service android:name=".Private" android:exported="false"/>')
        for bad in ("https", "unknown", "solana-wallet"):
            with self.subTest(scheme=bad), self.assertRaisesRegex(ValueError, "scheme"):
                self.check(xml.replace('android:scheme="salmonwallet"', f'android:scheme="{bad}"'))
        with self.assertRaisesRegex(ValueError, "scheme"):
            self.check(xml.replace("</activity>", '<intent-filter><data android:scheme="salmonwallet"/>'
                                   '</intent-filter></activity>').replace(".MwaActivity", PACKAGE + ".MwaActivity"))

    def test_external_components(self):
        for tag in ("activity", "activity-alias", "service", "receiver"):
            for attrs in (' android:exported="true"', '', ' android:exported="@bool/unknown"'):
                with self.subTest(tag=tag, attrs=attrs), self.assertRaisesRegex(ValueError, "export"):
                    self.check(component=f'<{tag} android:name=".Other"{attrs}><intent-filter/></{tag}>')
        with self.assertRaisesRegex(ValueError, "export"):
            self.check(component='<activity-alias android:name=".MainActivity" android:exported="true"/>')
        with self.assertRaisesRegex(ValueError, "provider"):
            self.check(component=PROVIDER.replace("false", "true"))
        with self.assertRaisesRegex(ValueError, "profile receiver"):
            self.check(component=RECEIVER.replace(' android:permission="android.permission.DUMP"', ''))
        with self.assertRaisesRegex(ValueError, "profile receiver"):
            self.check(component=RECEIVER.replace("DUMP", "INTERNET"))

    def test_target_and_permissions(self):
        for target in ("35", "invalid", ""):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "SDK"):
                self.check(MANIFEST.replace('targetSdkVersion="37"', f'targetSdkVersion="{target}"'))
        allowed = (f'<permission android:name="{PACKAGE}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION" '
                   'android:protectionLevel="0x2"/>')
        self.check(MANIFEST.replace("<application ", allowed + "<application "))
        for tag in ('<instrumentation android:name=".Unexpected"/>', allowed.replace("0x2", "normal"),
                    '<uses-permission-sdk-23 android:name="android.permission.REQUEST_INSTALL_PACKAGES"/>'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                self.check(MANIFEST.replace("<application ", tag + "<application "))

    def test_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.apk"

            def check(**extra):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("classes.dex", b"dex\n")
                    z.writestr("AndroidManifest.xml", MANIFEST)
                    z.writestr("resources.arsc", "stub")
                    z.writestr("lib/arm64-v8a/libfixture.so", b"\x7fELF\x02\x01" + bytes(10) + b"\x03\0\xb7\0")
                    z.writestr("assets/index.android.bundle", apk.JS)
                    for name, data in extra.items():
                        z.writestr(name, data)
                VERIFY["check_archive"](path, signed=False, require_production=True)

            check(**{"classes2.dex": b"dex\n", "assets/expo-root.pem":
                     b"-----BEGIN CERTIFICATE-----\nZmFrZQ==\n-----END CERTIFICATE-----\n"})
            for name, data in [
                ("assets/unexpected.apk", b""), ("assets/extra.DEX", b"stub"),
                ("classes3.dex", b"dex\n"), ("classes2.dex", b"stub"),
                ("assets/nested", b"PK\x03\x04"), ("assets/unexpected", b"dex\n"),
                ("assets/script", b"#!"), ("assets/file", b"\x7fELF"),
                ("lib/x86/libdummy.so", b"stub"), ("assets/data.so", b"stub"),
                ("assets/file.JKS", b"stub"), ("assets/update.p12", b"stub"),
                ("assets/expo-root.pem", b"stub"), ("assets/test.txt", b"-----BEGIN " + b"PRIVATE KEY-----"),
            ]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    check(**{name: data})
