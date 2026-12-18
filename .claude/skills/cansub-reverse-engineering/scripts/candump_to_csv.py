"""
candump_to_csv.py - convert SocketCAN logs to the webCAN CSV the skill reads.

Accepts anything python-can can read by extension: candump -l logs (.log),
Vector .asc / .blf, .trc, ... Output is the 12-column ';'-separated webCAN CSV
that common.load_trace() expects.

Examples:
    candump -l can0                      # writes candump-<date>.log
    python candump_to_csv.py candump-2026-12-17_201500.log
    python candump_to_csv.py drive.log --out temp-output/trace_drive.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import can
import common  # noqa: F401  (registers the webCAN .csv writer)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log", help="input log (candump -l .log, .asc, .blf, .trc ...)")
    ap.add_argument("--out", help="output CSV (default: <log stem>.csv next to it)")
    args = ap.parse_args()

    src = Path(args.log)
    out = Path(args.out) if args.out else src.with_suffix(".csv")
    if out.resolve() == src.resolve():
        print("ERROR: output would overwrite the input", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)

    n = skipped = 0
    with can.LogReader(str(src)) as reader, can.Logger(str(out)) as writer:
        for msg in reader:
            if msg.is_error_frame:
                skipped += 1
                continue
            msg.channel = 1
            msg.is_rx = True
            writer.on_message_received(msg)
            n += 1
    print(f"Wrote {n} frames ({skipped} error frames skipped) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
