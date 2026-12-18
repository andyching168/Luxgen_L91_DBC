"""
socketcan_backend.py - Linux SocketCAN support (CANable / candleLight / gs_usb,
PEAK, Kvaser, slcan ... anything that shows up as `can0`) for the
cansub-reverse-engineering skill.

The original skill only talks to a CSS Electronics CANsub over its REST/WebSocket
API. On SocketCAN the bit-rate and listen-only mode are properties of the kernel
interface (set with `ip link`, needs root) instead of arguments to can.Bus(), so
this module:

  * lists CAN interfaces              -> list_ifaces()
  * reads their config/health         -> iface_info(), status()
  * passively probes the bit-rate     -> probe_bitrate()   (listen-only only)
  * (re)configures the interface      -> ensure_config()   (root via sudo/pkexec)
  * opens a python-can Bus            -> open_bus()

All privileged work goes through socketcan_setup.sh, run with `sudo -n` when a
cached/NOPASSWD sudo is available, otherwise `pkexec` (desktop password dialog).
Nothing here ever transmits on the bus: the vehicle profile requires the
interface to be in LISTEN-ONLY mode and open_bus() refuses otherwise.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import can

SETUP_SCRIPT = Path(__file__).resolve().parent / "socketcan_setup.sh"

# Classical-CAN rates to try, most common automotive first.
PROBE_RATES = [500_000, 250_000, 125_000, 1_000_000, 800_000, 200_000, 100_000,
               83_333, 50_000, 33_333]
DEFAULT_SAMPLE_POINT = 0.875


# ---------------------------------------------------------------------------
# Interface discovery / status (read-only, no root)
# ---------------------------------------------------------------------------

def _ip_json(*args: str) -> list[dict]:
    out = subprocess.run(["ip", "-j", *args], capture_output=True, text=True, check=True)
    return json.loads(out.stdout or "[]")


def list_ifaces() -> list[str]:
    """Names of all SocketCAN interfaces (can*, slcan*, vcan* excluded)."""
    try:
        links = _ip_json("-d", "link", "show")
    except Exception:  # noqa: BLE001
        return []
    return [l["ifname"] for l in links
            if l.get("link_type") == "can"
            and l.get("linkinfo", {}).get("info_kind") == "can"]


def iface_info(name: str) -> dict:
    """Current config of a SocketCAN interface (read-only)."""
    d = _ip_json("-s", "-d", "link", "show", name)[0]
    info = d.get("linkinfo", {}).get("info_data", {})
    xst = d.get("linkinfo", {}).get("info_xstats", {})
    bt = info.get("bittiming", {})
    berr = info.get("berr_counter", {})
    st = d.get("stats64", d.get("stats", {}))
    return {
        "name": name,
        "up": "UP" in d.get("flags", []),
        "bitrate": bt.get("bitrate"),
        "sample_point": float(bt["sample_point"]) if bt.get("sample_point") else None,
        "listen_only": "LISTEN-ONLY" in info.get("ctrlmode", []),
        "fd": "FD" in info.get("ctrlmode", []),
        "fd_supported": "FD" in info.get("ctrlmode_supported", []),
        "state": (info.get("state") or "unknown").lower().replace("-", "_"),
        "driver": info.get("bittiming_const", {}).get("name"),
        "clock": info.get("clock"),
        "rx_packets": st.get("rx", {}).get("packets", 0),
        "rx_errors": st.get("rx", {}).get("errors", 0),
        "tx_errors": st.get("tx", {}).get("errors", 0),
        "rx_error_count": berr.get("rx", 0),
        "tx_error_count": berr.get("tx", 0),
        "bus_error_count": xst.get("bus_error", 0),
    }


def status(name: str, window_s: float = 1.0) -> dict:
    """Health dict in the same shape as common.device_status() (CANsub REST),
    so common.summarize_health() works unchanged. frame_rate is measured from
    the kernel RX counter over `window_s`."""
    try:
        a = iface_info(name)
        if not a["up"]:
            return {"ok": True, "state": "stopped", "frame_rate": 0, "bus_load": None,
                    "rx_error_count": a["rx_error_count"],
                    "tx_error_count": a["tx_error_count"], "bus_error_count": 0}
        time.sleep(window_s)
        b = iface_info(name)
        return {
            "ok": True,
            "state": b["state"],
            "frame_rate": round((b["rx_packets"] - a["rx_packets"]) / window_s, 1),
            "bus_load": None,
            "rx_error_count": b["rx_error_count"],
            "tx_error_count": b["tx_error_count"],
            # errors that occurred DURING the window (counter is cumulative)
            "bus_error_count": b["bus_error_count"] - a["bus_error_count"],
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Privileged reconfiguration
# ---------------------------------------------------------------------------

def _run_privileged(args: list[str], timeout: float = 300) -> subprocess.CompletedProcess:
    """Run socketcan_setup.sh as root: `sudo -n` first, then `pkexec`."""
    script = ["bash", str(SETUP_SCRIPT), *args]
    if shutil.which("sudo"):
        r = subprocess.run(["sudo", "-n", *script], capture_output=True, text=True,
                           env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
                           timeout=timeout)
        needs_password = "password" in (r.stderr or "").lower()
        if r.returncode == 0 or not needs_password:
            return r
    if shutil.which("pkexec"):
        print("  (asking for your password via pkexec to reconfigure the CAN interface)",
              file=sys.stderr)
        return subprocess.run(["pkexec", *script], capture_output=True, text=True,
                              timeout=timeout)
    raise RuntimeError(
        "root is needed to change the CAN interface, and neither passwordless sudo nor "
        f"pkexec is available. Run manually:\n  sudo bash {SETUP_SCRIPT} {' '.join(args)}")


def _manual_hint(args: list[str]) -> str:
    return f"sudo bash '{SETUP_SCRIPT}' {' '.join(args)}"


def ensure_config(name: str, bitrate: int, listen_only: bool,
                  sample_point: float = DEFAULT_SAMPLE_POINT) -> dict:
    """Make sure `name` is UP at `bitrate` with the requested listen-only mode.
    No-op (no root) when it already is."""
    cur = iface_info(name)
    if cur["up"] and cur["bitrate"] == bitrate and cur["listen_only"] == listen_only:
        return cur
    args = ["set", name, str(bitrate), "listen" if listen_only else "normal",
            f"{sample_point:.3f}"]
    print(f"  reconfiguring {name}: bitrate={bitrate} "
          f"listen-only={'on' if listen_only else 'off'} ...", file=sys.stderr)
    r = _run_privileged(args)
    if r.returncode != 0:
        raise RuntimeError(f"could not configure {name} (exit {r.returncode}): "
                           f"{(r.stderr or r.stdout).strip()}\n"
                           f"Run it yourself instead:\n  {_manual_hint(args)}")
    return iface_info(name)


# ---------------------------------------------------------------------------
# Bit-rate probing (passive, listen-only)
# ---------------------------------------------------------------------------

def _frames_now(name: str, timeout_s: float) -> bool:
    """True if a DATA frame arrives within timeout_s at the current config (no root)."""
    with can.Bus(interface="socketcan", channel=name, receive_own_messages=False) as bus:
        deadline = time.time() + timeout_s
        while (rem := deadline - time.time()) > 0:
            msg = bus.recv(timeout=rem)
            if msg is not None and not msg.is_error_frame:
                return True
    return False


def probe_bitrate(name: str, timeout_s: float = 1.0, rates: list[int] | None = None,
                  sample_point: float = DEFAULT_SAMPLE_POINT) -> int | None:
    """Find the bus bit-rate, staying listen-only throughout.

    1. If the interface is already UP + listen-only and frames arrive -> keep it
       (no root needed).
    2. Otherwise loop the candidate rates inside socketcan_setup.sh (one root
       prompt). On success the interface is left UP, listen-only, at that rate.
    """
    cur = iface_info(name)
    if cur["up"] and cur["listen_only"] and cur["bitrate"]:
        print(f"  current {name} config {cur['bitrate']} bps (listen-only): listening ...",
              file=sys.stderr)
        if _frames_now(name, max(timeout_s, 1.5)):
            print(f"  -> valid frames at {cur['bitrate']} bps", file=sys.stderr)
            return cur["bitrate"]
        print("  -> no frames; probing other rates", file=sys.stderr)
    rates = rates or PROBE_RATES
    args = ["probe", name, " ".join(str(r) for r in rates), f"{timeout_s:g}",
            f"{sample_point:.3f}"]
    r = _run_privileged(args, timeout=60 + timeout_s * len(rates) * 2)
    for line in (r.stdout or "").splitlines():
        if line.startswith("PROBE "):
            _, rate, outcome = line.split()
            print(f"  {int(rate):>8} bps -> {outcome}", file=sys.stderr)
        if line.startswith("FOUND "):
            return int(line.split()[1])
    if r.returncode not in (0, 3):
        raise RuntimeError(f"probe failed (exit {r.returncode}): {(r.stderr or '').strip()}\n"
                           f"Run it yourself instead:\n  {_manual_hint(args)}")
    return None


# ---------------------------------------------------------------------------
# Open the bus for capture
# ---------------------------------------------------------------------------

def open_bus(cfg: dict, listen_only: bool, can_filters=None) -> can.BusABC:
    """Configure (if needed) and open a SocketCAN bus for capture.

    Safety: in listen-only (vehicle) mode the interface MUST end up in
    LISTEN-ONLY; otherwise this raises rather than silently ACKing on a car.
    """
    name = cfg["channel"]
    info = ensure_config(name, int(cfg["nominal"]), listen_only,
                         cfg.get("sample_point_socketcan", DEFAULT_SAMPLE_POINT))
    if listen_only and not info["listen_only"]:
        raise RuntimeError(f"{name} is not in LISTEN-ONLY mode; refusing to capture "
                           "with the vehicle (silent) profile.")
    return can.Bus(interface="socketcan", channel=name, can_filters=can_filters,
                   receive_own_messages=False)


if __name__ == "__main__":
    for n in list_ifaces():
        print(json.dumps(iface_info(n), indent=2))
        print(json.dumps(status(n), indent=2))
