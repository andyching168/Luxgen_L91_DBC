"""
detect_bus.py - discover a CANsub, resolve the bit-rate, pick a mode, health-check.

Run this FIRST. It (1) discovers the CAN adapter - a SocketCAN interface (CANable /
candleLight / gs_usb, PEAK, ... -> can0) or a CANsub via mDNS - (2) passively
probes bit-rates (listen_only + error frames) to find the active one, (3) records
the silent/ACK PROFILE for this session, and (4) reads the device bus status to
sanity-check that the bus is healthy before you start. Writes everything to
temp-output/bus.json for the other scripts.

PROFILE (--profile) sets whether the CANsub stays silent or acknowledges frames:
  * vehicle (default) -> listen_only/SILENT. Use for an existing multi-node bus
    (car / truck / bike / machine): other ECUs provide the ACK, and we never
    disturb the bus. Safe default when unsure.
  * bench -> normal/ACK. Use for a desk test of a SINGLE node (one ECU / sensor
    module): with no other node to ACK, the CANsub must ACK or the lone node hits
    ACK errors and gets stuck retransmitting.
Bit-rate probing is always listen_only regardless (you can't ACK while cycling
candidate rates); the profile only affects later capture connections.

SOCKETCAN (CANable etc.): bit-rate and listen-only are kernel interface settings,
so changing them needs root. socketcan_setup.sh is run ONCE via sudo/pkexec (one
password prompt) and loops all candidate rates itself, listen-only. If can0 is
already up + listen-only and frames arrive, no root is needed at all.
Classical CAN only (gs_usb CANable firmware has no FD).

Examples:
    python detect_bus.py --profile vehicle        # auto: can0 if present, else CANsub
    python detect_bus.py --interface socketcan --iface can0 --bitrate 500000
    python detect_bus.py --profile vehicle        # car/truck (silent)
    python detect_bus.py --profile bench          # single ECU/sensor on a desk
    python detect_bus.py --device usb --channel 1 --profile bench
    python detect_bus.py --bitrate 1000000 --profile vehicle   # skip probing
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import common
import socketcan_backend


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interface", choices=["auto", "socketcan", "slcan", "cansub"], default="auto",
                    help="adapter backend (auto: SocketCAN can* if present, else CANsub)")
    ap.add_argument("--tty", default="/dev/ttyACM0",
                    help="SLCAN serial port (ESP32-S3 CAN2 sniffer), default /dev/ttyACM0")
    ap.add_argument("--iface", help="SocketCAN interface name (default: first CAN iface)")
    ap.add_argument("--device", help="CANsub: device-id / 'usb' / 'eth' substring filter")
    ap.add_argument("--channel", type=int, help="CAN channel index (1-based)")
    ap.add_argument("--bitrate", type=int, help="skip probing, use this nominal rate")
    ap.add_argument("--data-bitrate", type=int,
                    help="FD data rate (with --bitrate; default = nominal)")
    ap.add_argument("--sample-point", type=float, default=80.0)
    ap.add_argument("--profile", choices=["vehicle", "bench"], default="vehicle",
                    help="vehicle=silent/listen_only (active multi-node bus, "
                         "default/safe); bench=normal/ACK (single ECU/sensor desk test)")
    ap.add_argument("--timeout", type=float, default=common.AUTO_DETECT_TIMEOUT_S,
                    help="listen window per attempt (s)")
    ap.add_argument("--out", default="temp-output/bus.json")
    args = ap.parse_args()

    backend = args.interface
    if backend == "auto":
        backend = ("socketcan" if (args.iface or socketcan_backend.list_ifaces())
                   and not args.device else "cansub")

    if backend == "slcan":
        config = {"interface": "slcan", "channel": args.tty}
        print(f"SLCAN adapter on {args.tty} (receive-only, listen-only)", file=sys.stderr)
        if args.profile != "vehicle":
            print("ERROR: the SLCAN sniffer is receive-only; use --profile vehicle.",
                  file=sys.stderr)
            return 1
        if args.bitrate:
            rate = args.bitrate
        else:
            print("Auto-detecting bit-rate over SLCAN (listen-only) ...", file=sys.stderr)
            rate = common.probe_slcan(args.tty)
            if rate is None:
                print("ERROR: no frames at any bit-rate.", file=sys.stderr)
                return 1
        attempt = {"nominal": rate, "data": rate, "sample_point": 87.5}
    elif backend == "socketcan":
        ifaces = socketcan_backend.list_ifaces()
        name = args.iface or (ifaces[0] if ifaces else None)
        if not name or name not in ifaces:
            print(f"ERROR: SocketCAN interface {name or '(none)'} not found "
                  f"(have: {ifaces or 'none'}). Is the adapter plugged in?", file=sys.stderr)
            return 1
        info = socketcan_backend.iface_info(name)
        print(f"Found SocketCAN interface: {name} (driver {info['driver']}, "
              f"currently {info['bitrate']} bps, "
              f"listen-only={'on' if info['listen_only'] else 'off'})", file=sys.stderr)
        config = {"interface": "socketcan", "channel": name}
        try:
            if args.bitrate:
                rate = args.bitrate
                print(f"Using provided bit-rate: {rate}", file=sys.stderr)
            else:
                print("Auto-detecting bit-rate (passive, listen-only, classical CAN) ...",
                      file=sys.stderr)
                rate = socketcan_backend.probe_bitrate(name, timeout_s=args.timeout)
                if rate is None:
                    print("ERROR: no valid frames at any bit-rate. Is the ignition on / "
                          "the bus active? Re-run, or pass --bitrate.", file=sys.stderr)
                    return 1
                print(f"Detected: nominal={rate}", file=sys.stderr)
            socketcan_backend.ensure_config(name, rate, args.profile == "vehicle")
        except RuntimeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        attempt = {"nominal": rate, "data": rate, "sample_point": 87.5}
    else:
        print("Discovering CANsub via mDNS ...", file=sys.stderr)
        try:
            config = common.pick_config(args.device, args.channel)
        except RuntimeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"Found channel: {config['channel']}", file=sys.stderr)

        if args.bitrate:
            attempt = {"nominal": args.bitrate,
                       "data": args.data_bitrate or args.bitrate,
                       "sample_point": args.sample_point}
            print(f"Using provided timing: {attempt}", file=sys.stderr)
        else:
            print("Auto-detecting bit-rate (passive, listen_only; classical + FD) ...",
                  file=sys.stderr)
            attempt, _ = common.probe_bitrate(config, timeout_s=args.timeout)
            if attempt is None:
                print("ERROR: no valid frames at any bit-rate. Is the bus active? "
                      "Re-run, or pass --bitrate explicitly.", file=sys.stderr)
                return 1
            fd = " (CAN FD)" if attempt["data"] != attempt["nominal"] else ""
            print(f"Detected: nominal={attempt['nominal']} data={attempt['data']} "
                  f"sample_point={attempt['sample_point']}{fd}", file=sys.stderr)

    listen_only = args.profile == "vehicle"
    mode = "silent/listen_only" if listen_only else "normal/ACK"
    print(f"Profile: {args.profile} -> capture mode {mode}", file=sys.stderr)

    # Bus health check (read-only REST; warn loudly, never block).
    print("Checking bus status ...", file=sys.stderr)
    status = common.bus_status(config)
    if status.get("ok"):
        print(f"  state={status.get('state')} frame_rate={status.get('frame_rate')} "
              f"bus_load={status.get('bus_load')}% rx_err={status.get('rx_error_count')} "
              f"tx_err={status.get('tx_error_count')} bus_err={status.get('bus_error_count')}",
              file=sys.stderr)
    healthy, warns = common.summarize_health(status, profile=args.profile)
    if healthy:
        print("  bus looks healthy.", file=sys.stderr)
    else:
        for w in warns:
            print(f"  [!] {w}", file=sys.stderr)
        print("  (continuing - this is a warning, not a stop)", file=sys.stderr)

    out = {
        "interface": config["interface"],
        "channel": config["channel"],
        "nominal": attempt["nominal"],
        "data": attempt["data"],
        "sample_point": attempt["sample_point"],
        "profile": args.profile,
        "listen_only": listen_only,
        # back-compat aliases
        "bitrate": attempt["nominal"],
        "data_bitrate": attempt["data"],
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nWrote {out_path}:")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
