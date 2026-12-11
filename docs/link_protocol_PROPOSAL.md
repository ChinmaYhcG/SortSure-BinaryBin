# SortSure Pi <-> ESP32 link protocol — PROPOSAL (not approved)

Status: PROPOSAL, 8 Dec 2026. Builds on the existing REQ/RES/DASH text lines in SortSure_esp32.ino and pi_vision.py (repo Suhas-3345/SortSure, commit d03c3f0). Physical link CONFIRMED working: 115200 8N1, 200/200 echo, RTT 4.7 ms.
Update 8 Dec: decisions taken (XOR-8, HB 1 s / 3 s, immediate residual when the Pi is not ready, fix decide() + seq now). See docs/pi_workstream_log.md, Phase 3. Code not yet written.

## Problems found in the current firmware (CONFIRMED by reading the code)
1. Corrupted or unknown class goes to DRY. decide() only special-cases "OTH"; any other string (e.g. a garbled "PXT") with conf >= 0.85 and metal=0 returns S_DRY.
2. Stale replies are accepted. No request ID: a late RES from a timed-out cycle arriving during the next item's wait is applied to the wrong item.
3. Degraded mode never recovers. piDegraded is cleared only inside handleDecisionLine(), but in degraded mode startCycle() never sends REQ, so no RES can arrive. Stays degraded until reboot.
4. No checksum: a flipped digit in conf (0.55 -> 0.95) changes the route.
5. Pi death is detected only by an 8 s timeout per item.

## Frame
`$<BODY>*<CS>\n`
- `$` start, `*` then 2 uppercase hex digits = XOR of all bytes between `$` and `*` (NMEA style). Line ends `\n` (ESP32 println's `\r` is ignored).
- Max line 80 bytes (ESP32 readLine limit). DASH (ESP32 -> Pi only) may be longer; Pi accepts up to 256.
- Any line failing start char, checksum, field count or field ranges is dropped and counted (link_err).

Examples (checksums computed):
- `$REQ,42,mass_g=120,metal=0,height_mm=85*76`
- `$RES,42,PET,0.91*39`
- `$HB,READY*6D`

## Messages
ESP32 -> Pi
- `REQ,<seq>,mass_g=<g>,metal=<0|1>,height_mm=<mm>` — seq 1..9999, wraps; new seq for every REQ including the mid-confidence retry.
- `DASH,{json}` — every 10 s (unchanged content, now framed).

Pi -> ESP32
- `RES,<seq>,<CLASS>,<conf>` — CLASS in {ORG,PET,CAN,PAP,OTH}; conf 0.00-1.00, 2 decimals; seq copied from the REQ. Exactly one RES per REQ. Any Pi-side failure -> `RES,<seq>,OTH,0.00` (existing safe default).
  (Class list to be replaced by WET/DRY/METAL/EMPTY/OTHER per the 8 Dec decision.)
- `HB,<READY|NOMODEL|NOCAM>` — every 1000 ms. READY = camera opened and model loaded.

## ESP32 rules (safety authority)
- Accept RES only if state == WAIT_DECISION and seq == outstanding seq; otherwise drop + EVENT,stale_res.
- Whitelist: CLASS not in the allowed names, or conf outside [0,1] -> treat as OTH -> residual. (Fixes problem 1.)
- Pi alive = valid HB within the last 3000 ms. Pi ready = alive and last HB == READY.
- Item arrives and Pi not ready -> no REQ, route residual immediately, EVENT,pi_offline (no 8 s wait).
- REQ sent, no valid RES within DECISION_TIMEOUT_MS -> residual (unchanged). Keep 8000 ms until Phase 5 measures capture + inference time; then set to measured worst case + 1000 ms.
- Degraded mode = Pi not ready. Recovers automatically after 3 consecutive READY heartbeats. Replaces "3 timeouts -> degraded until reboot". (Fixes problem 3.)
- Link loss after the route is chosen: Pi not involved; ESP32 completes or locks out on its own sensors.

## Pi rules
- Drop lines with bad frame/checksum; count them in the log.
- Answer each valid REQ once, with its seq. Process sequentially.
- Send HB NOMODEL / NOCAM until ready; never send READY without a loaded model and an open camera.
- No REQ or DASH from the ESP32 for > 15 s: log only. The Pi takes no action because it controls nothing.

## Safety authority
ESP32 only. A Pi message can only choose among bins for an item the ESP32 has already detected and measured. It cannot start a cycle, move the chute, open the door or bypass an interlock. The cover interlock cuts A4988 /EN and servo +5 V in hardware, independent of both processors. Any link fault -> residual. Worst case from a corrupted message that still passes the checksum: wrong bin (purity loss), not unsafe motion.

## Weak points of this proposal
- XOR-8 catches all single-bit errors but misses some multi-byte errors. CRC-8 is stronger (~10 more lines per side). Range/whitelist checks are the second layer.
- The protocol cannot protect against an ESP32 hang mid-motion. The firmware has no watchdog (project record); enabling the ESP32 task watchdog is a separate fix (core 3.x API: verify).
- Hand beam is firmware-only (project record); unrelated to the link but part of the safety story.
