#!/usr/bin/env python3
"""Phase 5.1: time capture + preprocessing + inference on the Pi.

Models are UNTRAINED (random weights): the class it prints is meaningless.
Only the timings matter. Preprocessing copies pi_vision.py (PIL resize, /255 for float).

Usage (inside the venv):
  python timing.py --model mnv2_224_int8.tflite --n 100
  python timing.py --model mnv2_224_int8.tflite --n 100 --threads 4
  python timing.py --all            # runs all four models, 100 cycles each
Writes timing_results.csv next to this script (one row per model run).
"""
import argparse, csv, os, statistics, subprocess, sys, time
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = ["mnv2_160_int8.tflite", "mnv2_160_f32.tflite", "mnv2_224_int8.tflite", "mnv2_224_f32.tflite"]


def throttled():
    try:
        return subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True).stdout.strip()
    except Exception as e:
        return f"unknown ({e})"


def temp():
    try:
        return subprocess.run(["vcgencmd", "measure_temp"], capture_output=True, text=True).stdout.strip()
    except Exception:
        return "unknown"


def open_cam():
    from picamera2 import Picamera2
    cam = Picamera2()
    cam.configure(cam.create_still_configuration(main={"size": (640, 480), "format": "RGB888"}))
    cam.start()
    time.sleep(2)  # let AE/AWB settle; no lock file needed for timing
    return cam


def load(path, threads):
    try:
        from tflite_runtime.interpreter import Interpreter
        lib = "tflite_runtime"
    except ImportError:
        from ai_edge_litert.interpreter import Interpreter
        lib = "ai_edge_litert"
    it = Interpreter(model_path=path, num_threads=threads)
    it.allocate_tensors()
    return it, lib


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def run(cam, name, n, threads):
    path = os.path.join(HERE, name)
    it, lib = load(path, threads)
    inp, out = it.get_input_details()[0], it.get_output_details()[0]
    h, w = inp["shape"][1], inp["shape"][2]
    cap, pre, inf, tot = [], [], [], []
    for i in range(n + 5):  # first 5 are warm-up, not counted
        t0 = time.perf_counter()
        frame = cam.capture_array()
        rgb = np.ascontiguousarray(frame[:, :, ::-1])
        t1 = time.perf_counter()
        img = np.asarray(Image.fromarray(rgb).resize((w, h)))
        x = img.astype(np.uint8) if inp["dtype"] == np.uint8 else img.astype(np.float32) / 255.0
        t2 = time.perf_counter()
        it.set_tensor(inp["index"], x[None, ...])
        it.invoke()
        it.get_tensor(out["index"])
        t3 = time.perf_counter()
        if i >= 5:
            cap.append((t1 - t0) * 1000); pre.append((t2 - t1) * 1000)
            inf.append((t3 - t2) * 1000); tot.append((t3 - t0) * 1000)
    row = {"model": name, "runtime": lib, "threads": threads, "n": n,
           "capture_med": statistics.median(cap), "capture_p95": pct(cap, 95),
           "pre_med": statistics.median(pre), "pre_p95": pct(pre, 95),
           "infer_med": statistics.median(inf), "infer_p95": pct(inf, 95),
           "total_med": statistics.median(tot), "total_p95": pct(tot, 95), "total_max": max(tot),
           "temp": temp(), "throttled": throttled()}
    print(f"\n{name} ({lib}, {threads} threads, n={n})")
    for k in ("capture", "pre", "infer", "total"):
        print(f"  {k:8s} median {row[k+'_med']:7.1f} ms   p95 {row[k+'_p95']:7.1f} ms")
    print(f"  total max {row['total_max']:.1f} ms | {row['temp']} | {row['throttled']}")
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    names = MODELS if a.all else [a.model]
    if not names[0]:
        sys.exit("give --model <file> or --all")
    print("start:", temp(), throttled())
    cam = open_cam()
    rows = [run(cam, n, a.n, a.threads) for n in names]
    cam.stop()
    f = os.path.join(HERE, "timing_results.csv")
    new = not os.path.exists(f)
    with open(f, "a", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        if new:
            wr.writeheader()
        wr.writerows(rows)
    print(f"\nsaved to {f}")


if __name__ == "__main__":
    main()
