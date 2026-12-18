"""Regression checks using frames from the 2026-12-18 drive."""

import unittest
from pathlib import Path

import cantools


class Can1Test(unittest.TestCase):
    def test_drive_in_second(self):
        db = cantools.database.load_file(
            Path(__file__).resolve().parents[1] / "luxgen_mpv_can1.dbc", strict=True
        )
        engine = db.decode_message(0x316, bytes.fromhex("4154279A54471E9C"))
        transmission = db.decode_message(0x340, bytes.fromhex("028502FF6D004255"))
        speed = db.decode_message(0x360, bytes.fromhex("0A20A20A10200035"))
        self.assertEqual(engine["ENGINE_RPM"], 1267.25)
        self.assertNotIn("ENGINE_RPM", transmission)
        self.assertEqual(str(transmission["GEAR_LEVER"]), "D")
        self.assertEqual(transmission["TRANS_GEAR"], 2)
        self.assertEqual(speed["VEHICLE_SPEED"], 20.25)
