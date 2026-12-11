import os, pty, subprocess, sys, time, shutil, tty
sys.path.insert(0, "/home/claude/p53")
from link import checksum, frame, unframe, parse_req, res_body, CLASSES
R = []
def ok(name, c): R.append((name, c)); print(("PASS " if c else "FAIL ") + name)

# --- unit ---
ok("frame round trip", unframe(frame("REQ,42,mass_g=120,metal=0,height_mm=85")) == "REQ,42,mass_g=120,metal=0,height_mm=85")
ok("CRLF accepted", unframe(b"$HB,READY*" + checksum("HB,READY").encode() + b"\r") == "HB,READY")
ok("bad checksum rejected", unframe(b"$HB,READY*00") is None)
ok("lowercase hex rejected", unframe(("$RES,1,WET,0.50*" + checksum("RES,1,WET,0.50").lower()).encode()) is None or checksum("RES,1,WET,0.50").lower() == checksum("RES,1,WET,0.50"))
ok("missing $ rejected", unframe(b"HB,READY*" + checksum("HB,READY").encode()) is None)
ok("too long rejected", unframe(frame("X" * 300)) is None)
ok("parse REQ", parse_req("REQ,42,mass_g=120,metal=0,height_mm=85") == (42, 120.0, 0, 85.0))
for bad in ["REQ,0,mass_g=1,metal=0,height_mm=1", "REQ,10000,mass_g=1,metal=0,height_mm=1", "REQ,5,mass_g=1,metal=2,height_mm=1", "REQ,5,mass_g=1,metal=0", "REQ,5,mass=1,metal=0,height_mm=1", "REQ,x,mass_g=1,metal=0,height_mm=1"]:
    try: parse_req(bad); ok("reject " + bad, False)
    except ValueError: ok("reject " + bad, True)
ok("RES unknown class -> OTHER 0.00", res_body(3, "PET", 0.9) == "RES,3,OTHER,0.00")
ok("RES conf clamped", res_body(3, "WET", 1.7) == "RES,3,WET,1.00")

# --- integration over a pseudo-terminal ---
def session(mode, model=True):
    for f in ("model.tflite", "labels.txt"):
        if os.path.exists(f): os.remove(f)
    if model:
        shutil.copy("/home/claude/p51/mnv2_224_f32.tflite", "model.tflite")
        open("labels.txt", "w").write("\n".join(CLASSES) + "\n")
    m, s = pty.openpty(); tty.setraw(m); tty.setraw(s)
    p = subprocess.Popen(["/home/claude/p51/venv/bin/python", "harness_pv.py", os.ttyname(s), mode], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    os.set_blocking(m, False)
    return p, m
def collect(m, secs):
    end, buf = time.time() + secs, b""
    while time.time() < end:
        try: buf += os.read(m, 4096)
        except BlockingIOError: time.sleep(0.02)
    return [unframe(l) for l in buf.split(b"\n") if l.strip()]
def stop(p):
    p.kill(); out = p.communicate()[0].decode(errors="ignore"); return out

p, m = session("ok")
lines = collect(m, 8)  # model load + camera
hbs = [l for l in lines if l and l.startswith("HB,")]
ok("valid heartbeats only (no bad frames from Pi)", None not in lines)
ok("HB,READY with camera + model", hbs and hbs[-1] == "HB,READY")
os.write(m, frame("REQ,7,mass_g=120,metal=0,height_mm=85"))
res = [l for l in collect(m, 3) if l and l.startswith("RES,")]
ok("one RES for seq 7", len(res) == 1 and res[0].split(",")[1] == "7" and res[0].split(",")[2] in CLASSES)
os.write(m, b"$REQ,8,mass_g=120,metal=0,height_mm=85*00\n")
res = [l for l in collect(m, 2) if l and l.startswith("RES,")]
ok("bad-checksum REQ ignored (no RES)", res == [])
os.write(m, frame("REQ,10,mass_g=1,metal=0,height_mm=1") + frame("REQ,11,mass_g=1,metal=0,height_mm=1"))
res = [l for l in collect(m, 3) if l and l.startswith("RES,")]
ok("two queued REQs: older answered OTHER, newest classified", len(res) == 2 and res[0] == "RES,10,OTHER,0.00" and res[1].startswith("RES,11,"))
os.write(m, frame("REQ,12,mass_g=1,metal=2,height_mm=1"))
res = [l for l in collect(m, 2) if l and l.startswith("RES,")]
ok("out-of-range REQ answered OTHER with its seq", res == ["RES,12,OTHER,0.00"])
os.write(m, frame('DASH,{"wet":1}') + b"garbage line\n")
res = [l for l in collect(m, 1.5) if l and l.startswith("RES,")]
ok("DASH and garbage produce no RES", res == [])
out = stop(p); ok("Pi counted bad frames", "bad frames 2" in out or "bad frames 1" in out)

p, m = session("ok", model=False)
lines = collect(m, 6); os.write(m, frame("REQ,20,mass_g=5,metal=0,height_mm=5"))
lines += collect(m, 2)
ok("no model -> HB,NOMODEL", "HB,NOMODEL" in lines and "HB,READY" not in lines)
ok("no model -> RES OTHER", "RES,20,OTHER,0.00" in lines)
stop(p)

p, m = session("nocam")
lines = collect(m, 6); os.write(m, frame("REQ,21,mass_g=5,metal=0,height_mm=5")); lines += collect(m, 2)
ok("no camera -> HB,NOCAM and RES OTHER", "HB,NOCAM" in lines and "RES,21,OTHER,0.00" in lines)
stop(p)

p, m = session("stall")
collect(m, 7); os.write(m, frame("REQ,30,mass_g=5,metal=0,height_mm=5"))
lines = collect(m, 6)
ok("main loop stuck > 3 s -> HB,STALL", "HB,STALL" in lines)
ok("then RES still sent", any(l and l.startswith("RES,30,") for l in lines))
stop(p)
for f in ("model.tflite", "labels.txt"):
    if os.path.exists(f): os.remove(f)
print(f"\n{sum(c for _, c in R)}/{len(R)} passed")
