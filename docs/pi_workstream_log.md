# SortSure — Raspberry Pi workstream log

Scope: Pi = vision only, never drives an actuator. ESP32 owns all real-time IO and safety. Link = UART 115200 8N1, 3.3 V.

## Phase 1 — Pi setup: PASSED (8 Dec 2026)
- [CONFIRMED] Board: Raspberry Pi 4 Model B Rev 1.1, 4 GB (3.7 Gi), revision c03111.
- [CONFIRMED] OS: Raspberry Pi OS Lite 64-bit, Debian 13 trixie, kernel 6.18.65+rpt-rpi-v8, aarch64. Flashed with Raspberry Pi Imager 2.0.12.
- [CONFIRMED] Python 3.13.5; pyserial 3.5 (apt python3-serial).
- [CONFIRMED] Hostname `SortSure` (reach as `sortsure.local`), user `sortsure`, SSH over phone hotspot. Wi-Fi country IN.
- [CONFIRMED] microSD 32 GB (31.9 GB partition), 24 GB free after install.
- [CONFIRMED] Camera detected: imx708 = standard Camera Module 3 (not NoIR, not Wide). Ribbon OK.
- [CONFIRMED] Config: `/boot/firmware/config.txt` — added `enable_uart=1`, `dtoverlay=disable-bt` (under `[all]`). `console=serial0,115200` removed from `/boot/firmware/cmdline.txt`. Backups `*.bak-1208`.
- [CONFIRMED] Result: `/dev/serial0 -> ttyAMA0` (PL011 rev3), only `console=tty1`, serial-getty inactive, user in `dialout`.
- [CONFIRMED] `throttled=0x0` at idle and during continuous camera capture (9 Dec).
- [CONFIRMED] 11 Dec: second Wi-Fi profile `second-wifi` (Act_HC, WPA2, autoconnect priority 10) added with nmcli; phone hotspot kept as fallback.

## ESP32 identity
- [CONFIRMED] Chip ESP32-D0WD-V3 rev 3.1; USB bridge Silicon Labs CP210x (COM9 on the laptop); Arduino IDE 2.3.10, esp32 core 3.3.12, esptool 5.3.1.
- [CONFIRMED] No PSRAM (PSRAM ID read error with PSRAM enabled) + module length ~25 mm => WROOM-32 class. GPIO16/17 free for the Pi UART. Keep Tools > PSRAM = Disabled.

## Phase 2 — UART link: PASSED (8 Dec 2026)
- [CONFIRMED] Pi loopback pin 8<->10: short message + 4096/4096 random bytes PASS (13:40). Baseline without jumper FAIL as expected.
- [CONFIRMED] ESP32 Serial2 loopback GPIO17->GPIO16: short + 1024/1024 PASS; baseline without jumper FAIL.
- [CONFIRMED] Pi <-> ESP32 echo: 200/200 ok, 0 lost, 0 bad, RTT 4.7 ms avg (max 4.8), two runs 17:46:04 and 17:46:07. Logs on the Pi: `~/sortsure_logs/phase2_loopback.txt`, `~/sortsure_logs/phase2_echo.txt`.
- Wiring used: Pi pin 8 -> R1 470 ohm -> ESP32 G16; ESP32 G17 -> R2 470 ohm -> Pi pin 10; Pi pin 6 -> ESP32 GND direct.
- Fault found: the breadboard joined the TX and RX paths (Pi heard its own data, ESP32 got nothing). Fixed by removing the breadboard from the link (resistor legs held in female jumper ends).

## Phase 3 — Link protocol: decisions taken (8 Dec), code NOT written
- See `claude/link_protocol_PROPOSAL.md`. Approved: XOR-8 checksum; heartbeat 1 s / lost after 3 s on its own Pi thread; Pi not ready -> immediate residual; fix decide() whitelist + seq check now.
- Minimum set agreed: framing + XOR-8, seq check, class/conf whitelist, pollLink() in blocking waits + 1024 B RX buffer, Pi HB thread with main-loop progress check, ESP32 HB handling, HX711 per-sample guard, watchdog with RTC reset counter (fed at progress points only), BUSY limit above 8000 ms until inference is measured, Pi drops stale REQs.
- [CONFIRMED from code] all firmware waits are blocking; setup() tares HX711 at boot (no stored offset); VL53L1X timeout already set (200 ms).
- Deferred: recovery hysteresis, CAMFAIL idle check, boot tray check (stored tare offset, +/-40 g window, NVS write only on TARE/CAL).

## Phase 4 — Camera + dataset tooling: pipeline test PASSED (9-10 Dec)
- [CONFIRMED] picamera2 0.3.39, autofocus_cycle available.
- Tools: `collect.py` v3 (two-step calibrate, locked focus/exposure/gain/AWB, item ids, manifest, auto capture, drop, pack); `pi_vision.py` patched to apply the same lock (`run --lock`). `ring_light.ino` written for the WS2812 ring (not yet run: no soldering at home).
- Decisions [CONFIRMED by user]: classes WET / DRY / METAL / EMPTY / OTHER; soiled items -> OTHER; light = WS2812 ring the team owns (Lighting sheet must be redrawn, firmware needs NeoPixel code); framing deferred to the real dustbin build.
- Pipeline test (side view, phone torch, NOT for training): dist 31 cm, LensPosition 2.53 (af_ok false: AF locked on the background), exposure 47 ms, gain 2.0. After review: WET 18 images (2 items), EMPTY 20. Dropped: WET-01 (mislabelled earbuds case) and 2 shots with a hand.
- Lessons for the real capture: rigid rig (camera moved mid-session), move the item every shot (many near-duplicates), one physical object per item id (tomato likely reused across WET-02/03), real waste only, nothing else in frame.
- Evidence: local git repo on the Pi `~/sortsure_repo` (commits 12c2c64, dfcae04, 10 Dec): scripts, Phase 2 logs, config diffs, apt install log, manifest, session logs. Sessions now recorded with `script` into `~/sortsure_logs/`.

## Open weak points
- Bench UART wiring is not demo-grade; solder on perfboard and re-run echo.py.
- Firmware still expects ORG/PET/CAN/PAP/OTH and sends unknown classes to DRY: do not run the new pi_vision.py against it for real sorting until the firmware class names change (Phase 3).
- Where the confidence/fusion rule lives (Pi vs ESP32) is undecided; fusion rules UNKNOWN.
- Pretrained ImageNet weights vs the competition AI rule: UNRESOLVED, ask the organisers.
- Pi Wi-Fi joins are intermittent (cause unknown); sortsure.local does not resolve on Act_HC: use the IP (192.168.0.5 on 11 Dec, can change).
- pi_vision.py must auto-start at boot (systemd) so the demo does not depend on Wi-Fi/SSH.
- 3.3 V data into the WS2812 ring untested; PWM banding possible at brightness 64/255.
- Stepper arrives ~12 Dec (cut-line date); cut-line decision (2-outlet trapdoor vs stepper chute) still open.
- Repo write access (Suhas) still blocked; local repo branch is `master`.

## Phase 5 — Inference (started 11 Dec)
### 5.1 Timing: PASSED (11 Dec)
- [CONFIRMED] Runtime ai-edge-litert 2.4.1 in `~/sortsure_venv` (venv with --system-site-packages so picamera2 stays visible); libcamera v0.8.0.
- [CONFIRMED] 4 untrained MobileNetV2 models (160/224, float/int8), 100 cycles each, 2 runs, throttled=0x0, max 52 C. Total median 121 ms (run 1) / 134 ms (run 2), worst 180 ms. Inference 14-34 ms. The loop is capture-bound (waits for the next camera frame); run-to-run difference came from capture (auto exposure, light).
- Evidence: `timing_results.csv`, commits on the Pi repo; runtime_versions.txt commit 767805f.
### 5.2 Decisions [CONFIRMED by user, 11 Dec]
- Input 224x224; float32 model (int8 saves ~18 ms that the camera-bound loop cannot use); DECISION_TIMEOUT 8000 -> 2000 ms PROVISIONAL until the end-to-end test (5.8).
### 5.3 pi_vision.py classes: PASSED offline (11 Dec)
- Classes WET/DRY/METAL/EMPTY/OTHER, safe default OTHER, labels.txt checks (duplicates, output count, subset allowed), optional --min-conf (default off), ms timestamps on saved images. 13/13 offline tests (`pi/test_pv.py`). sha256 004b9acf...
### 5.4 Training setup: PASSED (11 Dec)
- [CONFIRMED] Laptop: Python 3.12 venv `D:\MIT\Sortsure_full\.venv_train`, TensorFlow 2.22.0, numpy 2.5.5, Pillow 13.0.0 (laptop default Python 3.14.7 left alone).
- `pi/train.py`: split by physical item (needs >= 3 items per class; --smoke allows a leaky by-image split for pipeline tests), MobileNetV2 224 with ImageNet weights, preprocessing identical to pi_vision.predict (RGB, PIL resize, /255; [-1,1] scaling inside the model), float tflite export, tflite-vs-keras check, report.json / split.csv / predictions.csv.
- Smoke run models/20261211_113406: 100% on a LEAKY split (meaningless); tflite vs keras diff 1.2e-06. The laptop-trained model loaded and ran on the Pi via ai-edge-litert 2.4.1 (one capture + predict 133 ms).
### Next
- 5.5 real dataset: blocked on the dustbin rig + soldered ring light (lab from Mon 14 Dec = feature-freeze day).
- Meanwhile: Phase 3 protocol code (incl. firmware class names), sensor bench tests, systemd auto-start for pi_vision.
