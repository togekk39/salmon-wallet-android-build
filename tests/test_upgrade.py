"""Exercise the upgrade policy with simulated UI states only."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch, call

spec = importlib.util.spec_from_file_location("upgrade", "scripts/upgrade-smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


class UpgradePolicy(unittest.TestCase):
    def test_selector_drops_screen_text(self):
        node = ('<node index="1" text="private" resource-id="select-create-button" class="button" '
                f'package="{smoke.PKG}" content-desc="hidden" enabled="true" focusable="true" '
                'focused="false" scrollable="false" password="false" selected="false" bounds="[12,22][30,60]"/>')
        cmd = "cat | " + smoke.SELECTORS.split("|", 1)[1]
        result = subprocess.check_output(["sh", "-c", cmd], text=True,
                                         input=node + node.replace("select-create-button", "unknown"))
        self.assertEqual(result.strip(), "select-create-button true false false 12 22 30 60")

    def simulate(self, channel="pr", created=True, address="same", uid="111", state=smoke.LOCK):
        env = dict(CHANNEL=channel, GITHUB_ACTIONS="true", SMOKE_RUNNER="github-hosted", RUNNER_OS="Linux")
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, env))
            stack.enter_context(patch.object(smoke.time, "sleep"))
            mocks = {name: stack.enter_context(patch.object(smoke, name)) for name in
                     ("installed", "offline", "start", "create", "tap", "wait", "enter", "address", "adb")}
            mocks["installed"].side_effect = [(1, "111"), (2, uid)]
            if not created:
                mocks["create"].side_effect = smoke.Unverified
            mocks["address"].side_effect = ["same", address]
            mocks["wait"].return_value = (state, None)
            mocks["adb"].side_effect = ["", "Success", "", "running"]
            output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            fixture = Path(__file__).resolve()
            smoke.upgrade(fixture, 2)
            self.assertIn(call("install", "-r", str(fixture), timeout=180), mocks["adb"].call_args_list)
            return output.getvalue()

    def test_wallet_unlock_must_preserve_address(self):
        self.assertIn("matching masked address", self.simulate("stable"))
        for change in ({"address": "different"}, {"uid": "222"}, {"state": smoke.CREATE}):
            with self.subTest(change=change), self.assertRaises(SystemExit):
                self.simulate(**change)

    def test_inconclusive_onboarding_still_tests_upgrade_but_blocks_release(self):
        self.assertIn("UNVERIFIED", self.simulate(created=False, state=smoke.CREATE))
        with self.assertRaises(SystemExit):
            self.simulate("stable", created=False, state=smoke.CREATE)
