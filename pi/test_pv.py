"""Offline test of pi_vision.py: no camera, no UART. Fake serial + fake camera, real tflite model."""
import sys, os, types, shutil, importlib, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# tflite runtime stand-in: use TF's interpreter under the ai_edge_litert name
import tensorflow as tf
m = types.ModuleType("ai_edge_litert"); mi = types.ModuleType("ai_edge_litert.interpreter")
mi.Interpreter = tf.lite.Interpreter; sys.modules["ai_edge_litert"] = m; sys.modules["ai_edge_litert.interpreter"] = mi
sys.modules["serial"] = types.ModuleType("serial")
import pi_vision as pv
HERE = os.path.dirname(pv.MODEL_PATH)
res = []
def check(name, cond): res.append((name, cond)); print(("PASS " if cond else "FAIL ") + name)

def setup(model, labels):
    shutil.copy(model, pv.MODEL_PATH)
    open(pv.LABELS_PATH, "w").write("\n".join(labels) + "\n")

M5 = "/home/claude/p51/mnv2_224_f32.tflite"
setup(M5, ["WET", "DRY", "METAL", "EMPTY", "OTHER"]); c = pv.Classifier(); check("5 new labels load", c.ready)
cls, conf = c.predict(np.random.randint(0, 255, (480, 640, 3), np.uint8)); check("predict returns a valid class", cls in pv.VALID and 0 <= conf <= 1)
setup(M5, ["ORG", "PET", "CAN", "PAP", "OTH"]); check("old labels rejected", not pv.Classifier().ready)
setup(M5, ["WET", "DRY", "METAL", "EMPTY", "WET"]); check("duplicate rejected", not pv.Classifier().ready)
setup(M5, ["WET", "EMPTY"]); check("label/output count mismatch rejected", not pv.Classifier().ready)
os.remove(pv.MODEL_PATH); check("missing model -> not ready", not pv.Classifier().ready)

# run loop with fake serial and camera
class FakeSer:
    def __init__(self, lines): self.lines = list(lines); self.out = []
    def readline(self):
        if not self.lines: raise KeyboardInterrupt
        return (self.lines.pop(0) + "\n").encode()
    def write(self, b): self.out.append(b.decode().strip())
class FakeCam:
    def __init__(self, img): self.img = img
    def capture_array(self): return self.img[:, :, ::-1]
def run_with(img, lines, model=True, min_conf=0.0):
    if model: setup(M5, ["WET", "DRY", "METAL", "EMPTY", "OTHER"])
    elif os.path.exists(pv.MODEL_PATH): os.remove(pv.MODEL_PATH)
    ser = FakeSer(lines)
    pv.serial.Serial = lambda *a, **k: ser
    pv.open_camera = lambda lock=None: FakeCam(img)
    try: pv.run(None, min_conf)
    except KeyboardInterrupt: pass
    return ser.out
rng = np.random.default_rng(0)
good = rng.integers(40, 200, (480, 640, 3), dtype=np.uint8)
dark = np.zeros((480, 640, 3), np.uint8)
out = run_with(good, ["REQ,mass_g=50,metal=0,height_mm=30", "DASH,{}", "REQ,mass_g=10,metal=1,height_mm=5"])
check("one reply per REQ, DASH ignored", len(out) == 2)
check("replies use new classes", all(o.split(",")[1] in pv.VALID for o in out))
check("dark image -> OTHER 0.00", run_with(dark, ["REQ,mass_g=5"]) == ["RES,OTHER,0.00"])
check("no model -> OTHER 0.00", run_with(good, ["REQ,mass_g=5"], model=False) == ["RES,OTHER,0.00"])
check("malformed REQ -> OTHER", run_with(good, ["REQ,mass_g=abc"]) == ["RES,OTHER,0.00"])
o = run_with(good, ["REQ,mass_g=5"], min_conf=0.99); check("min-conf floor -> OTHER", o[0].startswith("RES,OTHER,"))
imgs = [f for f in os.listdir(pv.LOG_DIR) if f.endswith(".jpg")]; check("image names unique (ms stamp)", len(imgs) == len(set(imgs)) and len(imgs) >= 5)
print(f"\n{sum(r for _, r in res)}/{len(res)} passed")
