"""Exercise the disposable MWA onboarding driver with IDs only."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import call, patch


spec = importlib.util.spec_from_file_location("mwa", Path(__file__).with_name("mwa-session.py"))
mwa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mwa)


class Onboarding(unittest.TestCase):
    def test_requires_disposable_runner_before_reset(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(mwa, "adb") as adb:
            with self.assertRaises(SystemExit):
                mwa.check_phrase_lengths()
            adb.assert_not_called()

    def test_previous_version_warning_with_no_choices(self):
        with patch.object(mwa, "wait", return_value={mwa.START: True}), patch.object(mwa, "tap") as tap:
            mwa.read_warning()
            tap.assert_called_once_with(mwa.START, launcher=False)

    def test_warning_scroll_after_back(self):
        views = [{mwa.START: True, "seed-warning-body": (50, 100, 90, False)},
                 {mwa.START: True, "seed-length-12": True}]
        with patch.object(mwa, "wait", side_effect=views), patch.object(mwa, "adb") as adb, \
                patch.object(mwa, "tap") as tap:
            mwa.read_warning(launcher=True, choice="seed-length-12")
            adb.assert_called_once_with("shell", "input swipe 50 130 50 70 450")
            self.assertEqual(tap.call_args_list, [call("seed-length-12", launcher=True),
                                                 call(mwa.START, launcher=True)])

    def simulate(self, lengths):
        views = [{mwa.smoke.CREATE: True}]
        for length in lengths:
            views.extend([{mwa.START: True, "seed-length-12": True, "seed-length-24": True},
                          {f"create-seed-{length}-words": True}])
        with patch.object(mwa, "require_test_avd"), patch.object(mwa, "offline"), \
                patch.object(mwa.smoke, "start"), patch.object(mwa.time, "sleep"), \
                patch.object(mwa, "adb", side_effect=["0", "Success", "", "", "", ""]) as adb, \
                patch.object(mwa, "tap") as tap, patch.object(mwa, "wait", side_effect=views) as wait:
            mwa.check_phrase_lengths()
            self.assertTrue(all(c.kwargs.get("launcher") for c in wait.call_args_list))
            self.assertEqual(adb.call_args_list.count(call("shell", "input keyevent BACK")), 3)
            self.assertEqual(tap.call_args_list, [call(name, launcher=True) for name in (
                mwa.smoke.CREATE, mwa.START, "seed-length-12", mwa.START, "seed-length-24", mwa.START)])

    def test_candidate_opens_default_then_explicit_lengths(self):
        self.simulate([24, 12, 24])

    def test_wrong_grid_blocks_the_candidate(self):
        for lengths in ([12], [24, 24], [24, 12, 12]):
            with self.subTest(lengths=lengths), self.assertRaisesRegex(SystemExit, "phrase length"):
                self.simulate(lengths)

    def test_probe_ignores_unlisted_nodes(self):
        with patch.object(mwa, "launcher_controls", return_value=[
            "seed-word-cell-1 false false 12 12 120 120", "other false false 1 1 2 2",
            "create-seed-24-words false false 12 12 120 120"
        ]):
            self.assertEqual(set(mwa.screen(launcher=True)), {"create-seed-24-words"})
