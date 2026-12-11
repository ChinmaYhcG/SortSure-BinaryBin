"""Child process: run pi_vision.run() on a pty with a fake camera. argv: port mode"""
import sys, time, numpy as np
sys.path.insert(0, "/home/claude/p53")
import pi_vision as pv
port, mode = sys.argv[1], sys.argv[2]
class Cam:
    def capture_array(self):
        rng = np.random.default_rng(1)
        return rng.integers(40, 200, (480, 640, 3), dtype=np.uint8)
pv.open_camera = lambda lock=None: (_ for _ in ()).throw(RuntimeError("no cam")) if mode == "nocam" else Cam()
if mode == "stall":
    orig = pv.classify_one
    def slow(*a):
        time.sleep(4.5); return orig(*a)
    pv.classify_one = slow
pv.run(None, 0.0, port)
