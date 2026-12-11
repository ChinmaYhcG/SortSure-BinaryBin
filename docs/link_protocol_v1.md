# SortSure link protocol v1 (11 Dec 2026)

Replaces `link_protocol_PROPOSAL.md` (8 Dec). Decisions taken 8–11 Dec: XOR-8 checksum, heartbeat 1 s / lost after 3 s, Pi not ready → immediate residual, seq check and class whitelist on the ESP32, DECISION_TIMEOUT 2000 ms (provisional, from Phase 5.1 timing).

## Frame
`$<BODY>*<CS>\n`. CS = XOR of the body bytes, two uppercase hex digits. A trailing `\r` is ignored. Max line 255 bytes. Example: `$REQ,42,mass_g=120,metal=0,height_mm=85*76`.

## Messages
| Direction | Body | Rules |
|---|---|---|
| ESP32 → Pi | `REQ,<seq>,mass_g=<g>,metal=<0\|1>,height_mm=<mm>` | seq 1..9999, wraps; new seq for every request, including the mid-confidence retry |
| ESP32 → Pi | `DASH,{json}` | ignored by the Pi |
| Pi → ESP32 | `RES,<seq>,<CLASS>,<conf>` | CLASS ∈ WET DRY METAL EMPTY OTHER; conf `d.dd` in 0..1; seq copied; any Pi failure → `OTHER,0.00` |
| Pi → ESP32 | `HB,<READY\|NOMODEL\|NOCAM\|STALL>` | every 1 s from its own thread; READY only with camera open and model loaded; STALL if the Pi main loop has not run for 3 s |

## ESP32 rules (safety authority)
- Accept RES only while waiting and only for the outstanding seq; otherwise count `stale_res` and drop.
- RES with an unknown class, bad conf format or conf outside 0..1 is rejected (item times out → residual).
- Pi alive = valid HB within 3000 ms. Pi ready = alive and 3 consecutive READY heartbeats.
- Item arrives and Pi not ready → residual at once, no request.
- No valid RES within DECISION_TIMEOUT_MS (2000, provisional) → residual.
- `pollLink()` never blocks and must be called inside every wait; Serial2 RX buffer 1024 bytes.

## Pi rules
- Drop bad frames and count them.
- Several REQs queued → answer the older ones `OTHER,0.00`, classify only the newest.
- REQ with a readable seq but bad fields → `RES,<seq>,OTHER,0.00`. No readable seq → no answer (ESP32 times out).

## Not in v1 (still to do in the main firmware)
Watchdog with reset counter, HX711 per-sample guard, the decision rules (UNKNOWN; `link_test` uses a provisional copy of the old thresholds), routing to the chosen mechanism.

## Tests
- Pi side: `pi/test_link.py`, 28/28 offline (unit + pseudo-serial integration, fake camera).
- ESP32 helpers: `sortsure_link.h` unit-tested with g++ (11/11); frames byte-identical to the Python side.
- Not yet: compiled for the ESP32, run on hardware.
