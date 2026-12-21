# CAN2 vs CAN1 — 2026-12-17

**Note 2026-12-20:** per the service manual, CAN2 is the infotainment bus (THINK+, KCU, DVD,
HMI, LDWS+) and the surround-view module is on RS-485 behind THINK+, not on CAN2. See
`architecture.md`.

- The removed Birdview ECU (360 camera) hangs off THINK+, not CAN2.
- **The ESP32 reads CAN2 at the OBD connector's CAN2 pins** (owner, 2026-12-20).
- So "surround-view box bus" and "the box's CAN connection" below are wrong. Read them as "CAN2 at the OBD port".
- The claim that listen-only sees nothing because nobody else ACKs conflicts with the NM nodes that answer, and is being re-checked (see `architecture.md`).

**Correction 2026-12-19 (owner):** the original head unit is still installed and the battery
was never disconnected; only the **surround-view (AVM / Side View+) box** was removed. The
ESP32 sits on the box's CAN connection. Since listen-only receives nothing, no other node ACKs
on CAN2, so the head unit is not active on this bus. Missing NM node 0x723 is probably the
box. Earlier text that says "head unit" for CAN2 means the box.

CAN2 read via ESP32-S3 TWAI (TX GPIO5 / RX GPIO4, 500k). **Needs ACK mode**: the
surround-view box is removed, so the ESP32 is the only node that ACKs; listen-only
sees nothing. ~42 frames/s, 12 IDs. Captures: `temp-output/trace_can2_steer.csv`
(CAN2), `temp-output/trace_{idle_engine_on,steer_sweep,steer_reverse}.csv` (CAN1).
In these initial tests CAN1 and CAN2 were NOT captured at the same time — byte matches are by content.

| CAN2 | Rate | Content | Same as on CAN1 |
|---|---|---|---|
| 0x405 b1 | 10 Hz | gear: 0 = P, 7 = R | 0x340 b1 low nibble (see later drive) |
| 0x405 b2 | | 0/1, set 10.5 s → 72.4 s around the R-gear test; likely brake pedal (unconfirmed) | brake bit 0x360 bit42 (CAN1 was 1 for the whole R capture) |
| 0x405 b3-4 | | `0B 40` constant | 0x380 b1-2 |
| 0x405 b6-7 | | `03 E8` / `03 E3` (alternates) | 0x380 b3-4 (same two values) |
| 0x465 b1-2 | 5 Hz | BE16, ≈ engine RPM × 8 (idle ~6200 → 775 rpm; dips when steering loads the engine) | 0x316 b2–3 BE / 8 (confirmed later with OBD) |
| 0x465 b4 | | `40` constant | — |
| 0x465 b5-7 | | odometer, km (`02 9B 18` = 170776) — see below | 0x450 b1-3 (old DBC: SEATBELT_STATUS) |
| 0x425 | 5 Hz | `40 00 00 51 11 36 00 00` constant | no clear match |
| 0x495 | 5 Hz | `41 00 ..` constant | no clear match |
| 0x475 | 5 Hz | button panel (esp_can mapping) | CAN2 only |
| 0x415, 0x435 | 5 / 2 Hz | all zero in this capture | CAN1 0x410 / 0x430 are also all-zero |
| 0x720-0x728 | 1 Hz | NM: master 0x720 b2-3 = present-node bitmap (`01 17` → nodes 0,1,2,4,8; node 3 missing) | same scheme on CAN1 0x700-0x70C (`17 1F`) |

## Doors — confirmed with a SIMULTANEOUS CAN1+CAN2 capture (2026-12-17 22:02)

`temp-output/trace_doors_can1.csv` + `trace_doors_can2.csv` (tools/dual_capture.py).
Every CAN2 edge matched a CAN1 edge within 10 ms. Door order in the test: driver
open → FR → RL → RR → tailgate (3 s) → close RR → RL → FR → driver. 1 = open.
CAN1 names are from the old luxgen_m7_2009.dbc (its door bits were right).

**Correction (single-door test, 22:3x, `trace_can2_doors_single.csv`):** b1.4 is NOT the
driver door. It went high together with the right rear door (b2.6) while b0.0 stayed
low, and went high again with the driver door. **b0.0 = driver door, b1.4 = any side
door open** (not the tailgate). The sequential tests below couldn't tell them apart
because the driver door was open the whole time. The old CAN1 DOOR_FL_STATUS (0x420
b1.5) had the same timing in those tests, so it may also be a summary bit (unverified).
**Final check, one door per round (22:33–22:34, raw 0x425 logger):**
front passenger → b1.6 (+b1.4); left rear → b2.4 (+b2.0 ~1 s later, +b1.4);
right rear → b2.6 (+b1.4, b2.2 brackets it by ~1 s); driver → b0.0 (+b1.4);
tailgate → b1.0 only (from the 22:2x single-door capture). All five match the
DBC / firmware mapping. Closing the driver door also set 0x415 b2.1.

| CAN2 0x425 | = CAN1 0x420 | Meaning | Test edges (s) |
|---|---|---|---|
| b0.0 and b1.4 | b1.5 (DOOR_FL_STATUS; b1.3 is a copy) | b0.0 driver door, b1.4 any side door (see correction) | 28.8 open, 75.2 close |
| b1.6 | b1.4 (DOOR_FR_STATUS) | front passenger door | 37.2 / 67.6 |
| b2.4 | b2.2 (DOOR_RL_STATUS) | left rear door | 40.8 / 65.3 |
| b2.0 | b2.0 (not in DBC, copy of RL) | left rear door | 40.8 / 65.2 |
| b2.6 | b2.3 (DOOR_RR_STATUS) | right rear door | 45.5 / 62.3 |
| b1.0 | b2.6 (DOOR_BACK_DOOR_STATUS) | tailgate | 50.4 / 53.7 |
| b2.2 | b2.1 (not in DBC) | unknown — short pulses around rear-door events | 44.7–45.1, 45.5–64.0, 67.6–68.2 |
| 0x415 b2.1 | 0x430 b1.6 (not in DBC) | unknown — 23.0→1, 44.2→0, 75.6→1 | |

(Bit notation: bN.M = byte N, bit M with 7 = MSB.)

The initial parked tests missed the [steering wheel angle](#steering-wheel-angle) on both buses.
NM emulation of node 0x723 failed with a real TX error (tx_err +8) even on an idle
bus — paused; see firmware/esp_can_slcan (N7xx command, latched, single-shot).

To confirm the matches properly: capture CAN1 (CANable) and CAN2 (ESP32) at the
same time through a USB hub, then correlate in time.

## Lights and turn signals (2026-12-18, video + CAN1 + CAN2, tools/drive_record.py)

`trace_lights_*` (free order, video-checked) and `trace_lights2_*` (step by step with
marks in `temp-output/lights2_marks.txt`). Times are seconds from the start of each capture.

| Function | CAN2 | CAN1 | Evidence |
|---|---|---|---|
| Left turn stalk | 0x405 b2.6 | 0x410 b0.1 (old DBC LEFT_SIGNAL_SWITCH) | 45.9–49.8, left arrow on video |
| Right turn stalk | 0x405 b2.7 | 0x410 b0.2 | 51.0–55.1 |
| Left indicator lamp (flashing, ~0.7 s period) | 0x405 b2.4 | 0x420 b1.2 (old DBC ✓) | |
| Right indicator lamp | 0x405 b2.2 | 0x420 b1.1 | |
| Hazard | both lamps, no stalk bit | same | 56.4–60.1 |
| Position lights | 0x425 b3.4 | 0x440 b0.1; switch 0x410 b0.3 | on at 22.7 (step 2) |
| Low beam | 0x425 b3.6 | 0x440 b0.4; switch 0x410 b0.6 | on at 32.8 (step 3) |
| High beam | 0x425 b6.6 | 0x440 b0.3; stalk 0x410 b0.4/b0.5 | 23.9–25.9, blue icon on video |
| AUTO switch position | — | 0x420 b2.4 | 73.5–91.7; at night AUTO sets pos + low |
| Front fog | — | 0x440 b0.0 (button pulses 0x420 b0.5) | 47.7–67.4, green icon on video |
| Rear fog | — | 0x420 b1.6 | 48.5–68.1 |
| Wiper single wipe (mist) | — | 0x410 b1.7 | 98.4–98.8 |
| Wiper intermittent | — | 0x410 b1.5 (+0x420 b3.3/b3.4 pulses = wiper motor?) | 101.5–106.2 |

The earlier "constant" 0x425 b3 = 0x51 was just the lights being on (AUTO at night).

## Vehicle speed (2026-12-18 slow drive, `trace_speed_*` + `video_speed.mkv`)

**CAN2 0x405 byte0 + high nibble of byte1 = speed, 12 bit × 0.125 km/h.** The low
nibble of byte1 is the gear code: that is why byte1 only ever showed 0/4/5/7 while
parked. Before this, the firmware and DBC read the whole byte as the gear, so it would
have shown "-" whenever the car was moving. Fixed in both.
Same value as CAN1 0x370 (WHEEL_RPM_STATUS) wheel speeds / 128 (e.g. 0x0A3 vs 0x0A3E).
Cluster vs CAN2: 13/13.0, 17/16.1, 14/14.1, 18/17.3, 12/11.6, 14/13.4 km/h → the cluster
reads ~3–5 % high (normal). Reverse: positive speed, gear nibble 7.
0x415 and 0x435 stayed all-zero while driving: not speed.
0x405 b3–4 tracks steering wheel position. The meaning of b6–7 remains open.

## Parking brake (2026-12-18, `trace_pbrake_*`, marks in `temp-output/pbrake_marks.txt`)

**CAN1 0x450 byte0 bit7 = parking brake applied (1) / released (0).** Edges: 7.2 ↓ release
(step 1), 19.5 ↑ apply (step 2), 30.1 ↓ / 36.1 ↑ (step 3, "release, wait 3 s, apply").
Each edge fell inside a brake-pedal press (0x360 bit42 / CAN2 0x405 b2.0). The old DBC
calls 0x450 SEATBELT_STATUS, so it has never had this bit.
**Not on CAN2**: no CAN2 bit changed at those times (CAN2 0x465 b5-7 mirrors 0x450 b1-3
only, not b0). The Android app can't get it through the CAN2 ESP32.
Also seen: CAN1 0x460 b0.0-0.3 active 8.9–16.5 and 37.3–39.3 (meaning unknown).
The parking-brake warning light is outside the webcam view.

## Driver seatbelt (2026-12-18, `trace_belt_*`, marks in `temp-output/belt_marks.txt`)

**CAN1 0x450 byte0 bit5 = driver seatbelt unbuckled (1) / buckled (0).** ↑ 3.5 s
(unbuckled, step 1 mark 14.5), ↓ 19.3 s (buckled, step 2 mark 25.0). The car only has a
driver belt sensor (no passenger/rear sensors, per owner). **Not on CAN2** (nothing but
RPM bits changed there). 0x450 byte0 is a CAN1-only status byte: b0.5 belt, b0.7
parking brake. CAN1 0x460 b0.0-0.3 changed again at 25.6 s (also active during the
parking-brake test): possibly the warning chime, unverified.

## CD eject button (2026-12-18, `trace_eject_*`)

Pressed 3× (~1 s each) within 0–24 s: **no change on CAN2** (0x475 button panel stayed
the same) **or on CAN1** (only coolant 0x329 b1 noise, OBD replies 0x7E8 and 0x405 b4).
The eject button isn't sent on either bus: probably wired straight to the original
head unit / CD mechanism.

## Odometer and trip meters (found 2026-12-19 in the existing captures)

Monotonic counters, compared across every capture:

| Field | 2026-12-17 | 2026-12-18 before drive | after slow drive | Meaning |
|---|---|---|---|---|
| CAN1 0x450 b1-3 BE = CAN2 0x465 b5-7 | 170776 | 170793 | 170794 | **odometer, km** |
| CAN1 0x450 b4-5 BE | 1729 | 1904 | 1907 | **trip A?, 0.1 km** (+17.5 km, +0.3 km) |
| CAN1 0x450 b6-7 BE | 959 | 1135 | 1138 | **trip B?, 0.1 km** (+17.6 km, +0.3 km) |

All three moved by the same ~17 km between the two days, and by 0.3 km / 1 km during
the ~3 min parking-lot drive. Only the odometer is forwarded to CAN2; the trip meters are
CAN1 only. Owner confirmed the cluster ODO is "17x,xxx km" (2026-12-19). Which trip is A or B, and the exact ODO digits, are not yet
checked: read the cluster ODO/TRIP once. (0x450 byte0 = belt b0.5 / parking brake b0.7.)

## Next time in the car (not yet tested)

Luxgen 7 MPV has **Side View+**: signalling switches the screen to the blind-spot
camera, so the surround-view box needed the turn-signal state (and probably speed,
since such systems usually only work at low speed). All CAN2 captures so far were
parked with no indicators, so:

1. ~~Turn signals / lights~~ done 2026-12-18 (see above).
2. ~~Vehicle speed~~ done 2026-12-18 (see above).
3. If turn signals/speed are on CAN2, add them to `luxgen_mpv_can2.dbc` and to the
   ESP32 JSON (`firmware/esp_can_slcan`, `trackState()`), and to android/PROTOCOL.md.

## CAN1 validation

2026-12-19 review of the paired recordings. Byte numbers start at zero.

**Engine speed.** For each 0x7E8 response starting with `04 41 0C`, compare
BE16(b3,b4) / 4 with the most recent 0x316 BE16(b2,b3) / 8 within 20 ms
in the same file. Across ten `trace_*_can1.csv` files, 2,382 pairs covered
P (1,866), R (140), N (11) and D (365). Absolute error in rpm was 0.25
at the median, 3 at the 95th percentile and 23.875 at the maximum.

In the speed capture, 0x340 `028502FF6D004255` at 1797604792.826730
gave 0x4255 × 2 = 33,962 rpm. Even masking the top three bits gives
1,194 rpm. The preceding 0x316 `4154279A54471E9C` at 1797604792.824965
gives 0x279A / 8 = 1,267.25 rpm. CAN2 0x465 at 1797604792.810878
gave 0x27BC / 8 = 1,271.5 rpm. The meaning of 0x340 b6–7 remains open.

**Transmission.** 0x340 b1 low nibble matches the CAN2 0x405 selector
(0 P, 4 N, 5 D, 7 R). b0 bits 0–2 show 0 in P/N, 7 in R and 1 or 2
in D. With b0 = 0x09 or 0x0A, b6 bits 7–5 show 2 or 1 respectively.
The role of b0 bit 3 and the timing of gear engagement remain uncertain.

**Speed.** 0x360 BE16(b0,b1) / 128 gives km/h. At 1797604792.828801
the raw value 0x0A20 gives 20.25 km/h. CAN2 0x405 at 1797604792.907863
starts with 0A 25, giving 0x0A2 / 8 = 20.25 km/h and selector D.
0x370 and 0x38A report individual wheel speeds.

**Coolant.** Compare 0x329 b1 × 0.75 − 48 with 0x7E8 `03 41 05`
b3 − 40 using the same 20 ms window. The three most frequent pairs were

| b1 | CAN1 °C | OBD °C | Pairs |
|---|---:|---:|---:|
| 179 | 86.25 | 86 | 1,426 |
| 180 | 87.00 | 87 | 513 |
| 181 | 87.75 | 88 | 401 |

## Steering wheel angle

The driver confirmed the parking sequence after a lap of the parking lot.
Times below are seconds from the first CAN1 0x380 frame in the speed capture.
Both buses carry the same unsigned big-endian count, using zero-based bytes.

| Bus | Message | Bytes | Rate | Previous DBC field |
|---|---|---|---|---|
| CAN1 | 0x380 | 1–2 | 100 Hz | `UNKNOWN_380_B1_B2` |
| CAN2 | 0x405 | 3–4 | 10 Hz | `UNKNOWN_405_B3_B4` (previously little-endian) |

| Time (s) | Gear and maneuver | Raw | Estimated wheel angle |
|---:|---|---:|---:|
| 103.1 | D, nearly straight | 2914 | +8.5° |
| 107.0 | D, full right lock | 5056 | +544° |
| 115.3 | Shift to R, still near right lock | 5050 | +542.5° |
| 121.7 | R, full left lock | 720 | −540° |

The left rear wheel was faster at 108.1 s (2.23 vs 1.53 km/h).
The right rear wheel was faster at 123.1 s (1.98 vs 1.36 km/h).
The count also changed with both rear wheels stopped at 104–105 s.
This supports right-positive steering wheel position independent of travel direction.

The DBC uses `(raw - 2880) * 0.25` degrees provisionally. The ±720° DBC
bounds are nominal, not measured lock limits. Check straight ahead and
known ±90° and ±180° positions before using degrees for camera calibration.

In the initial stationary tests the count stayed at 2880. In the drive it
first changed at 22.45 s, before 0x380 b0 bit 7 cleared at 27.19 s.
Neither that bit nor a center reading establishes validity. Repeat a cold
start and check steering before and after moving.

### When the steering angle becomes valid (2026-12-19 analysis of `trace_speed_can1.csv`)

- Every capture after an ignition cycle and before driving: 0x380 b0 = `0x80`, steering
  raw stuck at **2880** (placeholder), even with the engine running (e.g. `trace_lights2`).
- Drive: wheels start turning at 18.2 s and the speed rises smoothly. At **22.45 s, 5.6 km/h,
  ~4 m travelled**, the raw value **jumps** 2880 → 1090 (≈ −448°) and then tracks smoothly. So the
  sensor already knew the absolute position; the value is withheld until a condition is met,
  not learned by driving straight.
- 0x380 b0 bit 7 clears later, at 27.19 s / 8.9 km/h / ~13 m. So it is not the steering-valid flag
  (maybe the ABS start-up self-check, unverified).
- After that it stays live while parked (pbrake/belt/eject captures: b0 `00`, raw 2889–2900,
  small changes) until the ignition is switched off.
- Threshold: one sample only. It could be speed ≈ 5.5 km/h, or ~4 m / ~4 s of movement. **Open:**
  does it become valid when reversing straight out of a parking space below 5 km/h? That matters
  for dynamic reversing guidelines (the first reverse after start-up may have no angle).
  Test: cold start, reverse slowly without driving forward, and log 0x380.

**Why the original system still showed guidelines right away (hypothesis).** The owner's
manual (dynamic guidelines, caution box) says the lines may be wrong if the wheel was
turned with the ignition at LOCK/OFF/ACC, or after the battery was disconnected. The fix it
gives is to turn lock to lock with the engine running, then drive straight a short distance.
That fits a design where the steering signal is invalid (2880, 0x380 b0.7 = 1) after every
start until the car moves, and the **surround-view box** draws from the angle it **stored at
switch-off** in the meantime. The battery was never disconnected and only the box was
removed (owner, 2026-12-19), so the 2880 start-up behaviour is probably original, not a fault.
An Android replacement should do the same: save the last valid angle, show it as an estimate
until CAN is valid, then switch to the live value.
Test: before switching off, turn the wheel ~half a turn right and don't touch it; at the
next start, if CAN still says 2880 the hypothesis holds; if it shows the half-turn value
straight away, the sensor stores it itself.

### Signals similar to the steering angle (2026-12-19)

Searched every CAN1/CAN2 field (8/16 bit, both byte orders, signed/unsigned) against the
steering angle and against steering × speed during the drive, and listed every field that
varied during the parked lock-to-lock sweeps of 2026-12-17.

- **No second steering signal.** Nothing else correlated with the angle (best |r| < 0.6,
  and those were byte pairs straddling wheel-speed fields). In the parked sweeps, while
  0x380 b1-2 sat at 2880, only rolling counters/checksums (b7 of several IDs) and RPM noise
  moved. So there is no other source that is valid right after start-up.
- **Yaw rate: CAN1 0x380 b3-4 BE = CAN2 0x405 b6-7 BE.** (raw − 1000) × 0.1 °/s.
  r = +0.90 with the rear left/right wheel-speed difference, +0.89 with steering × speed,
  −0.10 with speed alone. Fitted 9.9 counts per °/s assuming a 1.6 m rear track
  (provisional). Parked: 1000 (0 ± 2 °/s). Unlike the steering angle it is live right away,
  but it only tells you the car is turning while it moves, not where the wheel points.

## Accelerator pedal (2026-12-19, from `trace_speed_can1.csv`)

Reference: OBD PID 11 (throttle-plate position), which another device polls on CAN1. It
only ranged 14–24 % in the parking lot and lags the pedal (idle control, ETC), so every
pedal-related byte correlates only ~0.78 with it. Looking at the edges at full rate:

| Field | Behaviour | Meaning |
|---|---|---|
| **CAN1 0x335 b4** | 0 foot off (also creeping in D), 1→28 when pressed; changes **first** | **accelerator pedal** (old DBC THROTTLE_PEDAL_POS) |
| CAN1 0x335 b3 | same values, one frame (~15 ms) after b4 | second pedal channel or filtered copy (old DBC THROTTLE_POS) |
| CAN1 0x329 b5 | jumps with the pedal, overshoots, sags while held (pedal 14 → 53 → 48) | probably torque/load request |
| CAN1 0x316 b5 | 72–74 idle, drops to 67 under throttle (r = −0.92 with PID 11) | unknown (vacuum / ignition timing?) |

**Not on CAN2.** Full scale is unknown (max seen 28): with the ignition on and the engine off,
press the pedal to the floor and log 0x335 to get the 100 % value.

## Steering angle calibration and start-up test (2026-12-19, `trace_steer2_*`, marks in `temp-output/steer2_marks.txt`)

CANable dropped off USB at 10:16:40 (after the parking lap), so the parked steps were read
from CAN2 0x405 b3-4 (same value as CAN1 0x380 b1-2).

| Step | Raw | (raw − 2880) × 0.25 |
|---|---:|---:|
| Engine just started, wheel straight | 2880 (placeholder, 0x380 b0 = 0x80) | — |
| Wheel "straight" after parking | 2895 | +3.8° |
| Right 90° | 3249 | +92.2° (354 counts from centre = 88.5°) |
| Right 180° | 3615 | +183.8° (720 counts = 180.0°) |
| Right full lock | 4975 | +523.8° |
| Left full lock | 795 | −521.2° |

- **Scale 0.25°/count confirmed**, centre 2880 is right (lock midpoint 2885), right positive.
  Lock to lock ≈ 1045° (2.9 turns) parked; 5056 / 720 seen while driving.
- **Sign confirmed independently**: the lap started with a left turn → first valid reading
  −258°, yaw −9 °/s, right rear wheel faster. This also confirms the old DBC's left/right
  wheel labels and the yaw-rate sign.
- **Start-up condition = vehicle speed ≈ 5 km/h.** Valid the moment the speed first reached
  5.25 km/h (yesterday 5.6 km/h). Distance/time differed (9.4 m / 18 s vs 4 m / 4 s), so it is
  not a distance or time threshold. b0 bit 7 cleared ~3 s later at 8.25 km/h.
- **Not remembered across ignition off**: wheel left at right 180°, engine off 20 s, restart
  → 2880 again. So the surround-view box must have used its own stored angle (see the
  hypothesis above). An Android replacement has to do the same.
- With the engine off / ACC, CAN2 0x405 = `FF FF 02 16 82 81 00 00`: speed 0xFFF, gear 0xF,
  steering 5762 (another "not available" value), and the ESC messages are absent on CAN1.
- **Shifting to R does not enable it**: after a fresh start, R engaged (brake held, not moving)
  for ~27 s while turning the wheel → still 2880. So a reversing-camera overlay gets no live
  angle on the first reverse out of a parking space. Not tested: actually reversing above ~5 km/h.

## Climate control (2026-12-19, `trace_hvac_*`, marks in `temp-output/hvac_marks.txt`)

Start: front 24 °C, rear 22 °C, fan 1, rear fan 1, outside 28 °C (owner's reading; the vents
were face+feet, recirculation, AUTO on). One change per step:

| Step | CAN1 | CAN2 |
|---|---|---|
| Front 24 → 26 (rear follows to 24: max 2 °C below front) | 0x460 b4 54→56, b6 52→54 | 0x425 b5 54→56 |
| AUTO changed vents face → face+feet by itself | 0x520 b1 bits2-4 1→2 | 0x425 b3 bits0-2 1→2 |
| Fan 1 → 3 (AUTO off) | 0x520 b2 3→4→6, b0 bit0 and b1 bit7 cleared | 0x425 b4 low nibble 1→2→3 |
| Vents → feet → feet+defrost | 0x520 b1 mode 3, 4 | 0x425 b3 mode 3, 4 |
| OFF button | 0x520 b0 → 0, b2 → 0 | fan nibble → 0 |
| AUTO on again (face+feet, fan 1, A/C, fresh air) | 0x520 b0 0x59, b1 0x88, b2 3, b3 0x2D | b3 mode 2, b4 0x41 |
| A/C off | 0x520 b0 0x59 → 0x01 (bits 3/4/6) | — |
| Recirculation on | 0x520 b3 0x2D → 0x12 | 0x425 b4 high nibble 4 → 1 |
| Rear fan 1 → 2 | 0x520 b6 2 → 4 (b5 24 → 0) | — |
| Front defrost (A/C on, fresh air, AUTO off) | 0x520 b1 mode 5, b0 0x58 | b3 mode 5, b4 0x41 |

Outside temperature: CAN1 0x460 b7 − 40 (68 = 28 °C). On CAN2: front set temperature, vent
mode, fan speed and intake (0x425 b3-b5). CAN1 only: rear setting, A/C, AUTO, outside
temperature, blower levels. 0x520 b1 bit 7 toggled on its own while AUTO stayed on (unknown).

## Parking sensors (sonar) — not on CAN (2026-12-20)

**Logs:** no sonar signal on CAN1 or CAN2. Every reverse in `speed`, `steer2` and `gears` was
checked for bytes or IDs that only appear in R. Only the gear changed. The 0x475 changes in
`speed` were the knob and UP button.
One gap: nobody checked that the sensors were beeping during those reverses.

**Service manual** (DI-84 to DI-103, `28-驾驶员信息系统DI/MPV车型共享/05_停车辅助系统.pdf`) confirms
it is a stand-alone system:

- **Hardware**
  - Parking-assist module under the driver seat (DI-97 fig. 6), connector L-37 (no front
    sensors) / L-38 (with front sensors).
  - 2 front + 2 rear sensors, each on its own signal wire (~6.2-6.3 V).
  - Two buzzers inside the module: rear 2000 Hz, front 3200 Hz.
- **Inputs, all hard-wired:**
  - R gear: the battery-voltage wire from the shift-position switch, pin 3.
  - P/N from the BCM, pin 8 (5 V when not in P/N).
  - Vehicle speed: a pulse from the cluster, pin 9.
  - Front-sonar enable switch, pin 6.
- **Output to the THINK+ ECU** (the head unit draws the sonar indicator) is a two-wire
  synchronous serial link:
  - **CLK** on L-38 pin 2 (L/R wire) → THINK+ A23.
  - **DATA** on L-38 pin 13 (L/W wire) → THINK+ A10.
  - GND on pin 16.
- **States per sensor:** none; 30 cm to max (fast beep, 75 ms); 10-30 cm (continuous).
  Maximum range is 55-65 cm at the front and 45-55 cm at the rear.

**Levels read from the DI-93 scope traces** (enlarged):

| Signal | Scale | Waveform |
|---|---|---|
| CLK | 5 V/div | Bursts of about 19 pulses, period about 1.3 ms, idling high |
| DATA | 5 V/div | Levels lasting about 50-100 ms |
| Vehicle speed | 10 V/div | Also 0 to about 10 V |

CLK and DATA both swing about **0 to 10 V** (2 divisions), **not 5 V**. The high level may follow the
battery voltage (12-14.4 V).

**Probe:**

- **Firmware:** `firmware/esp32_sonar_probe` (ESP32-S3: wire A on GPIO6, wire B on GPIO7; a classic
  ESP32 env uses GPIO34/35).
  - Plain inputs, no pulls, never drives the lines.
  - Logs every edge with a µs timestamp, plus a status line every second.
  - Images are in `firmware/build_esp32_sonar_probe/<env>/`.
- **Recorder:** `tools/sonar_record.py --label <name> --tty <port>` writes
  `temp-output/sonar_<label>.csv`.
- **Divider, needed on each wire:** wire — 22 kΩ — GPIO, plus 10 kΩ from GPIO to GND.
  - 10 V gives 3.1 V at the GPIO.
  - 14.4 V is clamped by the pin's protection diode at about 0.13 mA.
  - Never connect the wires directly.
  - 27k/10k would give only 2.7 V from 10 V, too close to the S3 input-high threshold.
- **Status:** the wires are brought out (GND + two). Which one is CLK is not known; tell them
  apart from the capture. Measure the high level with a meter before connecting.
- **Planned test steps:**
  1. P, as a baseline.
  2. R with nothing behind the car.
  3. Box at the rear left, at about 40 cm and then about 20 cm.
  4. The same at the rear right.
  5. Front left and front right, in D with the front switch on.

## Door locks: speed lock and auto unlock (2026-12-20, logs + service manual)

**From the logs** (`trace_speed_*`, `trace_steer2_*`):

| CAN1 0x420 | CAN2 0x425 | Behaviour |
|---|---|---|
| b1.0 | b1.2 | → 1 at 10.6 km/h (speed) and 10.0 km/h (steer2). → 0 at 541.7 s, 1.8 s after the engine went off. Never changes in the door, light or parked tests. |
| b2.1 | b2.2 | 1.9 s pulse at 6.6 km/h, then → 1 at 10.4 km/h, first of the three. → 0 at engine off. |
| b2.0 | b2.0 | → 1 at 10.4 km/h, about 0.05 s after b2.1. → 0 at engine off. |

**Service manual** (CEO, shared with the MPV: `门锁和安全系统BL/06_电动门锁系统.pdf` BL-23..53,
`30-车身控制系统BCS/03_BCM`):

- **Auto lock:** above 10 km/h the BCM locks all doors (BL-24). It can be switched on or off with
  the scan tool, and the factory default is off, so it was enabled on this car. Crash unlock comes
  from the airbag module. The owner says the car also unlocks when the engine is switched off.
- **CAN's role in the BL-28 diagram:** the only CAN input is the vehicle speed. Every lock and
  unlock request is a wire into the BCM:
  - The lock/unlock switch: I-7 A2 lock, A3 unlock. Each line is at battery voltage when
    released and 0 V when pressed.
  - The driver-door key-cylinder/lock switch: A10 lock, A1 unlock.
  - The keyless-entry (remote) module, through its own wires.
- **Outputs:** the actuators are driven directly through IUB-03 pins 12 (lock) and 13 (unlock).
- **What the BCM senses:**
  - The driver-door lock position (A1/A10). The remote key-learning procedure uses the
    driver's inner lock knob, which confirms this.
  - The **rear (sliding) door lock actuator status**: I-8 B8 right rear and B9 left rear, 0 V with
    the door closed and 5 V with it open (BL-32).

**Conclusion:**

- **b2.0 and b2.1 are the rear lock actuator status inputs**, b2.0 left rear (B9) and b2.1
  right rear (B8). This explains both observations:
  - In the door test they move with the sliding doors (b2.0 about 40 ms after the left rear door
    bit; b2.1 before the right rear door bit).
  - At the 10 km/h lock they flip as the actuators move.
  - Renamed `RL_/RR_LOCK_ACTUATOR_STATUS` in both DBCs. They used to be `DOOR_RL_COPY` and
    `UNKNOWN_*`.
- **b1.0 is a status, not a command.** It is BCM status (driver-door lock position or the BCM's
  lock state), added as `DOOR_LOCKED` (candidate). It can't be a lock request on CAN, because the
  manual has none.
- **Correction (2026-12-20):** this applies to the lock switch, the key cylinder and the plain remote. On **smart-key (KCU) cars the KCU sends lock/unlock and sliding-door requests to the BCM over CAN** (BL 智能型钥匙, KCU DTC pages). **Found and replayed 2026-12-21: CAN2 0x415 / CAN1 0x430, see "Smart-key requests on CAN" below.**
- **For the wired inputs, unlocking from an app cannot be done by replaying a CAN frame.** The options are:
  1. **Wire into the lock/unlock switch lines** (BCM I-7 A3 = unlock, A2 = lock, at the
     driver's power-window switch D-3 A8/A9). Pulling A3 briefly to ground acts like pressing
     unlock. Use a relay or an open-collector transistor driven by the ESP32. Needs the door
     panel off, nothing else.
  2. **BCM diagnostics** over OBD, if it offers I/O control. It does at least have configuration
     (auto lock) and a data monitor.

**Still to test when parked:**

- The interior lock and unlock buttons, and the key in the driver's door (wired inputs: they
  should change `DOOR_LOCKED` without any 0x415/0x430 request).
- Each sliding door opened while locked.

## Smart-key requests on CAN, and replaying them (2026-12-21)

Captures: `trace_locked_idle_*`, `trace_smartkey_*` (key fob and door-handle switch),
`trace_kreq_KL/KU/KA/KB/close_AB.csv` (ESP32 replay; one file with both buses, `bus` column).

**Lock state, now confirmed.** Car unlocked (door open) → locked:

| | CAN1 0x420 | CAN2 0x425 |
|---|---|---|
| Unlocked, a door open | `00 28 10 38` | `01 10 00 07` |
| Locked | `00 01 13 38` | `00 04 05 07` |

- `DOOR_LOCKED` (0x420 b1.0 = 0x425 b1.2) is the lock state: 1 locked, 0 unlocked.
- The rear lock actuator bits (0x420 b2.0/b2.1) are 1 while locked **and** while that sliding
  door is open, 0 only when closed and unlocked. Use `DOOR_LOCKED` for the lock state.

**The requests.** No new ID appeared. The KCU sends them in CAN2 **0x415** (idle all zero,
every 200 ms), and the gateway copies them into CAN1 **0x430 byte0**:

| Action | CAN2 0x415 | CAN1 0x430 b0 | Held | BCM reaction |
|---|---|---|---|---|
| Lock | b1 = `0x10` | `0x10` | ~1 s | `DOOR_LOCKED` → 1 after ~0.25 s, hazards flash once |
| Unlock | b1 = `0x60` | `0x60` | ~1 s | `DOOR_LOCKED` → 0, hazards flash 3 times |
| Left rear sliding door | b2 = `0x04` | `0x04` | 0.2–0.4 s | toggles the door; `DOOR_RL` changes ~1.5 s later |
| Right rear sliding door | b2 = `0x08` | `0x08` | 0.2–0.4 s | toggles the door; `DOOR_RR` changes ~1.5 s later |

- **Sender is the KCU, not the gateway.** On each press 0x415 sends an extra event frame off
  its 200 ms cycle, and 0x430 follows ~13 ms later (also off-cycle). The CAN2 reader goes
  through the slower serial link and still sees it first. NM 0x721 goes active ~0.4 s after
  each key request, so 0x721 is probably the KCU.
- The same requests appear for the fob buttons, the door-handle request switch, and the
  **KCU auto re-lock** (15 s after an unlock with no door opened; manual BL-90).
- Left/right: matched against the door bits. `0x04` → `DOOR_RL`, `0x08` → `DOOR_RR`. The
  test order was open left, open right, close left, close right; opening takes ~1.5–2 s from
  the request, closing ~7 s.
- Repeated requests are byte-identical. **No counter, checksum or rolling code**: the key ID
  is checked inside the KCU, and only a plain command goes on CAN.

**Replay from the ESP32 works.** Firmware `K` command (`firmware/esp_can_slcan`, build
`kreq`): `KL`/`KU`/`KA`/`KB` send the exact 0x415 frame every 20 ms for 1 s (lock/unlock) or
0.3 s (doors). All four worked first time, with 0 transmit errors:

- `KL` at 3.016 s → 0x430 `10` at 3.030 s → `DOOR_LOCKED` = 1 at 3.291 s, one hazard flash.
- `KU` → `DOOR_LOCKED` = 0 at 3.29 s, three hazard flashes.
- `KA` / `KB` opened the left / right sliding door; sent again they closed them.
- The KCU's own idle 0x415 (zeros) sometimes overwrote ours for ~10 ms (0x430 flickers back
  to 0). The BCM acted on the first request anyway. This is why the frame is repeated.

**What a replay does not do.** The KCU drives the anti-theft horn **by wire** (to the horn
relay) and owns the alarm (armed state, flashing light on the front A/C panel); it only
sends the lock request to the BCM over CAN (BL-91). A replay bypasses the KCU, so:

- no horn chirp on lock/unlock (owner confirmed: the car locked without the usual chirp);
- the alarm is most likely **not armed** after a replayed lock (not checked on the panel).

**A replayed unlock does NOT disarm the alarm — confirmed 2026-12-21, `trace_kreq_KU_armed.csv`.**
The owner armed the car with the key, waited, then had the ESP32 send `KU`:

- `DOOR_LOCKED` → 0 at 3.38 s: the doors unlocked (hazards flashed 3 times), but the KCU did
  not react — its NM node 0x721 stayed asleep. The replayed request never reaches the KCU, so
  the armed state is untouched.
- A door was opened at ~6.85 s. The KCU woke (0x721 active at 7.75 s) and **the anti-theft
  horn sounded** (owner confirmed the alarm went off). On CAN the KCU sent a new code on
  0x415 byte1 = `0x70` (= lock 0x10 | unlock 0x60), repeated ~0.7 s and forwarded to CAN1
  0x430 = `0x70`, then a one-off 0x415 byte0 = `0x08`. The horn itself is wired, not on CAN.

**Consequence: unlocking over CAN is only safe when the car is NOT armed.** The smart key and
the door-handle request switch both arm the alarm when they lock. So after any normal lock
(key fob, door handle), a CAN `KU` + opening a door WILL set off the alarm. CAN unlock is only
clean after a CAN lock (`KL`), which never arms the alarm in the first place. There is no
CAN route to disarm; only the KCU (key fob / handle) can do that.

**No armed-state signal on CAN — checked 2026-12-21, `trace_arm_*`.** Recorded a key-arming:
disarmed baseline, then the owner closed all doors and locked with the key (arms the alarm),
then left it. The lock showed up as usual (0x415 `0x10`, `DOOR_LOCKED` → 1, and the KCU's NM
node 0x721 went active briefly — the one CAN difference from a CAN `KL` lock, which never
wakes the KCU). But **no ID carried an armed/disarmed bit**: in the awake window the frames
(0x420 `00 01 13 38`, 0x425 `00 04 05 07`) were identical to a non-armed CAN lock, nothing
toggled at ~1 Hz for the flashing panel light, and the bus then slept (NM sleep ~27 s) with
no further frames. So the armed state and its warning LED are KCU-internal: **the KCU drives
the centre-console armed LED directly (wired), not over CAN** (owner, 2026-12-21), the same
as the horn. An app cannot read "armed?" from CAN; the safe rule stays "only unlock a session
the app itself locked with `KL`".

**Tailgate: status is on CAN, the release is not — checked 2026-12-21, `trace_tailgate_*`.**
The tailgate is a manual lift-up hatch: press a button to release the latch, then lift it by
hand. Pressing the button and opening/closing it moved the open/closed status bits
(CAN1 0x420 b2.6 `DOOR_BACK_DOOR_STATUS` = CAN2 0x425 b1.0 `TAILGATE`; `RR_LOCK_ACTUATOR_STATUS`
also twitched), but **no request frame appeared on 0x415 or 0x430 the whole time**. So the
tailgate release button is wired to the BCM (like the interior lock switch), not a KCU CAN
request like the sliding doors. There is no replayable CAN command to unlock the tailgate;
only its open/closed state is readable.

## Why the steering angle needs about 5 km/h: the service manual explains it (2026-12-20)

Sources: `17-煞车控制系统BRC/ESC、TCS、BS系统/02_系统说明` (BRC-178), DTCs C1171–C1175 (BRC-408..433),
`05_ABS、ESC电气单元各端子与参考值`.

**The sensor** (I-32 on the steering column) is read by the ABS/ESC unit, not sent on CAN by
itself:

- **Signals:** two analog **0–5 V** signals, phase A (ESC pin 43) and phase B (pin 42), from two
  brushes (wipers) mounted **90° apart**. C1175 checks that the gap is 90 ± 16°.
- **Supply:** 5 V on pin 12; return on pin 33.
- **What the ESC gets from it:** the angle within one revolution, and the direction of rotation
  from the A/B relationship. It does **not** know which revolution the wheel is on.
- **Why that matters:** the wheel turns about 2.9 revolutions lock to lock, and nothing is stored
  across ignition off.

So at power-up the ESC knows the angle modulo one revolution but not the absolute angle. It reports
the placeholder (2880) with 0x380 b0 bit 7 = 1 until it has worked out the absolute angle from
the car's motion.

**Centring (C1171, BRC-178):**

- The absolute centre (0°) is found from the yaw-rate/lateral-acceleration sensor and the wheel
  speed sensors.
- It is normally learned within about 10 s of driving **straight on a level road at 10 km/h or
  more**.
- That is also the manual's calibration procedure after service: wheel straight, drive straight
  above 10 km/h for about 10 s.
- **When the DTC sets:** C1171 if the wheel still has not come back to centre after more than
  600 s above 40 km/h. C1172 if the offset of the learned centre exceeds 40°.

**Our logs show the same two stages:**

| Drive | Stage 1: value appears, flag still 1 | Stage 2: flag b0.7 clears |
|---|---|---|
| `speed` | 22.45 s at 5.6 km/h: 2880 → 1090 (−447.5°) | 27.19 s at 8.9 km/h (value 2869) |
| `steer2` | 98.89 s at 5.2 km/h: 2880 → 1848 (−258°) | 102.01 s at 8.2 km/h (value 2933) |

- **Stage 1, at about 5 km/h:** the ESC picks the revolution. It compares the path implied by the
  left/right wheel-speed difference and the yaw rate with the in-revolution angle. Stationary, both
  are zero, so the turn cannot be chosen. That is why the R gear alone does nothing.
- **Stage 2, at about 8–9 km/h, 3–5 s later:** the angle is confirmed (flag cleared). Fine
  centring continues above 10 km/h, driving straight.
- **The 5 km/h and 8–9 km/h thresholds are ESC calibration values.** We measured them; the manual
  only states the 10 km/h centring condition.
- **Consequences:**
  - Nothing on CAN, and no change to the car, can make the angle available before the car rolls.
    An app has to remember the last angle itself, as already planned.
  - The ESP32 firmware treats the angle as valid as soon as CAN2 0x405 leaves 2880, which is
    stage 1. CAN1 0x380 b0.7 is the stricter flag (stage 2).

## The removed box (owner, 2026-12-20)

- **What it is:** a black box under the driver seat, labelled **"Birdview ECU"**, i.e. the 360°
  camera ECU. With it removed, the original head unit shows a 360 system fault.
- **How it is wired:** to the THINK+ ECU, **not to CAN2** (owner, correcting an earlier note
  here). That matches the manual, where the surround-view module talks RS-485 to THINK+.
- **Consequences for these notes:**
  - "Surround-view box bus" and "the box's CAN connection" in older text are wrong.
  - Where the ESP32 taps CAN2 is to be confirmed.
  - NM node 0x723 is not the Birdview ECU.

## Reversing guidelines and the start-up steering angle: what the manuals say (2026-12-20)

Sources:
- 2011 Luxgen 7 (SUV, same electrics generation) `02_DI驾驶员信息系统.pdf`, Eagle View+, DI-129..137.
- CEO `27-照明系统LT/.../AFS` (LT-9, DTC-21).

- **The Birdview ECU** (Eagle View+ control module) **has no CAN connection.** Its only links to
  THINK+ are (DI-136):
  - **video:** NTSC/CVBS, Bird Video to THINK+ D7/D18;
  - **control:** RS-485, Birdview B19/B20/B9/B10 ↔ THINK+ A18/A5/A19/A6.
  So it cannot read the steering angle by itself.
- **The predicted path line:** in the rear single-camera view the head unit draws a 行车路径预测线
  that "changes with the steering-wheel angle" (DI-132/133). It also draws static distance lines
  (red 0–55 cm, yellow 56–100 cm, green 101–200 cm) and blue vehicle-width lines 251 cm apart.
  **No speed condition or start-up behaviour is documented.**
- **The only steering-angle source on the car is the ABS/ESC unit.** Its sensor signal goes
  through CAN and the gateway. The AFS headlamps get it the same way: ESC → CAN → gateway → a
  dedicated PWM line to the AFS ECU (LT DTC-21). AFS swivelling only works in a forward gear above
  10 km/h, and after the battery is reconnected it needs about 200 m of straight driving to
  re-zero.
- **Conclusion:**
  - Every consumer depends on the ESC angle: THINK+ / Birdview through CAN2, AFS through the
    gateway's PWM.
  - The ESC cannot know the absolute angle before the car moves (BRC-178, see above).
  - So on this car the path line **cannot follow the wheel from a fresh start until the car has
    rolled to about 5 km/h**, unless THINK+ remembers the last valid angle across ignition off.
    THINK+ is on the CAN2 list as awake in OFF too.
  - The manual does not say whether THINK+ remembers. So the 5 km/h wait is **normal for the ESC
    data**. Whether the original screen showed a frozen or straight line until then is not
    documented.
- **Owner, 2026-12-20:** the owner's manual presents the reversing guidelines as a *parking* aid,
  and the original Birdview system has no forward (front-camera) path line. When parking, the
  car has normally already driven above 5 km/h, so the angle is valid. The start-up gap only
  matters when reversing out of a space right after starting. No need to re-install the
  Birdview ECU to test this.
