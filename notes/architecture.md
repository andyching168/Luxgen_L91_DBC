# Network architecture: CAN1, CAN2 and the systems that are not on CAN

Sources:
- The service manual's LAN chapter (2013 CEO, which shares the MPV electrics):
  `31-LAN系统LAN/CAN通讯系统/03_系统说明` (LAN-7..9), `04_简图` (LAN-10/11), `06_端子与参考值`,
  `10_终端电阻值检查`.
- Our captures, mainly `trace_steer2_*`, which starts in ACC and then starts the engine, so it
  shows which IDs exist in which ignition state.

Some sender assignments below are **inferred**: they come from the ignition-state table and from
the content of the message, not from unplugging modules. They are marked as such.

## Level 0: physical layout

```
                    OBD connector (I-20)
                   CAN1 11/3      CAN2 16/8   (manual's terminal numbers)
                      |              |
  ECM*  FECU  ABS/ESC  BCM  COLUMN-SW  A/C  TCM  METER*         THINK+  KCU  DVD  HMI  LDWS+
   |     |      |       |      |        |    |     |               |     |    |    |    |
 ==+=====+======+=======+======+========+====+=====+==  CAN1   ====+=====+====+====+====+==  CAN2
                         |   500 kbit/s                            |   500 kbit/s
                         +------------  GATEWAY ECU  --------------+   (R) ext. terminators x2
  * = 120 ohm terminator inside the module

  K-line (10.4 kbit/s, diagnostics only): ECM, AFS headlamp ECU, immobiliser ECU,
     left/right power sliding door units (PSDM), airbag module
  RS-485: THINK+ ECU <-> surround-view module, Night Vision+ ECU
  Plain wires: parking sensors -> THINK+ (CLK/DATA), lock switches/actuators <-> BCM
```

- **Both buses are high-speed CAN at 500 kbit/s.** The gateway does not convert speeds. It only
  filters what crosses between CAN1 and CAN2 (LAN-8).
- **CAN1 terminators** are inside the ECM and the instrument cluster.
- **CAN2 terminators** are two external resistors: one behind the dash above the BCM, one behind
  the dash cross-member near the right vent.
- **Both buses reach the OBD connector** (I-20). **Confirmed for CAN2:** the ESP32 reads CAN2 at the OBD port's CAN2 pins.
  - CAN1 is on terminals 11 (HI) and 3 (LO); CAN2 is on 16 (HI) and 8 (LO).
  - These are the manual's terminal numbers. They are probably counted from the wire side, which
    would put CAN1 on the standard pins 6/14 and CAN2 on the manufacturer pins 1/9.
  - **Unverified.** Check with a meter, battery disconnected: about 60 Ω between the two pins of a
    pair.
  - If CAN2 is really on the OBD port, it can be read there too, not only at the box connector.
- **Sleep:** all modules sleep 40 s after the following, in this order:
  1. Ignition OFF/ACC (CAN1) or OFF (CAN2).
  2. All doors closed.
  3. No button active.

## Level 1: CAN1 powertrain and chassis (ignition ON only)

The manual lists ECM, TCM, ABS or ABS/ESC and the A/C control as ON only. In `steer2`, these
IDs first appear at engine start (22.5–23.0 s), together with NM nodes 0x708, 0x709, 0x70A and 0x70C.

| Module | IDs (inferred sender) | What we decode |
|---|---|---|
| ECM | 0x316, 0x329, 0x335 | Engine rpm; coolant, pedal demand; accelerator pedal, fuel level |
| TCM | 0x340 | Transmission gear, lever position (P/N/D/R) |
| ABS/ESC | 0x350, 0x360, 0x370, 0x380, 0x38A | Vehicle speed, brake; four wheel speeds; steering angle and yaw rate; second set of speeds |
| A/C control | 0x460, 0x520 | Set temperatures, outside temperature; AUTO, A/C, mode, blowers, intake |

- **Steering angle and yaw are in the ESC group.** On ESC cars the angle sensor reports through the
  ESC. That fits its behaviour: the value is held at 2880 until the car first reaches about
  5 km/h, which looks like the sensor relearning centre on every start.
- OBD-II answers come back on 0x7E8 (ECM) and 0x7E9 (probably TCM).

## Level 2: CAN1 body (OFF / ACC / ON)

The manual lists the cluster, BCM, COLUMN SW ECU (light/wiper stalk module), FECU (front control
module) and the gateway as active in OFF, ACC and ON. In `steer2` these IDs are already there in
ACC, with NM nodes 0x701 to 0x704:

| Module | IDs | What we decode | Confidence |
|---|---|---|---|
| COLUMN SW ECU | 0x410 | Turn stalk, light switch, wipers | High: it is exactly the stalk module's inputs |
| BCM | 0x420 | Door switches, indicator lamps, rear fog, AUTO lights, door-lock state, rear sliding-door lock actuator status | High: these match the BCM inputs in BL-32 |
| FECU | 0x440 | Exterior lamps actually on (position, low, high, front fog) | Medium: inferred, the FECU drives the front lamps |
| Instrument cluster | 0x450 | Driver seatbelt, parking brake, odometer, trip A/B | Medium: inferred from the contents |
| ? | 0x430, 0x510 | 0x430 b1.6 changes with the driver door / ACC; 0x510 unknown | — |
| Gateway (probably) | 0x700 | NM master; b2-3 = node bitmap | Medium: it is the only module on both buses, and CAN2 has a master on 0x720 |

**NM count check:**
- 4 nodes answer in ACC (0x701-0x704) and 4 more join at engine start (0x708, 0x709, 0x70A, 0x70C).
- Add the master and that makes **9**, the same number as the manual's CAN1 module list
  (ABS/ESC, A/C, cluster, BCM, COLUMN SW, ECM, FECU, gateway, TCM).
- Which node number belongs to which module is not known yet.

## Level 3: the gateway, CAN1 to CAN2

The gateway repackages CAN1 data for the CAN2 modules. Every CAN2 data message we decoded so far is a
copy of CAN1 data, so CAN1 is a superset:

| CAN2 | Built from CAN1 |
|---|---|
| 0x405 | Speed and steering angle and yaw (ABS/ESC 0x360/0x380), gear (TCM 0x340), brake (0x360), indicator lamps (BCM 0x420), turn stalk (COLUMN SW 0x410) |
| 0x415 | **Not a gateway message:** the KCU sends it, and the gateway copies it the other way, into CAN1 0x430 byte0 (smart-key requests, 2026-12-21) |
| 0x425 | Doors, door-lock state, rear lock actuator status (BCM 0x420); lamps (0x440); front set temperature, mode, fan, intake (A/C) |
| 0x465 | Engine rpm (ECM 0x316), odometer (cluster 0x450) |
| 0x435, 0x495 | Constant so far |

- **Not forwarded to CAN2:** rear set temperature, outside temperature, A/C and AUTO, seatbelt,
  parking brake, trip meters, front fog, wheel speeds, pedal.
- **With ignition OFF or ACC**, 0x405 carries `FFFF...` placeholders. The gateway is awake, but
  the ABS/ESC and TCM are asleep.

## Level 4: CAN2 infotainment and telematics

The manual's CAN2 modules:

| Module | Awake in |
|---|---|
| THINK+ ECU (telematics/display controller) | OFF, ACC, ON |
| KCU (keyless control, smart-key cars) | OFF, ACC, ON |
| DVD head unit | ACC, ON |
| HMI (centre control panel) | ACC, ON |
| LDWS+ ECU (lane departure) | ON |
| Gateway | always |
| On SWITCH BOX cars: SWITCH BOX and DVB-TV instead of some of these | — |

| CAN2 ID | Sender | Notes |
|---|---|---|
| 0x415 | **KCU** (confirmed 2026-12-21) | Smart-key lock/unlock and sliding-door requests; the gateway copies them to CAN1 0x430 |
| 0x475 | **HMI** (inferred) | Centre-console button panel and steering-wheel buttons |
| 0x720 | Gateway (probably) | NM master; bitmap 0x17/0x01 = nodes 0, 1, 2, 4, 8 |
| 0x721, 0x722 | 0x721 probably **KCU** (goes active ~0.4 s after each key request); 0x722 ? | Present in OFF/ACC: two of THINK+ / KCU / DVD / HMI |
| 0x724, 0x728 | ? | Join at ignition ON (with 0x475), so the HMI is likely one of them |
| 0x723 | missing | Unknown (not the Birdview ECU, which is not on CAN2) |

### The removed box, and the open ACK question

- **The removed box is the "Birdview ECU"** (owner, 2026-12-20): black, under the driver seat.
  The head unit now reports a 360 system fault.
- **It is connected to the THINK+ ECU, not to CAN2.** That matches the manual: the surround-view
  module talks RS-485 to THINK+.
- **The ESP32 taps CAN2 at the OBD connector's CAN2 pins** (owner, 2026-12-20), not at the box.
- **The ACK observation needs a second look.** We saw that a listen-only reader receives nothing
  without the ESP32 ACKing. But NM nodes 0x721, 0x722, 0x724 and 0x728 answer, and any working
  node on the same wires would ACK.
  - It is the same wire, so the THINK+/KCU/DVD/HMI nodes should ACK. Possible explanations:
    - That earlier test happened while those modules were asleep, for example ignition OFF
      with only the gateway awake.
    - It was an ESP32 configuration problem.
  - Re-test: switch the ESP32 to listen-only (`A0`) with ignition ON and check that frames
    still arrive.

## Level 5: not on CAN

| System | How it talks | What it means for us |
|---|---|---|
| Parking sensors | Module under the driver seat, two-wire CLK/DATA (0–10 V) to THINK+ | Needs the edge probe (`firmware/esp32_sonar_probe`), see `can2_vs_can1.md` |
| Lock/unlock requests | Lock switch, key cylinder and the plain remote module are wired into the BCM; the BCM drives the actuators directly | No CAN command for these. **But the smart key's requests (KCU) do go over CAN: CAN2 0x415 → CAN1 0x430, found and replayed 2026-12-21**, see below. Lock *state* is `DOOR_LOCKED` in BCM 0x420 |
| Power sliding doors | PSDM left/right on K-line; lock actuator status wired into the BCM | We see the sliding doors only through the BCM bits |
| AFS headlamps, immobiliser, airbag | K-line diagnostics only | Crash unlock: airbag → BCM, then BCM → THINK+ over CAN (not observed) |
| Surround view, Night Vision+ | RS-485 to THINK+ | Not visible on CAN |

## Not decoded yet: what the manuals say travels on CAN (2026-12-20)

Sources: every sentence in the CEO manual set that says a signal goes "經由/透過 CAN". The list is
ordered by usefulness. "Seen" means bits we have but haven't identified yet.

| # | Signal (manual) | From → to | Bus | Status / how to test |
|---|---|---|---|---|
| 1 | **Smart-key lock / unlock requests** (this car is push-start with a smart key, owner 2026-12-20, so the KCU is fitted) (KCU checks the key ID, then sends lock or unlock to the BCM over CAN). Also **sliding-door open/close requests** KCU → BCM → PSDM | KCU → BCM | CAN2 → gateway → CAN1 | **Found and replayed (2026-12-21).** CAN2 0x415 b1 `0x10` lock / `0x60` unlock, b2 `0x04` left / `0x08` right sliding door → CAN1 0x430 b0. No counter or checksum; the ESP32 `K` command locked, unlocked and opened/closed both sliding doors. The KCU's horn chirp and alarm are wired/internal and not triggered by a replay. Details in `can2_vs_can1.md`. |
| 2 | Cluster warning lamps sent over CAN: ABS, ESC, slip (ESC/TCS active, flashing), brake system, low fuel (< about 15 L), SERV (TCM fault), CRUISE, snow mode | ABS/ESC, ECM, TCM → cluster | CAN1 | Not found. Most stay off in normal driving. Bulb check at ignition ON lights all of them for a moment, so diff the first seconds after ON. Snow mode: press its switch. Slip: wheelspin on a loose surface. |
| 3 | Cruise control state (CRUISE lamp; set speed?) | ECM → cluster | CAN1 | Not captured. Needs a drive with cruise on (above about 40 km/h). |
| 4 | Lateral acceleration (ESC's yaw/lateral-g sensor) | ESC | CAN1 | Candidate **0x380 b6**: correlation +0.68 with yaw × speed in both drives, but it only moved 194–196 because the parking-lot lateral g was under 0.7 m/s². Needs faster cornering. |
| 5 | Brake master-cylinder pressure (ESC input) | ESC | CAN1? | Not found. Only the on/off bit (0x360 bit 42) correlates. It may not be broadcast. |
| 6 | Column switch requests: front washer, wiper intermittent setting, rear wiper and rear washer (CSW → BCM), headlamp washer (CSW → FECU) | CSW | CAN1 | Front wipers are in 0x410. Test: operate rear wiper, rear washer, front washer and the intermittent dial while parked. |
| 7 | Torque requests: TCM → ECM during shifts and kick-down; ESC → ECM for TCS/ESC | TCM/ESC → ECM | CAN1 | Not decoded. Not useful for an app. |
| 8 | TCM P/N state used by the BCM (it feeds the parking-sensor module and the sliding doors) | TCM → BCM | CAN1 | Covered by the gear lever in 0x340. |
| 9 | Brake switch to the KCU (push start) | → KCU | CAN2 | Probably the same as 0x405 BRAKE_PRESSED. |
| 10 | Crash signal (airbag → BCM, then BCM → THINK+ for the emergency call and crash unlock) | BCM → THINK+ | CAN1 → CAN2 | Cannot be tested. |
| 11 | Head-unit side of CAN2: THINK+, DVD, HMI, LDWS+ messages | CAN2 modules | CAN2 | Only 0x475 (HMI) is known. 0x435 and 0x495 are constant, and 0x415 is now known to be the KCU's request message. Test: use the head-unit menus, media and navigation while recording CAN2. |

**Not on CAN** (hard-wired into the cluster, per its terminal table): the MIL (engine/transmission
lamp), SRS, charging and AFS warning lamps. The coolant, fuel and tachometer values reach the
cluster from the ECM over CAN; we already decode those in 0x316/0x329/0x335.
