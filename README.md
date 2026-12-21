# Luxgen_L91_DBC

CAN bus decoding for the **Luxgen 7 MPV (2009–2014, L91)**, by reverse engineering on a real car.

- **CAN1** is the powertrain/chassis/body bus at 500 kbit/s: ECM, TCM, ABS/ESC, A/C, BCM, stalk module, front control module, cluster, gateway. It was read on the OBD port with a CANable 2.0 (gs_usb → SocketCAN, listen-only).
- **CAN2** is the infotainment/telematics bus behind the gateway, also 500 kbit/s: THINK+ ECU, KCU, DVD head unit, centre panel (HMI), LDWS+. It was read with an ESP32-S3 (TWAI) on the OBD connector's CAN2 pins. The removed Birdview ECU (360 camera, under the driver seat) hangs off the THINK+ ECU, not off CAN2. The original head unit is still installed.
- Most CAN2 traffic is the gateway forwarding CAN1 data, so CAN1 carries everything CAN2 has and more.

Observed: a listen-only reader on that connector receives nothing, so the ESP32 ACKs. This conflicts with the NM nodes that answer on CAN2 and is being re-checked.

The layered overview of both buses, by module, and of the systems that are not on CAN (parking sensors, lock requests, sliding doors) is in [`notes/architecture.md`](notes/architecture.md).

## Files

| Path | What |
|---|---|
| [`notes/architecture.md`](notes/architecture.md) | Network architecture from the service manual: which module sits on which bus, which IDs each one sends, and what is not on CAN |
| [`luxgen_mpv_can2.dbc`](luxgen_mpv_can2.dbc) | **CAN2 (infotainment bus) DBC**, 12 messages and 48 signals, `cantools` strict-valid |
| [`notes/can2_vs_can1.md`](notes/can2_vs_can1.md) | All findings: CAN2↔CAN1 mapping, test method, timings, and the CAN1-only signals |
| [`luxgen_mpv_can1.dbc`](luxgen_mpv_can1.dbc) | **CAN1 (OBD/body bus) DBC**, corrected and extended: speed, gear, rpm, coolant, fuel, lights, wipers, parking brake, seatbelt, odometer, trip meters |
| [`reference/luxgen_m7_2009.dbc`](reference/luxgen_m7_2009.dbc) | The original CAN1 DBC from [QTdashboard](https://github.com/andyching168/QTdashboard), unchanged, kept for reference |
| [`firmware/esp_can_slcan/`](firmware/esp_can_slcan) | ESP32-S3 firmware: CAN2 button panel → USB HID keyboard, SLCAN sniffer, and JSON vehicle-state events over USB CDC |
| [`firmware/build_esp_can_slcan/`](firmware/build_esp_can_slcan) | Prebuilt binaries. See *Flashing* below |
| [`android/PROTOCOL.md`](android/PROTOCOL.md), [`VehicleSerial.kt`](android/VehicleSerial.kt) | How an Android head-unit app reads the ESP32's JSON stream. The Kotlin sample hasn't been compiled |
| [`tools/`](tools) | `drive_record.py` records a dashboard webcam, CAN1 and CAN2 on one clock. `dual_capture.py` records CAN1 and CAN2 |
| [`.claude/skills/`](.claude/skills) | CSS Electronics' CAN reverse-engineering skills (MIT, see `LICENSE-CSS-Electronics`), extended with SocketCAN and SLCAN backends |

## CAN1 RPM correction (2026-12-19)

Update decoders to read `ENGINE_RPM` from **0x316 bytes 2–3, big-endian / 8**
(zero-based). The previous 0x340 definition could report 33,962 rpm in D.
0x340 still carries gear information. The [recording checks](notes/can2_vs_can1.md#can1-validation)
compare the new signal with OBD PID 0C across P/R/N/D.

## CAN2 signals (verified)

| Signal | Message | Notes |
|---|---|---|
| Vehicle speed | 0x405 b0 + b1[7:4], ×0.125 km/h | = CAN1 0x370 wheel speed / 128. The cluster reads ~1 km/h higher at low speed |
| Gear | 0x405 b1[3:0] | 0 P, 4 N, 5 D, 7 R |
| Brake pedal | 0x405 b2.0 | |
| Turn signals | 0x405 b2.6/b2.7 (stalk L/R), b2.4/b2.2 (lamp L/R, flashing) | Hazard = both lamps with no stalk bit |
| Doors | 0x425 | Driver, passenger, rear left, rear right, tailgate, plus an "any side door" bit |
| Parking lights / low beam / high beam | 0x425 b3.4 / b3.6 / b6.6 | AUTO at night sets parking lights and low beam |
| Yaw rate | 0x405 b6-7 BE, (raw − 1000) × 0.1 °/s | = CAN1 0x380 b3-4. Scale provisional |
| Engine RPM | 0x465 b1-2 BE, ×0.125 | |
| Climate: front set temperature, vent mode, fan speed, intake | 0x425 b5 (raw − 30 °C), b3 bits 0-2, b4 low/high nibble | Rear setting, A/C, AUTO, outside temperature are on CAN1 (0x460 / 0x520) |
| Odometer | 0x465 b5-7 BE, km | |
| Button panel + steering-wheel buttons | 0x475 | |
| Network management | 0x720–0x728 | Node 0x723 is missing (module unknown) |

**CAN1 only** (not forwarded to CAN2): coolant temperature, parking brake (0x450 b0.7), driver seatbelt (0x450 b0.5), trip meters (0x450 b4-7), fog lights, wipers. The CD eject button was not detected on either bus.

Bit notation: `bN.M` = byte N, bit M (7 = MSB).

## Steering wheel angle and reverse camera

Both DBCs decode [`STEERING_ANGLE`](notes/can2_vs_can1.md#steering-wheel-angle)
from CAN1 0x380 b1–2 or CAN2 0x405 b3–4 (big-endian). Right is positive
and left is negative: `(raw − 2880) × 0.25°`, calibrated on the car (right 180° = +720
counts, locks at about ±520° parked).

**It reads 2880 after every engine start until the car first reaches ~5 km/h**, and it is
not remembered across ignition off. The original Birdview (360 camera) system, through the THINK+ ECU, presumably drew from an
angle it stored at switch-off; an Android replacement has to do the same and treat 2880
before the first move as "unknown".

**Next step** — Send steering data from the ESP32-S3 over USB CDC so an
aftermarket Android head unit can draw dynamic reversing guidelines.
See the [implementation plan](android/PROTOCOL.md#planned-dynamic-reversing-guidelines).
Current firmware and Kotlin examples do not provide this feature.

## Flashing the ESP32-S3

```bash
esptool --chip esp32s3 --before no-reset --after watchdog-reset write-flash \
  0x0 firmware/build_esp_can_slcan/bootloader.bin 0x8000 firmware/build_esp_can_slcan/partitions.bin \
  0xe000 firmware/build_esp_can_slcan/boot_app0.bin 0x10000 firmware/build_esp_can_slcan/kreq/firmware.bin
```

Hold BOOT while plugging the ESP32 in to enter download mode. With this firmware already running, opening the port at 1200 baud and dropping DTR also reboots it into download mode (no button needed); after flashing, `esptool ... --after watchdog_reset read_mac` brings it back.

**After flashing, switch the ignition off and on again.** While the ESP32 is in download mode it doesn't ACK, and with no ACKer on CAN2 the gateway stops sending on that bus.

The `kreq/` build is the current source: on top of `steer_hvac/` (`steer`, `steer_raw`, `yaw`, climate line) it adds `lock` to the state line and the `K` commands that lock, unlock and open/close the rear sliding doors by replaying the smart key's CAN2 0x415 request (verified on the car 2026-12-21). See [android/PROTOCOL.md](android/PROTOCOL.md).

## Status

Work in progress. Everything above was checked on one car, parked or at parking-lot speeds (≤ 20 km/h). Use at your own risk. The firmware transmits data frames on CAN2 only when asked: the four fixed smart-key requests (`K` commands: lock, unlock, sliding doors) and the NM experiment (`N7xx`). Anyone with access to the ESP32's USB port can unlock the car, so the app that talks to it must handle authentication.

## License

MIT, see [LICENSE](LICENSE). The bundled CSS Electronics skills in `.claude/skills/` keep their own MIT license (`.claude/skills/LICENSE-CSS-Electronics`).
