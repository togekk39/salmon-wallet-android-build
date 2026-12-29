"""Check launch ordering without a device or any wallet credentials."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import call, patch


class NetworkLaunch(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).parent / "network/android.py"
        spec = importlib.util.spec_from_file_location("network_android", path)
        self.driver = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, RPC_PORT="18898", RPC_SUMMARY="unused"):
            spec.loader.exec_module(self.driver)

    def test_after_association_requires_disposable_emulator(self):
        d = self.driver
        with patch.dict(os.environ, {}, clear=True), patch.object(d, "adb") as adb:
            with self.assertRaisesRegex(SystemExit, "hosted test job"):
                d.cold_unlock(None, after_mwa=True)
            adb.assert_not_called()

    def test_returns_to_launcher_and_checks_retained_lock_before_entry(self):
        d = self.driver
        with patch.object(d.m, "require_test_avd"), patch.object(d, "adb", return_value="Status: ok") as adb, \
             patch.object(d, "wait", return_value={d.m.smoke.CREATE: True}), patch.object(d.m, "enter") as enter:
            with self.assertRaisesRegex(SystemExit, "retained wallet lock"):
                d.cold_unlock(None, after_mwa=True)
            enter.assert_not_called()
            self.assertEqual(adb.call_args_list[-2], call("shell", "input keyevent KEYCODE_HOME"))
            self.assertIn("android.intent.category.LAUNCHER", adb.call_args.args[1])

    def test_wrong_activity_cannot_receive_input(self):
        d = self.driver
        with patch.object(d, "adb", return_value="Status: ok"), patch.object(d.m, "enter") as enter, \
             patch.object(d, "wait", return_value={d.m.smoke.LOCK: True}), \
             patch.object(d.m, "foreground", side_effect=SystemExit("wrong activity")):
            with self.assertRaisesRegex(SystemExit, "wrong activity"):
                d.cold_unlock(None)
            enter.assert_not_called()
