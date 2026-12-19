"""Climate frames from the 2026-12-19 step-by-step test."""

from pathlib import Path
import unittest

import cantools


class HvacTest(unittest.TestCase):
    def test_baseline_state(self):
        root = Path(__file__).resolve().parents[1]
        can1, can2 = [
            cantools.database.load_file(root / f"luxgen_mpv_can{bus}.dbc", strict=True)
            for bus in (1, 2)
        ]
        temps = can1.decode_message(0x460, bytes.fromhex("B88C648036003444"))
        self.assertEqual((temps["HVAC_FRONT_SET_TEMP"], temps["HVAC_REAR_SET_TEMP"], temps["OUTSIDE_TEMP"]), (24, 22, 28))
        ctrl = can1.decode_message(0x520, bytes.fromhex("5988031200180200"))
        self.assertEqual((ctrl["HVAC_AUTO"], ctrl["HVAC_AC"], str(ctrl["HVAC_MODE"])), (1, 1, "face+feet"))
        body = can2.decode_message(0x425, bytes.fromhex("4000005211360000"))
        self.assertEqual((body["HVAC_FAN_SPEED"], str(body["HVAC_INTAKE"]), body["HVAC_FRONT_SET_TEMP"]), (1, "recirculation", 24))
        defrost = can2.decode_message(0x425, bytes.fromhex("4000005541380000"))
        self.assertEqual((str(defrost["HVAC_MODE"]), str(defrost["HVAC_INTAKE"]), defrost["HVAC_FRONT_SET_TEMP"]), ("defrost", "fresh", 26))
