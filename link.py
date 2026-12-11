"""SortSure Pi <-> ESP32 link, protocol v1 (Phase 3, 11 Dec 2026).

Frame:  $<BODY>*<CS>\n   CS = XOR of every byte between '$' and '*', two uppercase hex digits.
        '\r' is ignored. Lines longer than MAX_LINE are dropped.

ESP32 -> Pi
  REQ,<seq>,mass_g=<g>,metal=<0|1>,height_mm=<mm>     seq 1..9999, new seq for every request
  DASH,{json}                                          ignored by the Pi
Pi -> ESP32
  RES,<seq>,<CLASS>,<conf>     CLASS in WET DRY METAL EMPTY OTHER, conf 0.00..1.00, seq copied
  HB,<READY|NOMODEL|NOCAM|STALL>   every 1 s from its own thread

The ESP32 is the safety authority: it accepts a RES only for its outstanding seq, whitelists the
class, and treats a missing or non-READY heartbeat as "Pi not ready" (item -> residual).
"""
import threading
import time

CLASSES = ("WET", "DRY", "METAL", "EMPTY", "OTHER")
HB_STATES = ("READY", "NOMODEL", "NOCAM", "STALL")
MAX_LINE = 256
HB_PERIOD_S = 1.0
STALL_AFTER_S = 3.0          # main loop silent this long -> HB,STALL instead of READY


def checksum(body: str) -> str:
    cs = 0
    for b in body.encode("ascii"):
        cs ^= b
    return f"{cs:02X}"


def frame(body: str) -> bytes:
    if "$" in body or "*" in body or "\n" in body:
        raise ValueError("body may not contain $ * or newline")
    return f"${body}*{checksum(body)}\n".encode("ascii")


def unframe(raw: bytes):
    """Return the body of a valid frame, or None."""
    try:
        line = raw.decode("ascii").strip("\r\n")
    except UnicodeDecodeError:
        return None
    if len(line) > MAX_LINE or len(line) < 4 or line[0] != "$" or line[-3] != "*":
        return None
    body, cs = line[1:-3], line[-2:]
    if cs.upper() != cs or any(c not in "0123456789ABCDEF" for c in cs):
        return None
    return body if checksum(body) == cs else None


def parse_req(body: str):
    """REQ,<seq>,mass_g=..,metal=..,height_mm=..  ->  (seq, mass_g, metal, height_mm). Raises ValueError."""
    parts = body.split(",")
    if len(parts) != 5 or parts[0] != "REQ":
        raise ValueError("bad REQ field count")
    seq = int(parts[1])
    if not 1 <= seq <= 9999:
        raise ValueError("seq out of range")
    kv = dict(p.split("=", 1) for p in parts[2:])
    if set(kv) != {"mass_g", "metal", "height_mm"}:
        raise ValueError("bad REQ keys")
    mass, metal, height = float(kv["mass_g"]), int(kv["metal"]), float(kv["height_mm"])
    if metal not in (0, 1) or not (-1 <= mass <= 100000) or not (-1 <= height <= 10000):
        raise ValueError("REQ value out of range")
    return seq, mass, metal, height


def res_body(seq: int, cls: str, conf: float) -> str:
    if cls not in CLASSES:
        cls, conf = "OTHER", 0.0
    conf = min(1.0, max(0.0, float(conf)))
    return f"RES,{seq},{cls},{conf:.2f}"


class Link:
    """Owns the serial port. One writer lock; a heartbeat thread; a line reader with counters."""

    def __init__(self, ser):
        self.ser = ser
        self.wlock = threading.Lock()
        self.buf = b""
        self.state = "NOCAM"            # set by the main loop
        self.last_tick = time.monotonic()
        self.bad_frames = 0
        self.stale_reqs = 0
        self._stop = threading.Event()
        self._hb = threading.Thread(target=self._hb_loop, daemon=True)

    def start(self):
        self._hb.start()

    def stop(self):
        self._stop.set()

    def tick(self):
        """Main loop calls this every pass, so the heartbeat can tell it is alive."""
        self.last_tick = time.monotonic()

    def send(self, body: str):
        with self.wlock:
            self.ser.write(frame(body))

    def hb_state(self):
        if time.monotonic() - self.last_tick > STALL_AFTER_S:
            return "STALL"
        return self.state

    def _hb_loop(self):
        while not self._stop.is_set():
            try:
                self.send(f"HB,{self.hb_state()}")
            except Exception:
                pass                        # a dead port must not kill the thread
            self._stop.wait(HB_PERIOD_S)

    def read_bodies(self):
        """Read what is waiting (blocks up to the port timeout for the first byte).
        Returns the list of valid frame bodies; bad frames are counted and dropped."""
        chunk = self.ser.read(max(1, getattr(self.ser, "in_waiting", 0) or 1))
        if chunk:
            self.buf += chunk
        out = []
        while b"\n" in self.buf:
            raw, self.buf = self.buf.split(b"\n", 1)
            if not raw.strip(b"\r"):
                continue
            body = unframe(raw)
            if body is None:
                self.bad_frames += 1
            else:
                out.append(body)
        if len(self.buf) > MAX_LINE:        # garbage without newline
            self.buf = b""
            self.bad_frames += 1
        return out
