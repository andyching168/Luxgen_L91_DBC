# ESP32 CAN2 → Android head unit: serial protocol

The ESP32-S3 (firmware `firmware/esp_can_slcan`) shows up on the head unit as one
USB composite device, **VID 0x303A / PID 0x1001**:

- **HID keyboard**: the button panel (0x475), same as before. Nothing to do in the app.
- **CDC serial port**: vehicle-state events, one JSON object per line (`\n`).
  Baud rate is ignored (native USB). The app **must set DTR = true**, because the
  ESP32 only writes while a host has the port open.

## Event line

```json
{"door":{"fl":0,"fr":1,"rl":0,"rr":0,"tg":0},"lock":0,"gear":"P","gear_raw":0,"brake":1,"rpm":775,"speed":12.5,"odo":170794,
 "turn":"L","stalk":{"l":1,"r":0},"blink":{"l":1,"r":0},"light":{"pos":1,"low":1,"high":0},
 "steer":-12.25,"steer_raw":2831,"yaw":-1.5}
```
(shown on three lines here; on the wire it is one line)

| Field | Meaning | Values |
|---|---|---|
| `door.fl` | driver door (left front) | 1 = open, 0 = closed, -1 = not received yet |
| `door.fr` | front passenger door | same |
| `door.rl` / `door.rr` | left / right rear door | same |
| `door.tg` | tailgate | same |
| `lock` | doors locked (0x425 b1.2 = BCM `DOOR_LOCKED`) | 1 = locked, 0 = unlocked, -1 = not received. Missing in firmware before `kreq` |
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
| `steer` | steering wheel angle, degrees, **right positive** (0x405 b3-4: (raw − 2880) × 0.25) | number, or **`null` while not valid**: after every engine start until the car first reaches ~5 km/h, in ACC, and after the bus goes quiet. Shifting to R does not make it valid. Locks ≈ ±520° parked |
| `steer_raw` | raw count | 2880 = start-up placeholder, 5762 = ACC; -1 = not received |
| `yaw` | yaw rate, °/s, turning right positive (0x405 b6-7: (raw − 1000) × 0.1) | number; `null` in ACC or not received. Scale provisional |

All of these were confirmed against CAN1 with simultaneous captures (lights and turn
signals also against the cluster on video; steering calibrated on the car). **Not** on CAN2: coolant temperature, fog
lights, wipers (CAN1 only). `light.low` can drive a
day/night theme.

When it's sent:
- **immediately** when any door, the lock state, the gear, the brake, a turn signal or a light changes,
  the speed crosses a whole km/h, `steer` becomes valid/invalid or moves by ≥ 1°
  (while indicating that is ~3 lines/s because `blink` flashes);
- **every 0x405 frame (10 Hz) while in R** with a valid `steer`, for reversing guidelines;
- **every 1 s** as a heartbeat with the full state (so a freshly started app gets the
  current state within a second, and a missing heartbeat means the link is down).

New fields may be added later. Ignore keys you don't know.

**Steering at start-up.** The car withholds the angle after every start until ~5 km/h, so
the first reverse out of a parking space has no live angle. The original surround-view box
presumably used an angle stored at switch-off; do the same: save the last non-null `steer`
when the link drops / ignition goes off, use it (marked as an estimate) while `steer` is
null, and switch to the live value once it is valid. If the wheel was turned while the
ignition was off, the estimate is wrong (the owner's manual warns about the same thing).

## Climate line

A separate line, **not** part of the heartbeat. Sent only when a climate value changes, or
right after the app sends `H`:

```json
{"hvac":{"temp":24,"mode":"face","mode_raw":1,"fan":1,"intake":"recirc","intake_raw":1,"on":1}}
```

| Field | Meaning | Values |
|---|---|---|
| `temp` | front set temperature, °C (0x425 b5 − 30) | number; `null` = not received / ACC |
| `mode` / `mode_raw` | vent mode (0x425 b3 bits 0-2) | `"face"` 1, `"face+feet"` 2, `"feet"` 3, `"feet+defrost"` 4, `"defrost"` 5; `"?"`/-1 = not received |
| `fan` | front fan speed (0x425 b4 low nibble) | 0 = climate off, 1… ; -1 = not received |
| `intake` / `intake_raw` | air intake (0x425 b4 high nibble) | `"recirc"` 1, `"fresh"` 4; `"?"`/-1 |
| `on` | climate system on | 1 / 0 (= `fan` > 0), -1 |

Rear set temperature, A/C, AUTO and the outside temperature are **not** on CAN2 (CAN1 0x460 /
0x520 only). Send `H` once after opening the port to get the current climate state.

## Commands (optional, app → ESP32, end with `\r`)

| Command | Effect |
|---|---|
| `E0` / `E1` | turn the JSON event stream off / on (default on) |
| `H` | send the climate line now (answered even with `E0`) |
| `D` | one diagnostics line (`DIAG twai ...`) |
| `KL` / `KU` | lock / unlock the doors (see *Body requests*) |
| `KA` / `KB` | left / right rear sliding door: each request toggles open ↔ closed |
| `K0` | stop a running request and clear a latched transmit fault |

## Body requests (lock, unlock, sliding doors)

The ESP32 replays the smart-key requests the KCU sends on CAN2 0x415 (verified on the car
2026-12-21: all four work). It answers every `K` request with one line:

```json
{"kreq":{"cmd":"lock","ok":1}}
{"kreq":{"cmd":"slide_l","ok":0,"why":"too_soon"}}
```

| Field | Values |
|---|---|
| `cmd` | `"lock"` `"unlock"` `"slide_l"` `"slide_r"` |
| `ok` | 1 = the frames are being sent; 0 = refused |
| `why` | only when refused: `"moving"` (speed > 0), `"too_soon"` (< 2 s since the last request), `"busy"` (one still running), `"fault"` (an earlier CAN transmit error; send `K0`), `"can"` (CAN not running or listen-only) |

`ok: 1` only means the request went out. Check the outcome in the event line: `lock` goes
1/0 about 0.3 s later; a sliding door shows in `door.rl` / `door.rr` after ~1.5 s (opening) or
~7 s (closing). Each sliding-door request toggles the door, so look at its state first.

What it does **not** do: the KCU's horn chirp and the alarm (armed state) are driven by the
KCU itself, so a lock from the app locks the doors without the chirp and most likely without
arming the alarm. A CAN unlock does **not** disarm the alarm either — only the KCU (key fob /
door handle) can do that.

⚠️ **Do not `KU` after a normal lock.** Locking with the key fob or the door-handle button
arms the alarm. If the app then sends `KU` and a door is opened, **the alarm WILL go off**
(confirmed on the car 2026-12-21). `KU` only unlocks cleanly when the car was locked by the
app with `KL`, which never arms the alarm. The app has no way to tell from CAN whether the
car is armed, so treat app unlock as valid only for a session the app itself locked. There is
no CAN command to disarm.

**Security is the app's job.** The ESP32 does whatever the USB host asks (within the limits
above). Anyone who can send `KU` on this serial port can unlock the car, so gate these
commands behind the app's own authentication.

Don't send `L`/`O`: that switches the port to the raw SLCAN sniffer stream (used for
reverse engineering) and stops the JSON events until `C` closes it.

## Safety

The ESP32 ACKs on CAN2 (like the original firmware did). The only data frames it can send
are the four fixed 0x415 body requests above, and only on a `K` command: refused while
moving, at most one every 2 s, single-shot frames, stopped and latched on any transmit error.
The general SLCAN transmit commands stay refused. The NM-emulation experiment is off unless
explicitly started with `N7xx`.

## Planned dynamic reversing guidelines

This is a roadmap for an aftermarket Android head unit.

1. ~~Calibrate the steering signal and determine when it becomes usable~~ done
   2026-12-19 (0.25°/count, right positive, valid after ~5 km/h).
2. ~~Send the angle from the ESP32-S3~~ done: `steer`, `steer_raw`, `yaw` in the state
   line, 10 Hz while in R (firmware build `steer_hvac`).
3. Extend VehicleSerial.kt to accept missing fields from older firmware.
   Verify that the head unit allows an overlay on its reverse camera feed.
   Show dynamic lines only in R with fresh, calibrated steering data.
   Hide them on stale data, disconnect or exit from R.
4. Measure wheelbase, steering wheel to road wheel mapping, rear overhang
   and camera geometry. Project the predicted vehicle edges into the camera
   image and check mirror orientation. Validate straight, left and right
   paths against ground markers before enabling the overlay.
