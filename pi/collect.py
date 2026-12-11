#!/usr/bin/env python3
"""SortSure dataset capture - Phase 4, provisional pass.  UNTESTED ON HARDWARE.

Steps (run on the Pi, ring light ON, rig in its final position):
  1. python3 collect.py calibrate --dist_cm 25 --light "ws2812 12 LEDs b64/255 white"
  2. python3 collect.py capture --label DRY --item DRY-03 --dist_cm 25
     auto: python3 collect.py capture --label DRY --item DRY-03 --dist_cm 25 --auto 15 --interval 4
  3. python3 collect.py summary
  4. python3 collect.py pack            # one file to copy to the laptop
  5. python3 collect.py drop <file> ... # remove bad images (file + manifest row) on the Pi

Why it exists (vs pi_vision.py collect):
  - every image records WHICH PHYSICAL ITEM it shows (item id), so train/val/test can be split by item
  - focus, exposure, gain and white balance are LOCKED from a calibration file, so every image
    in a session sees the same camera settings (the light must also stay the same)
  - same 640x480 RGB888 capture and channel flip as pi_vision.py, so training matches inference
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time

import numpy as np
from PIL import Image

LABELS = ["WET", "DRY", "METAL", "EMPTY", "OTHER"]
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "dataset")
MANIFEST = os.path.join(DATA, "manifest.csv")
FIELDS = ["file", "label", "item_id", "dist_cm", "session", "lens_position", "exposure_us",
          "analogue_gain", "brightness", "sharpness", "quality_ok", "time"]
SIZE = (640, 480)                                   # same as pi_vision.py
MIN_BRIGHTNESS, MAX_BRIGHTNESS, MIN_SHARPNESS = 40, 220, 30.0   # same gates as pi_vision.py


def lock_path(dist_cm):
    return os.path.join(DATA, f"camera_lock_{dist_cm}cm.json")


def open_camera():
    from picamera2 import Picamera2
    cam = Picamera2()
    cam.configure(cam.create_still_configuration(main={"size": SIZE, "format": "RGB888"}))
    cam.start()
    time.sleep(1.0)
    return cam


def grab(cam):
    """Identical to pi_vision.grab(): picamera2 'RGB888' arrays are B,G,R, so flip to RGB."""
    return np.ascontiguousarray(cam.capture_array()[:, :, ::-1])


def quality(rgb):
    g = rgb.astype(np.float32).mean(axis=2)
    bright = float(g.mean())
    lap = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    sharp = float(lap.var())
    ok = MIN_BRIGHTNESS <= bright <= MAX_BRIGHTNESS and sharp >= MIN_SHARPNESS
    return ok, bright, sharp


def apply_lock(cam, lock):
    from libcamera import controls
    cam.set_controls({
        "AfMode": controls.AfModeEnum.Manual,
        "LensPosition": float(lock["LensPosition"]),
        "AeEnable": False,
        "ExposureTime": int(lock["ExposureTime"]),
        "AnalogueGain": float(lock["AnalogueGain"]),
        "AwbEnable": False,
        "ColourGains": tuple(lock["ColourGains"]),
    })
    time.sleep(1.0)                                 # let the settings take effect


def throttled():
    try:
        return subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True).stdout.strip()
    except Exception as e:
        return f"vcgencmd failed: {e}"


def calibrate(dist_cm, light):
    """Two steps: focus on a textured page, then exposure/white balance on the REAL scene
    (tray background + one typical item, ring ON). A white page would give too short an exposure."""
    from libcamera import controls
    os.makedirs(DATA, exist_ok=True)
    cam = open_camera()
    # step 1: focus
    cam.set_controls({"AeEnable": True, "AwbEnable": True, "AfMode": controls.AfModeEnum.Auto})
    time.sleep(2.0)
    af_ok = cam.autofocus_cycle()
    time.sleep(0.5)
    lens = cam.capture_metadata().get("LensPosition")
    if lens is None:
        sys.exit("No LensPosition in metadata. Nothing saved.")
    cam.set_controls({"AfMode": controls.AfModeEnum.Manual, "LensPosition": float(lens)})
    print(f"focus locked: LensPosition={lens:.2f} (expected about {100.0 / dist_cm:.1f}), af_ok={af_ok}")
    # step 2: exposure + white balance on the real scene
    input("Remove the page. Put ONE typical item on the tray background, ring ON, hands out. Press Enter...")
    time.sleep(3.0)                                 # auto exposure / white balance settle on the real scene
    md = cam.capture_metadata()
    lock = {
        "dist_cm": dist_cm,
        "light": light,
        "LensPosition": lens,
        "ExposureTime": md.get("ExposureTime"),
        "AnalogueGain": md.get("AnalogueGain"),
        "ColourGains": list(md.get("ColourGains") or []),
        "af_ok": bool(af_ok),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    missing = [k for k in ("ExposureTime", "AnalogueGain") if lock[k] is None]
    if missing or len(lock["ColourGains"]) != 2:
        sys.exit(f"Calibration incomplete, metadata missing: {missing or 'ColourGains'}. Nothing saved.")
    with open(lock_path(dist_cm), "w") as f:
        json.dump(lock, f, indent=2)
    apply_lock(cam, lock)
    rgb = grab(cam)
    ok, b, s = quality(rgb)
    test = os.path.join(DATA, f"calib_{dist_cm}cm.jpg")
    Image.fromarray(rgb).save(test, quality=92)
    print(json.dumps(lock, indent=2))
    print(f"test image {test}: brightness={b:.0f} sharpness={s:.0f} quality_ok={ok}")
    print("Open the test image and look for horizontal bands (LED PWM flicker) before shooting.")
    print(throttled())


def load_rows():
    if not os.path.exists(MANIFEST):
        return []
    with open(MANIFEST, newline="") as f:
        return list(csv.DictReader(f))


def append_row(row):
    new = not os.path.exists(MANIFEST)
    with open(MANIFEST, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def rewrite_rows(rows):
    with open(MANIFEST, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def capture(label, item, dist_cm, session, auto=0, interval=3.0):
    label = label.upper()
    item = item.upper()
    if label not in LABELS:
        sys.exit(f"label must be one of {LABELS}")
    if not re.fullmatch(rf"{label}-\d{{2,3}}", item):
        sys.exit(f"item id must look like {label}-01 (label prefix + number). Got {item}")
    if not os.path.exists(lock_path(dist_cm)):
        sys.exit(f"No {lock_path(dist_cm)}. Run: python3 collect.py calibrate --dist_cm {dist_cm}")
    with open(lock_path(dist_cm)) as f:
        lock = json.load(f)
    out = os.path.join(DATA, label)
    os.makedirs(out, exist_ok=True)
    cam = open_camera()
    apply_lock(cam, lock)
    n = sum(1 for r in load_rows() if r["item_id"] == item)
    last = None
    print(f"{item} ({label}) at {dist_cm} cm, session '{session}'. {n} images of this item so far.")
    def shoot(n):
        rgb = grab(cam)
        ok, b, s_ = quality(rgb)
        fname = f"{label}/{item}_{dist_cm}cm_{time.strftime('%Y%m%d_%H%M%S')}_{n:03d}.jpg"
        path = os.path.join(DATA, fname)
        Image.fromarray(rgb).save(path, quality=92)
        append_row({"file": fname, "label": label, "item_id": item, "dist_cm": dist_cm,
                    "session": session, "lens_position": lock["LensPosition"],
                    "exposure_us": lock["ExposureTime"], "analogue_gain": lock["AnalogueGain"],
                    "brightness": f"{b:.0f}", "sharpness": f"{s_:.0f}", "quality_ok": int(ok),
                    "time": time.strftime("%Y-%m-%d %H:%M:%S")})
        if not ok:
            print(f"  WARNING brightness={b:.0f} sharpness={s_:.0f} fails the pi_vision gates")
        return path, fname

    if auto:
        interval = max(2.0, float(interval))
        print(f"AUTO: {auto} shots, one every {interval:.0f} s. Move the item during the countdown,")
        print("then get your hand OUT before 'SNAP'. Ctrl+C stops early.")
        input("Press Enter to start...")
        try:
            for i in range(auto):
                for t in range(int(interval), 0, -1):
                    print(f"  shot {i + 1}/{auto} in {t}...", end="\r", flush=True)
                    time.sleep(1.0)
                shoot(n)
                n += 1
                print(f"  SNAP {i + 1}/{auto} (item total {n})          ")
                if n % 20 == 0:
                    print(f"  {throttled()}")
        except KeyboardInterrupt:
            print("\nstopped")
        print("Review the images on the laptop; remove bad ones with: python3 collect.py drop <file names>")
        return

    print("Enter = capture | u = undo last | q = quit.  Move/rotate the item between shots. No hands in frame.")
    while True:
        cmd = input(f"[{item} #{n}] ").strip().lower()
        if cmd == "q":
            break
        if cmd == "u":
            if last is None:
                print("  nothing to undo")
                continue
            path, fname = last
            if os.path.exists(path):
                os.remove(path)
            rewrite_rows([r for r in load_rows() if r["file"] != fname])
            n -= 1
            last = None
            print(f"  removed {fname}")
            continue
        last = shoot(n)
        n += 1
        if n % 20 == 0:
            print(f"  {throttled()}")


def drop(names):
    """Delete images by file name (as shown on the laptop) and remove their manifest rows."""
    want = {os.path.basename(n) for n in names}
    rows = load_rows()
    keep, gone = [], []
    for r in rows:
        if os.path.basename(r["file"]) in want:
            p = os.path.join(DATA, r["file"])
            if os.path.exists(p):
                os.remove(p)
            gone.append(r["file"])
        else:
            keep.append(r)
    rewrite_rows(keep)
    for g in gone:
        print(f"removed {g}")
    missing = want - {os.path.basename(g) for g in gone}
    for m in sorted(missing):
        print(f"NOT FOUND in manifest: {m}")


def pack():
    """Bundle the whole dataset folder (images, manifest, lock files) into one file for the laptop."""
    import tarfile
    if not os.path.isdir(DATA):
        sys.exit("no dataset folder yet")
    out = os.path.join(os.path.expanduser("~"), "sortsure_dataset_latest.tar.gz")
    with tarfile.open(out, "w:gz") as t:
        t.add(DATA, arcname="dataset")
    n = len(load_rows())
    print(f"packed {n} images -> {out} ({os.path.getsize(out) / 1e6:.1f} MB)")
    print("On the laptop (PowerShell):  scp sortsure@sortsure.local:~/sortsure_dataset_latest.tar.gz .")


def summary():
    rows = load_rows()
    if not rows:
        print("no images yet")
        return
    print(f"{'label':7} {'images':>6} {'items':>5} {'bad_q':>5}")
    for lab in LABELS:
        rs = [r for r in rows if r["label"] == lab]
        items = sorted({r["item_id"] for r in rs})
        bad = sum(1 for r in rs if r["quality_ok"] == "0")
        print(f"{lab:7} {len(rs):6d} {len(items):5d} {bad:5d}  {' '.join(items)}")
    print(f"total {len(rows)} images")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    c = sub.add_parser("calibrate")
    c.add_argument("--dist_cm", type=int, required=True)
    c.add_argument("--light", required=True, help='describe the light exactly, e.g. "ws2812 12 LEDs b64/255 white"')
    k = sub.add_parser("capture")
    k.add_argument("--label", required=True)
    k.add_argument("--item", required=True)
    k.add_argument("--dist_cm", type=int, required=True)
    k.add_argument("--session", default=time.strftime("%Y%m%d"))
    k.add_argument("--auto", type=int, default=0, help="take this many shots automatically")
    k.add_argument("--interval", type=float, default=3.0, help="seconds between auto shots (min 2)")
    sub.add_parser("summary")
    d = sub.add_parser("drop")
    d.add_argument("files", nargs="+")
    sub.add_parser("pack")
    a = ap.parse_args()
    if a.mode == "calibrate":
        calibrate(a.dist_cm, a.light)
    elif a.mode == "capture":
        capture(a.label, a.item, a.dist_cm, a.session, a.auto, a.interval)
    elif a.mode == "drop":
        drop(a.files)
    elif a.mode == "pack":
        pack()
    else:
        summary()
