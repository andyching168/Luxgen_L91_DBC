"""
drive_record.py - record the dashboard webcam + CAN1 + CAN2 together, all on the host
clock, for reverse engineering against what the cluster shows (speed, indicators...).

    .venv/bin/python tools/drive_record.py --duration 300 --label speed

Writes into temp-output/:
  trace_<label>_can1.csv / trace_<label>_can2.csv   (webCAN CSV, epoch timestamps)
  video_<label>.mkv    MJPEG copied straight from the camera (no re-encode, low CPU).
                       Frame PTS = Unix epoch seconds (wall clock), same clock as the CSVs.
The camera is mounted rotated: view with transpose=2 (90 deg counter-clockwise).
Stop early with Ctrl-C or by creating temp-output/STOP.
"""
from __future__ import annotations

import argparse
import signal
import subprocess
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


def find_camera(name: str) -> str:
    for d in sorted(Path("/sys/class/video4linux").glob("video*")):
        if name.lower() in (d / "name").read_text().lower():
            # first node of the device is the capture node
            return f"/dev/{d.name}"
    raise SystemExit(f"camera '{name}' not found")


def find_esp32() -> str:
    for d in sorted(Path("/dev").glob("ttyACM*")):
        return str(d)
    raise SystemExit("ESP32 (ttyACM*) not found")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--label", default="drive")
    ap.add_argument("--iface", default="can0")
    ap.add_argument("--tty", default=None)
    ap.add_argument("--camera", default="rmoncam")
    ap.add_argument("--no-video", action="store_true")
    args = ap.parse_args()

    out = ROOT / "temp-output"
    out.mkdir(exist_ok=True)
    stop_file = out / "STOP"
    stop_file.unlink(missing_ok=True)
    out1, out2 = out / f"trace_{args.label}_can1.csv", out / f"trace_{args.label}_can2.csv"
    vid = out / f"video_{args.label}.mkv"
    tty = args.tty or find_esp32()

    bus1 = socketcan_backend.open_bus({"channel": args.iface, "nominal": 500_000},
                                      listen_only=True)
    s = serial.Serial(tty, 115200, timeout=0.3)
    time.sleep(0.2)
    s.write(b"C\rA1\r")
    time.sleep(0.4)
    s.read(64)
    s.close()
    bus2 = common.open_slcan(tty, 500_000)

    ff = None
    if not args.no_video:
        cam = find_camera(args.camera)
        ff = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
             "-f", "v4l2", "-input_format", "mjpeg", "-video_size", "1280x720",
             "-framerate", "30", "-use_wallclock_as_timestamps", "1", "-i", cam,
             "-c", "copy", "-copyts", "-y", str(vid)],
            stdin=subprocess.DEVNULL)

    log1, log2 = can.Logger(str(out1)), can.Logger(str(out2))
    c1, c2 = capture._Counter(), capture._Counter()
    stopping = False

    def _stop(*_):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    t0 = time.time()
    print(f"recording up to {args.duration:.0f}s: CAN1={args.iface} CAN2={tty} "
          f"video={'off' if ff is None else vid.name}", flush=True)
    with can.Notifier([bus1], [capture._DataOnly(log1), c1]), \
         can.Notifier([bus2], [capture._DataOnly(log2), c2]):
        while not stopping and time.time() - t0 < args.duration and not stop_file.exists():
            time.sleep(0.2)
            if ff is not None and ff.poll() is not None:
                print("ffmpeg exited early!", flush=True)
                ff = None
    log1.stop(); log2.stop(); bus1.shutdown(); bus2.shutdown()
    if ff is not None:
        ff.send_signal(signal.SIGINT)   # lets ffmpeg finalize the mkv
        try:
            ff.wait(10)
        except subprocess.TimeoutExpired:
            ff.kill()
    stop_file.unlink(missing_ok=True)
    print(f"done after {time.time() - t0:.0f}s")
    print(f"CAN1: {c1.n} frames, {len(c1.ids)} IDs -> {out1}")
    print(f"CAN2: {c2.n} frames, {len(c2.ids)} IDs -> {out2}")
    if not args.no_video:
        print(f"video -> {vid}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
