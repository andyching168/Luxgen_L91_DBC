#!/bin/bash
# If the CANable 2.0 shows up as "STM32 DFU" (lsusb 0483:df11) instead of the CAN adapter
# (1d50:606f), its firmware is usually still there: this tells the STM32 bootloader to jump
# to it. Nothing is written to flash. Needs dfu-util (sudo dnf install dfu-util); runs it
# via pkexec because the DFU device is root-only.
set -e
lsusb -d 0483:df11 >/dev/null || { echo "CANable is not in DFU mode (no 0483:df11)."; exit 0; }
pkexec /usr/bin/dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -U /dev/null >/dev/null 2>&1 || true
sleep 3
lsusb -d 1d50:606f && echo "OK: CANable is back (can0 should appear)." || echo "Still not back: try a replug, or check the BOOT button."
