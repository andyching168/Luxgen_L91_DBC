"""
dual_capture.py - record CAN1 (CANable on SocketCAN, listen-only) and CAN2 (ESP32-S3
SLCAN sniffer, ACK mode) at the same time into two webCAN CSVs that share the host
clock, so the two buses can be correlated in time.

    .venv/bin/python tools/dual_capture.py --duration 120 --label doors

Writes temp-output/trace_<label>_can1.csv and temp-output/trace_<label>_can2.csv.
CAN1: can0 must be 500k + LISTEN-ONLY (reconfigured via pkexec if not).
CAN2: the ESP32 is put in ACK mode ('A1'); it never transmits data.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/cansub-reverse-engineering/scripts"))

import can  # noqa: E402
import serial  # noqa: E402
import capture  # noqa: E402
import common  # noqa: E402
import socketcan_backend  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--label", default="dual")
    ap.add_argument("--iface", default="can0")
    ap.add_argument("--tty", default="/dev/ttyACM0")
    args = ap.parse_args()

    out1 = ROOT / f"temp-output/trace_{args.label}_can1.csv"
    out2 = ROOT / f"temp-output/trace_{args.label}_can2.csv"
    out1.parent.mkdir(parents=True, exist_ok=True)

    # CAN1: CANable, 500k listen-only (no transmit, no ACK)
    bus1 = socketcan_backend.open_bus({"channel": args.iface, "nominal": 500_000},
                                      listen_only=True)
    # CAN2: ESP32 in ACK mode (needed on CAN2, see notes/can2_vs_can1.md)
    s = serial.Serial(args.tty, 115200, timeout=0.3)
    time.sleep(0.2)
    s.write(b"C\rA1\r")
    time.sleep(0.4)
    s.read(64)
    s.close()
    bus2 = common.open_slcan(args.tty, 500_000)

    log1, log2 = can.Logger(str(out1)), can.Logger(str(out2))
    c1, c2 = capture._Counter(), capture._Counter()
    print(f"recording {args.duration:.0f}s: CAN1={args.iface} CAN2={args.tty}", flush=True)
    with can.Notifier([bus1], [capture._DataOnly(log1), c1]), \
         can.Notifier([bus2], [capture._DataOnly(log2), c2]):
        time.sleep(args.duration)
    log1.stop(); log2.stop(); bus1.shutdown(); bus2.shutdown()
    print(f"CAN1: {c1.n} frames, {len(c1.ids)} IDs -> {out1}")
    print(f"CAN2: {c2.n} frames, {len(c2.ids)} IDs -> {out2}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
