#!/usr/bin/env bash
# socketcan_setup.sh - the ONLY privileged step of the SocketCAN backend
# (CANable / candleLight / any gs_usb, slcan-attached or native SocketCAN adapter).
#
# Changing a SocketCAN interface's bit-rate or listen-only mode needs root, so
# socketcan_backend.py runs this script through `sudo -n` or `pkexec` (one
# password prompt). Bit-rate probing loops INSIDE this script so the user is
# asked once, not once per candidate rate. Every argument is strictly validated.
#
# Usage:
#   socketcan_setup.sh set   <iface> <bitrate> <listen|normal> [sample_point]
#   socketcan_setup.sh probe <iface> "<rate> <rate> ..." <timeout_s> [sample_point]
#
# `probe` always uses listen-only (never ACKs/transmits while cycling rates). On
# success it prints "FOUND <rate>" and leaves the interface UP, listen-only, at
# that rate. Exit 0 = found / set OK, 3 = no rate produced a valid frame.
set -euo pipefail

die() { echo "socketcan_setup: $*" >&2; exit 2; }

[[ $# -ge 3 ]] || die "usage: set|probe <iface> ..."
cmd=$1; iface=$2
[[ $iface =~ ^[a-zA-Z0-9_]{1,15}$ ]] || die "bad interface name: $iface"
ip -d link show "$iface" 2>/dev/null | grep -q 'link/can' || die "$iface is not a CAN interface"

IP=$(command -v ip) || die "ip not found"
CANDUMP=$(command -v candump || true)

valid_rate() { [[ $1 =~ ^[0-9]{4,7}$ ]] && (( $1 >= 5000 && $1 <= 1000000 )); }
valid_sp()   { [[ $1 =~ ^0\.[0-9]{1,3}$ ]]; }

berr() {  # cumulative bus-error count of the interface
  local n
  n=$("$IP" -j -d link show "$1" | grep -o '"bus_error":[0-9]*' | cut -d: -f2 || true)
  echo "${n:-0}"
}

configure() {  # iface rate listen(on|off) sp
  "$IP" link set "$1" down
  "$IP" link set "$1" type can bitrate "$2" sample-point "$4" listen-only "$3" restart-ms 0
  "$IP" link set "$1" up
}

case "$cmd" in
  set)
    [[ $# -ge 4 ]] || die "usage: set <iface> <bitrate> <listen|normal> [sample_point]"
    rate=$3; mode=$4; sp=${5:-0.875}
    valid_rate "$rate" || die "bad bitrate: $rate"
    valid_sp "$sp" || die "bad sample point: $sp"
    case "$mode" in listen) lo=on ;; normal) lo=off ;; *) die "mode must be listen|normal" ;; esac
    configure "$iface" "$rate" "$lo" "$sp"
    echo "SET $iface bitrate=$rate listen-only=$lo sample-point=$sp"
    ;;
  probe)
    [[ $# -ge 4 ]] || die "usage: probe <iface> \"<rates>\" <timeout_s> [sample_point]"
    rates=$3; tmo=$4; sp=${5:-0.875}
    [[ $tmo =~ ^[0-9]+(\.[0-9]+)?$ ]] || die "bad timeout: $tmo"
    valid_sp "$sp" || die "bad sample point: $sp"
    [[ -n $CANDUMP ]] || die "candump not found (install can-utils)"
    for rate in $rates; do
      valid_rate "$rate" || die "bad bitrate: $rate"
      configure "$iface" "$rate" on "$sp"
      b0=$(berr "$iface")
      # candump without -e only reports DATA frames: one valid frame = rate matches.
      if timeout "$tmo" "$CANDUMP" -n 1 "$iface" >/dev/null 2>&1; then
        echo "PROBE $rate valid"; echo "FOUND $rate"; exit 0
      fi
      b1=$(berr "$iface")
      if (( b1 > b0 )); then echo "PROBE $rate error"; else echo "PROBE $rate timeout"; fi
    done
    exit 3
    ;;
  *) die "unknown command: $cmd" ;;
esac
