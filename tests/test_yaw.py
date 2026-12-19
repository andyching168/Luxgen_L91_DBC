"""Yaw rate on both buses (frames from the 2026-12-18 drive, right lock)."""

from pathlib import Path
import unittest

import cantools


class YawTest(unittest.TestCase):
    def test_yaw_rate(self):
        root = Path(__file__).resolve().parents[1]
        can1, can2 = [
            cantools.database.load_file(root / f"luxgen_mpv_can{bus}.dbc", strict=True)
            for bus in (1, 2)
        ]
        # parked: raw 1000 -> 0 deg/s
        self.assertAlmostEqual(can1.decode_message(0x380, bytes.fromhex("800B4003E800C400"))["YAW_RATE"], 0.0)
        self.assertAlmostEqual(can2.decode_message(0x405, bytes.fromhex("0000000B400003E8"))["YAW_RATE"], 0.0)
        # turning: raw 0x040B = 1035 -> +3.5 deg/s on both buses
        self.assertAlmostEqual(can1.decode_message(0x380, bytes.fromhex("0013C0040B00C400"))["YAW_RATE"], 3.5)
        self.assertAlmostEqual(can2.decode_message(0x405, bytes.fromhex("00A50113C000040B"))["YAW_RATE"], 3.5)
