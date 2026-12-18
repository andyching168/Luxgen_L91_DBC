"""Steering frames from the parking maneuver and initial parked captures."""

from pathlib import Path
import unittest

import cantools


class SteeringTest(unittest.TestCase):
    def test_steering_on_both_buses(self):
        root = Path(__file__).resolve().parents[1]
        can1, can2 = [
            cantools.database.load_file(root / f"luxgen_mpv_can{bus}.dbc", strict=True)
            for bus in (1, 2)
        ]
        for frame1, frame2, angle, gear in [
            ("800B4003E800C400", "0000000B400003E8", 0, "P"),
            ("0013C0040600C400", "00A50113C000040B", 544, "D"),
            ("0002D0041000C400", "00970102D000040B", -540, "R"),
        ]:
            with self.subTest(angle=angle):
                body = can1.decode_message(0x380, bytes.fromhex(frame1))
                radio = can2.decode_message(0x405, bytes.fromhex(frame2))
                self.assertEqual(body["STEERING_ANGLE"], angle)
                self.assertEqual(radio["STEERING_ANGLE"], angle)
                self.assertEqual(str(radio["GEAR"]), gear)
