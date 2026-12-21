"""The phone reads a strictly adjacent previousCode and rejects reused codes."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import mwa_track


class Migration(unittest.TestCase):
    def test_no_upstream_change(self):
        self.assertEqual(mwa_track.next_code(6, False), 7)
        self.assertEqual(mwa_track.next_code(6, False), 7)  # failed runs reserve nothing
        self.assertEqual(mwa_track.next_code(7, False), 8)
        self.assertIsNone(mwa_track.next_code(8, False))
        self.assertEqual(mwa_track.next_code(8, False, True), 9)

    def test_upstream_change(self):
        for version in (5, 6, 7, 8, 100, mwa_track.MAX_CODE - 1):
            self.assertEqual(mwa_track.next_code(version, True), version + 1)

    def test_invalid_counts(self):
        for version in (3, 0, True, "6", -1, None, mwa_track.MAX_CODE, mwa_track.MAX_CODE + 1):
            with self.assertRaises((ValueError, SystemExit, RuntimeError)):
                mwa_track.next_code(version, True)
