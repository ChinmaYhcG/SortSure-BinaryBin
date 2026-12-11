# SortSure — automatic waste-segregation station

Team **BinaryBin**, Manipal Institute of Technology Bengaluru.
Vishwakarma Awards 2026-27 · Sustainable Cities › Waste Management & Circular Economy Hardware.

An item is dropped in. A Raspberry Pi 4B camera classifies it, an ESP32 checks weight, metal and height,
and the item is routed to a WET, DRY or METAL bin. Anything uncertain goes to a residual bin.

- **Raspberry Pi 4B:** vision only (camera, classification). It never drives an actuator.
- **ESP32:** all real-time IO and safety (sensors, motors, interlocks, final routing).
- **Link:** UART 115200 8N1, 3.3 V.

## Status (11 Dec 2026)

This is a prototype in progress, **not** a finished, working machine.

| Area | Status | Evidence |
|---|---|---|
| Pi setup, camera, UART enabled | Done | `pi-evidence` branch: logs, config diffs |
| Pi ↔ ESP32 UART link (jumper wires) | Tested | echo test 200/200, 4.7 ms round trip |
| Camera capture + locked-camera dataset tool | Done | `pi/collect.py`, `dataset/` (pipeline test only) |
| Inference timing on the Pi | Measured | `pi/timing/timing_results.csv` (121–134 ms per cycle) |
| Training pipeline (laptop → Pi) | Working | `pi/train.py`; smoke model ran on the Pi |
| Real training dataset | Not started | needs the dustbin rig + ring light |
| Sensors, motors, mechanism | Not tested on hardware | — |
| Link protocol (checksums, heartbeat) | Designed, not coded | `docs/link_protocol_PROPOSAL.md` |
| KiCad schematic | Power sheet done; others in progress | `KiCAD/sortsure_final/` |

The images in `dataset/` are a **pipeline test** (side view, phone torch, 2 WET items, 1 EMPTY scene).
They are not the training set and no accuracy claim is made from them.

## Layout

| Path | What |
|---|---|
| `pi/` | Pi scripts: `pi_vision.py` (vision node), `collect.py` (dataset capture), `train.py` (laptop training), `test_pv.py` (offline tests), UART test scripts, `timing/` |
| `firmware/` | ESP32 sketches: main firmware, UART echo test, WS2812 ring-light test |
| `KiCAD/sortsure_final/` | KiCad 10 schematic |
| `dataset/` | pipeline-test images + `manifest.csv` + camera lock file |
| `docs/` | workstream log, protocol proposal, diagrams, the original October README |

Branch **`pi-evidence`** holds the Raspberry Pi's own git history (8–11 Dec 2026) with test logs
and session recordings.

## Known issues

- The ESP32 firmware still uses the old class names (ORG/PET/CAN/PAP/OTH) and sends unknown
  classes to DRY. The Pi now uses WET/DRY/METAL/EMPTY/OTHER. Do not run them together for real
  sorting until the firmware is updated.
- The original firmware and `pi_vision.py` were written in October and only simulated (Wokwi).
  Simulation is not hardware evidence.

## AI assistance disclosure

Parts of this repository were drafted with an AI assistant (Claude, by Anthropic) and then run,
tested and reviewed by the team: the Pi scripts in `pi/` (including `collect.py`, `train.py`,
`timing/`, `test_pv.py` and the changes to `pi_vision.py`), the test sketches in `firmware/`,
the documents in `docs/` (including the diagrams) and this README. All test results quoted here
come from runs on our own hardware; the raw logs are in the `pi-evidence` branch.
The vision model uses MobileNetV2 with ImageNet pretrained weights (Keras).
