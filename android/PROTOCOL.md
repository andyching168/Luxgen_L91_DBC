# ESP32 CAN2 → Android head unit: serial protocol

The ESP32-S3 (firmware `firmware/esp_can_slcan`) shows up on the head unit as one
USB composite device, **VID 0x303A / PID 0x1001**:

- **HID keyboard**: the button panel (0x475), same as before. Nothing to do in the app.
- **CDC serial port**: vehicle-state events, one JSON object per line (`\n`).
  Baud rate is ignored (native USB). The app **must set DTR = true**, because the
  ESP32 only writes while a host has the port open.

## Event line

```json
{"door":{"fl":0,"fr":1,"rl":0,"rr":0,"tg":0},"gear":"P","gear_raw":0,"brake":1,"rpm":775,"speed":12.5,"odo":170794,
 "turn":"L","stalk":{"l":1,"r":0},"blink":{"l":1,"r":0},"light":{"pos":1,"low":1,"high":0}}
```
(shown on two lines here; on the wire it is one line)

| Field | Meaning | Values |
|---|---|---|
| `door.fl` | driver door (left front) | 1 = open, 0 = closed, -1 = not received yet |
| `door.fr` | front passenger door | same |
| `door.rl` / `door.rr` | left / right rear door | same |
| `door.tg` | tailgate | same |
| `gear` | gear lever | `"P"` `"R"` `"N"` `"D"`; `"?"` = not received yet; `"-"` = unknown code (see `gear_raw`) |
| `gear_raw` | raw code, CAN2 0x405 byte1 low nibble | 0 = P, 7 = R, 4 = N, 5 = D; -1 = not received |
| `brake` | brake pedal pressed | 1 / 0, -1 = not received |
| `rpm` | engine rpm (0x465 b1-2 × 0.125) | ±~12 rpm vs CAN1; -1 = not received |
| `speed` | vehicle speed, km/h, 0.125 resolution (0x405) | number, e.g. `12.5`; the cluster shows ~3–5 % more; positive in reverse too; -1 = not received |
| `odo` | odometer, whole km (0x465 b5-7) | -1 = not received; trip meters are not on CAN2 |
| `turn` | **use this for Side View+** | `"L"` / `"R"` / `"H"` (hazard) / `""` (off). From the stalk; after the stalk is released it stays on while the lamp is still flashing (lane-change tip), ~1 s hangover |
| `stalk.l` / `stalk.r` | turn stalk position (steady) | 1 / 0, -1 = not received |
| `blink.l` / `blink.r` | indicator lamp, **flashes** ~0.35 s on / off | 1 / 0, -1 |
| `light.pos` | parking/position lights | 1 / 0, -1 (AUTO at night → 1) |
| `light.low` | low beam | 1 / 0, -1 (AUTO at night → 1) |
| `light.high` | high beam | 1 / 0, -1 |

All of these were confirmed against CAN1 with simultaneous captures (lights and turn
signals also against the cluster on video). **Not** on CAN2: coolant temperature, fog
lights, wipers (CAN1 only). `light.low` can drive a
day/night theme.

When it's sent:
- **immediately** when any door, the gear, the brake, a turn signal or a light changes,
  or the speed crosses a whole km/h
  (while indicating that is ~3 lines/s because `blink` flashes);
- **every 1 s** as a heartbeat with the full state (so a freshly started app gets the
  current state within a second, and a missing heartbeat means the link is down).

New fields may be added later. Ignore keys you don't know.

## Commands (optional, app → ESP32, end with `\r`)

| Command | Effect |
|---|---|
| `E0` / `E1` | turn the JSON event stream off / on (default on) |
| `D` | one diagnostics line (`DIAG twai ...`) |

Don't send `L`/`O`: that switches the port to the raw SLCAN sniffer stream (used for
reverse engineering) and stops the JSON events until `C` closes it.

## Safety

The ESP32 only ACKs on CAN2 (like the original firmware did). It never transmits data
frames; the NM-emulation experiment is off unless explicitly started with `N7xx`.
