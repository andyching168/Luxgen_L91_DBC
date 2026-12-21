"""Smart-key requests and lock state, frames from the 2026-12-21 parked tests."""

import unittest
from pathlib import Path

import cantools

ROOT = Path(__file__).resolve().parents[1]


class BodyRequestTest(unittest.TestCase):
    def setUp(self):
        self.can1 = cantools.database.load_file(ROOT / "luxgen_mpv_can1.dbc", strict=True)
        self.can2 = cantools.database.load_file(ROOT / "luxgen_mpv_can2.dbc", strict=True)

    def test_can2_kcu_requests(self):
        cases = {
            "0010000000000000": ("lock", "none"),
            "0060000000000000": ("unlock", "none"),
            "0000040000000000": ("none", "left rear"),
            "0000080000000000": ("none", "right rear"),
            "0000000000000000": ("none", "none"),
        }
        for data, (lock, slide) in cases.items():
            m = self.can2.decode_message(0x415, bytes.fromhex(data))
            self.assertEqual(str(m["LOCK_REQUEST"]), lock, data)
            self.assertEqual(str(m["SLIDE_DOOR_REQUEST"]), slide, data)

    def test_can1_forwarded_request(self):
        cases = {"1030000000000000": "lock", "6030000000000000": "unlock",
                 "0430000000000000": "slide left rear", "0830000000000000": "slide right rear",
                 "0030000000000000": "none"}
        for data, want in cases.items():
            m = self.can1.decode_message(0x430, bytes.fromhex(data))
            self.assertEqual(str(m["KEY_BODY_REQUEST"]), want, data)

    def test_lock_state(self):
        self.assertEqual(str(self.can1.decode_message(0x420, bytes.fromhex("0001133800000000"))["DOOR_LOCKED"]), "locked")
        self.assertEqual(str(self.can1.decode_message(0x420, bytes.fromhex("0000103800000000"))["DOOR_LOCKED"]), "unlocked")
        self.assertEqual(str(self.can2.decode_message(0x425, bytes.fromhex("00040507FF7F0000"))["DOOR_LOCKED"]), "locked")
        self.assertEqual(str(self.can2.decode_message(0x425, bytes.fromhex("00000007FF7F0000"))["DOOR_LOCKED"]), "unlocked")


if __name__ == "__main__":
    unittest.main()
