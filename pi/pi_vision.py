#!/usr/bin/env python3
"""SortSure - Raspberry Pi vision node.

Two modes:
  python3 pi_vision.py run --lock <json>   # serve the ESP32: answer REQ lines with RES,<CLASS>,<conf>
  python3 pi_vision.py collect --label WET # build your dataset: press Enter to save an image to dataset/WET/

Wiring (3.3 V logic both sides, COMMON GROUND between Pi and ESP32):
  Pi GPIO14 TXD (pin 8)  -> ESP32 GPIO16 (RX2)
  Pi GPIO15 RXD (pin 10) <- ESP32 GPIO17 (TX2)
  Pi GND (pin 6/9/14)    -> ESP32 GND
  Camera on the CSI ribbon. Power the Pi from its own 5 V / 3 A supply (USB-C), not from the ESP32.

Setup (Raspberry Pi OS):
  sudo raspi-config  -> Interface Options -> Serial Port: login shell = NO, serial hardware = YES
  sudo apt install -y python3-picamera2 python3-serial python3-pil python3-numpy
  pip install tflite-runtime --break-system-packages     # or: pip install ai-edge-litert (newer Python)

Files next to this script after training:  model.tflite   labels.txt (one class per line, in model output order)
labels.txt: one class per line, each from: WET DRY METAL EMPTY OTHER (a subset is allowed,
e.g. a 2-class test model). Training MUST feed images the same way as predict(): RGB, resized
with PIL to the model input, float = pixel/255 (put any further scaling inside the model).

SAFE DEFAULT: if the model is missing, the image is bad, or anything fails, the reply is
RES,OTHER,0.00 and the item goes to residual. The Pi can never move an actuator.

WARNING (11 Dec): the current ESP32 firmware still expects ORG/PET/CAN/PAP/OTH and sends an
unknown class to DRY. Do NOT run this against that firmware for real sorting: update the
firmware class names first (Phase 3 protocol work).
"""
import argparse
import csv
import os
import sys
import time

import numpy as np
import serial
from PIL import Image

PORT, BAUD = "/dev/serial0", 115200
HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "model.tflite")
LABELS_PATH = os.path.join(HERE, "labels.txt")
LOG_DIR = os.path.join(HERE, "log")
DATASET_DIR = os.path.join(HERE, "dataset")
CLASSES = ("WET", "DRY", "METAL", "EMPTY", "OTHER")   # agreed 9 Dec
VALID = set(CLASSES)
RESIDUAL = "OTHER"                                     # safe answer for anything uncertain

# image-quality gates (tune on your own lighting); failing = "camera dirty / dark" -> residual
MIN_BRIGHTNESS, MAX_BRIGHTNESS, MIN_SHARPNESS = 40, 220, 30.0


def open_camera(lock_file=None):
    """Same capture as collect.py. With a lock file, apply the SAME locked focus, exposure,
    gain and white balance used for the dataset, so inference sees the training distribution."""
    from picamera2 import Picamera2
    cam = Picamera2()
    cam.configure(cam.create_still_configuration(main={"size": (640, 480), "format": "RGB888"}))
    cam.start()
    time.sleep(1.0)
    if lock_file:
        import json
        from libcamera import controls
        with open(lock_file) as f:
            lock = json.load(f)
        cam.set_controls({
            "AfMode": controls.AfModeEnum.Manual, "LensPosition": float(lock["LensPosition"]),
            "AeEnable": False, "ExposureTime": int(lock["ExposureTime"]),
            "AnalogueGain": float(lock["AnalogueGain"]),
            "AwbEnable": False, "ColourGains": tuple(lock["ColourGains"]),
        })
        time.sleep(1.0)
        print(f"camera lock applied from {lock_file}: {lock.get('light')}, {lock.get('dist_cm')} cm", flush=True)
    else:
        print("WARNING: no --lock file; camera on AUTO settings, which will not match the dataset", flush=True)
    return cam


def grab(cam):
    """Return an RGB uint8 array. picamera2 'RGB888' is stored B,G,R, so flip channels.
    Use this same function for collecting AND inference so training/inference match."""
    frame = cam.capture_array()
    return np.ascontiguousarray(frame[:, :, ::-1])


def quality(rgb):
    """(ok, brightness, sharpness). Sharpness = variance of a Laplacian computed in numpy."""
    g = rgb.astype(np.float32).mean(axis=2)
    bright = float(g.mean())
    lap = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    sharp = float(lap.var())
    return (MIN_BRIGHTNESS <= bright <= MAX_BRIGHTNESS and sharp >= MIN_SHARPNESS), bright, sharp


class Classifier:
    def __init__(self):
        self.ready = False
        try:
            try:
                from tflite_runtime.interpreter import Interpreter
            except ImportError:
                from ai_edge_litert.interpreter import Interpreter
            self.interp = Interpreter(model_path=MODEL_PATH)
            self.interp.allocate_tensors()
            self.inp = self.interp.get_input_details()[0]
            self.out = self.interp.get_output_details()[0]
            with open(LABELS_PATH) as f:
                self.labels = [l.strip() for l in f if l.strip()]
            bad = [l for l in self.labels if l not in VALID]
            if bad:
                raise ValueError(f"labels.txt has unknown classes: {bad}; allowed: {list(CLASSES)}")
            if len(set(self.labels)) != len(self.labels):
                raise ValueError(f"labels.txt has duplicate classes: {self.labels}")
            n_out = int(self.out["shape"][-1])
            if n_out != len(self.labels):
                raise ValueError(f"model has {n_out} outputs but labels.txt has {len(self.labels)} lines")
            missing = [c for c in CLASSES if c not in self.labels]
            if missing:
                print(f"note: model cannot output {missing}", flush=True)
            self.ready = True
            print(f"model loaded, classes={self.labels}", flush=True)
        except Exception as e:
            print(f"MODEL NOT AVAILABLE ({e}); every item will go to residual", flush=True)

    def predict(self, rgb):
        h, w = self.inp["shape"][1], self.inp["shape"][2]
        img = np.asarray(Image.fromarray(rgb).resize((w, h)))
        if self.inp["dtype"] == np.uint8:
            x = img.astype(np.uint8)
        else:
            x = (img.astype(np.float32) / 255.0)          # match your training preprocessing!
        self.interp.set_tensor(self.inp["index"], x[None, ...])
        self.interp.invoke()
        y = self.interp.get_tensor(self.out["index"])[0].astype(np.float32)
        if self.out["dtype"] == np.uint8:                   # dequantize
            scale, zero = self.out["quantization"]
            y = (y - zero) * scale
        if y.min() < 0 or y.sum() < 0.99 or y.sum() > 1.01:  # not probabilities -> softmax
            e = np.exp(y - y.max())
            y = e / e.sum()
        k = int(np.argmax(y))
        return self.labels[k], float(y[k])


def parse_req(line):
    parts = dict(p.split("=", 1) for p in line.split(",")[1:] if "=" in p)
    return float(parts.get("mass_g", 0)), int(parts.get("metal", 0)), float(parts.get("height_mm", 0))


def run(lock_file=None, min_conf=0.0):
    os.makedirs(LOG_DIR, exist_ok=True)
    cam = open_camera(lock_file)
    clf = Classifier()
    ser = serial.Serial(PORT, BAUD, timeout=1)
    log_path = os.path.join(LOG_DIR, "decisions.csv")
    new = not os.path.exists(log_path)
    logf = open(log_path, "a", newline="")
    log = csv.writer(logf)
    if new:
        log.writerow(["time", "mass_g", "metal", "height_mm", "brightness", "sharpness", "class", "conf", "image"])
    print("vision node ready", flush=True)

    while True:
        line = ser.readline().decode(errors="ignore").strip()
        if not line.startswith("REQ,"):
            continue                                        # DASH lines etc: forward to dashboard here if wanted
        cls, conf, img_name, bright, sharp = RESIDUAL, 0.0, "", 0.0, 0.0
        mass = metal = height = 0
        try:
            mass, metal, height = parse_req(line)
            rgb = grab(cam)
            ok, bright, sharp = quality(rgb)
            stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}"
            img_name = f"{stamp}.jpg"
            Image.fromarray(rgb).save(os.path.join(LOG_DIR, img_name), quality=90)   # keep for validation
            if not ok:
                print(f"bad image (brightness={bright:.0f} sharpness={sharp:.0f}) -> {RESIDUAL}", flush=True)
            elif clf.ready:
                cls, conf = clf.predict(rgb)
                if conf < min_conf:                         # optional Pi-side floor; 0 = off (ESP32 policy decides)
                    print(f"low confidence {cls} {conf:.2f} < {min_conf} -> {RESIDUAL}", flush=True)
                    cls = RESIDUAL
        except Exception as e:                              # any failure -> residual
            print(f"error: {e}", flush=True)
            cls, conf = RESIDUAL, 0.0
        ser.write(f"RES,{cls},{conf:.2f}\n".encode())
        log.writerow([time.strftime("%H:%M:%S"), mass, metal, height, f"{bright:.0f}", f"{sharp:.0f}", cls, f"{conf:.2f}", img_name])
        logf.flush()
        print(f"{line} -> {cls} {conf:.2f}", flush=True)


def collect(label):
    label = label.upper()
    if label not in VALID:
        sys.exit(f"label must be one of {sorted(VALID)}")
    out = os.path.join(DATASET_DIR, label)
    os.makedirs(out, exist_ok=True)
    cam = open_camera()
    n = len(os.listdir(out))
    print(f"Collecting '{label}' into {out}. Vary orientation, dirt, crushing, lighting. Enter = capture, q = quit.")
    print("Ring light must be ON during collection (it is only on during a cycle in the firmware).")
    while True:
        if input(f"[{n}] ").strip().lower() == "q":
            break
        rgb = grab(cam)
        ok, bright, sharp = quality(rgb)
        Image.fromarray(rgb).save(os.path.join(out, f"{time.strftime('%Y%m%d_%H%M%S')}_{n}.jpg"), quality=92)
        n += 1
        if not ok:
            print(f"  warning: brightness={bright:.0f} sharpness={sharp:.0f} looks off")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    r = sub.add_parser("run")
    r.add_argument("--lock", help="camera_lock_<N>cm.json from collect.py calibrate (same as the dataset)")
    r.add_argument("--min-conf", type=float, default=0.0,
                   help="answer OTHER below this confidence (default 0 = off; ESP32 thresholds decide)")
    c = sub.add_parser("collect")
    c.add_argument("--label", required=True)
    a = ap.parse_args()
    if a.mode == "run":
        run(a.lock, a.min_conf)
    else:
        print("NOTE: use collect.py for the dataset (item ids + locked camera). This mode is kept for reference.")
        collect(a.label)
