"""
sonar_record.py - log the parking-sensor CLK/DATA edges from the esp32_sonar_probe board.

    .venv/bin/python tools/sonar_record.py --label sonar1 [--tty /dev/ttyUSB0] [--duration 600]

Writes temp-output/sonar_<label>.csv with one row per line from the probe:
    host_epoch;line
where line is "<t_us>,<clk><data>" (an edge) or "# ..." (status, about once a second).
Marks go in temp-output/sonar_<label>_marks.txt ("MARK <name> <epoch>"), written separately.
Stop with Ctrl-C or by creating temp-output/STOP.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import serial

ROOT = Path(__file__).resolve().parent.parent


def find_tty() -> str:
    for pat in ("ttyUSB*", "ttyACM*"):
        for d in sorted(Path("/dev").glob(pat)):
            return str(d)
    raise SystemExit("probe serial port not found (pass --tty)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="sonar")
    ap.add_argument("--tty", default=None)
    ap.add_argument("--duration", type=float, default=1200)
    args = ap.parse_args()

    out = ROOT / "temp-output"
    out.mkdir(exist_ok=True)
    stop = out / "STOP"
    stop.unlink(missing_ok=True)
    tty = args.tty or find_tty()
    path = out / f"sonar_{args.label}.csv"

    port = serial.Serial(tty, 921600, timeout=0.2)
    end = time.time() + args.duration
    n = 0
    with path.open("w") as f:
        f.write("host_epoch;line\n")
        print(f"recording {tty} -> {path}", flush=True)
        buf = b""
        while time.time() < end and not stop.exists():
            buf += port.read(4096)
            *lines, buf = buf.split(b"\n")
            now = time.time()
            for raw in lines:
                s = raw.decode(errors="replace").strip()
                if not s:
                    continue
                f.write(f"{now:.6f};{s}\n")
                if s.startswith("#"):
                    print(s, flush=True)
                else:
                    n += 1
            f.flush()
    print(f"done: {n} edges -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
