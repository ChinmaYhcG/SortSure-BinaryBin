#!/usr/bin/env python3
"""SortSure - train the classifier on the laptop and export model.tflite + labels.txt for pi_vision.py.

Run from D:\\MIT\\Sortsure_full (PowerShell):
  .\\.venv_train\\Scripts\\python.exe pi\\train.py --data dataset            # real run
  .\\.venv_train\\Scripts\\python.exe pi\\train.py --data dataset --smoke    # pipeline test on a tiny set

What it does
  1. Reads dataset/manifest.csv (written by collect.py): file, label, item_id, quality_ok, ...
  2. Splits by PHYSICAL ITEM (item_id), never by image, so no item is in both train and test.
     Real mode needs >= 3 items per class (train / val / test). --smoke allows fewer and splits
     by image instead: results are then LEAKY and meaningless, and the report says so.
  3. MobileNetV2 transfer learning at 224x224. Preprocessing matches pi_vision.predict() exactly:
     RGB -> PIL resize to 224x224 (default resampling) -> float pixel/255. Scaling to [-1, 1]
     happens INSIDE the model, so the Pi code stays as it is.
  4. Exports a float32 .tflite (Phase 5.2 decision), checks it gives the same answers as the
     Keras model, and writes everything to models/<timestamp>/:
        model.tflite  labels.txt  report.json  split.csv  predictions.csv  train_log.csv

Pretrained weights: --weights imagenet downloads ImageNet weights (needs internet once).
  Whether a pretrained model is allowed under the competition's AI rule is UNRESOLVED:
  ask the organisers. --weights none trains from scratch (much worse with small data).
"""
import argparse, csv, datetime, json, os, random, sys
import numpy as np
from PIL import Image

CLASSES = ("WET", "DRY", "METAL", "EMPTY", "OTHER")   # same as pi_vision.py
SIZE = 224


def load_manifest(data):
    path = os.path.join(data, "manifest.csv")
    if not os.path.exists(path):
        sys.exit(f"no manifest at {path}")
    rows, skipped = [], 0
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("quality_ok", "1") == "0":
                skipped += 1
                continue
            if r["label"] not in CLASSES:
                sys.exit(f"unknown label {r['label']} in manifest (allowed {CLASSES})")
            if not os.path.exists(os.path.join(data, r["file"])):
                sys.exit(f"manifest lists a missing file: {r['file']}")
            rows.append(r)
    print(f"manifest: {len(rows)} images used, {skipped} skipped (quality_ok=0)")
    return rows


def split_rows(rows, seed, smoke):
    """Return {file: 'train'|'val'|'test'}. By item unless smoke."""
    rng = random.Random(seed)
    labels = sorted({r["label"] for r in rows}, key=CLASSES.index)
    out, notes = {}, []
    for lab in labels:
        lr = [r for r in rows if r["label"] == lab]
        items = sorted({r["item_id"] for r in lr})
        if len(items) >= 3:
            rng.shuffle(items)
            n_test = max(1, round(len(items) * 0.2))
            n_val = max(1, round(len(items) * 0.2))
            assign = {it: "test" for it in items[:n_test]}
            assign.update({it: "val" for it in items[n_test:n_test + n_val]})
            assign.update({it: "train" for it in items[n_test + n_val:]})
            for r in lr:
                out[r["file"]] = assign[r["item_id"]]
        elif smoke:
            notes.append(f"{lab}: only {len(items)} item(s) -> split BY IMAGE (leaky)")
            files = [r["file"] for r in lr]
            rng.shuffle(files)
            n = len(files)
            for i, f in enumerate(files):
                out[f] = "test" if i < max(1, n // 5) else "val" if i < max(2, 2 * n // 5) else "train"
        else:
            sys.exit(f"{lab} has only {len(items)} item(s); need >= 3 for an honest split. "
                     f"Collect more items, or use --smoke for a pipeline test only.")
    return out, labels, notes


def load_image(path):
    # same steps as pi_vision.predict(): RGB, PIL resize to model input, default resampling
    return np.asarray(Image.open(path).convert("RGB").resize((SIZE, SIZE)), dtype=np.uint8)


def build_model(n_classes, weights, tf):
    from tensorflow import keras
    inp = keras.Input((SIZE, SIZE, 3))                       # float, pixel/255
    x = keras.layers.RandomFlip("horizontal_and_vertical")(inp)
    x = keras.layers.RandomRotation(0.25)(x)                 # top-down camera: any orientation
    x = keras.layers.RandomBrightness(0.1, value_range=(0, 1))(x)
    x = keras.layers.Rescaling(2.0, offset=-1.0)(x)          # [0,1] -> [-1,1] for MobileNetV2
    base = keras.applications.MobileNetV2(input_shape=(SIZE, SIZE, 3), include_top=False,
                                          weights=None if weights == "none" else "imagenet")
    base.trainable = weights == "none"
    x = base(x, training=False if weights != "none" else None)
    x = keras.layers.GlobalAveragePooling2D()(x)
    x = keras.layers.Dropout(0.3)(x)
    out = keras.layers.Dense(n_classes, activation="softmax")(x)
    return keras.Model(inp, out), base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="dataset")
    ap.add_argument("--out", default="models")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--finetune", type=int, default=0, help="extra epochs with the top of the base unfrozen")
    ap.add_argument("--weights", choices=["imagenet", "none"], default="imagenet")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--smoke", action="store_true", help="pipeline test: allow <3 items per class (leaky split)")
    a = ap.parse_args()

    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import tensorflow as tf
    random.seed(a.seed); np.random.seed(a.seed); tf.random.set_seed(a.seed)

    rows = load_manifest(a.data)
    split, labels, notes = split_rows(rows, a.seed, a.smoke)
    for n in notes:
        print("WARNING:", n)
    idx = {l: i for i, l in enumerate(labels)}
    sets = {s: ([], [], []) for s in ("train", "val", "test")}   # images, label idx, files
    for r in rows:
        s = sets[split[r["file"]]]
        s[0].append(load_image(os.path.join(a.data, r["file"])))
        s[1].append(idx[r["label"]]); s[2].append(r["file"])
    for s, (x, y, _) in sets.items():
        print(f"{s:5s}: {len(x):4d} images  " + "  ".join(f"{l}={sum(1 for v in y if v == idx[l])}" for l in labels))
    if not sets["train"][0] or not sets["val"][0]:
        sys.exit("train or val split is empty")

    def ds(name, shuffle):
        x = np.stack(sets[name][0]).astype(np.float32) / 255.0
        d = tf.data.Dataset.from_tensor_slices((x, np.array(sets[name][1])))
        return (d.shuffle(len(x), seed=a.seed) if shuffle else d).batch(16)

    counts = np.bincount(sets["train"][1], minlength=len(labels))
    cw = {i: len(sets["train"][1]) / (len(labels) * max(1, c)) for i, c in enumerate(counts)}
    model, base = build_model(len(labels), a.weights, tf)
    model.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = os.path.join(a.out, stamp)
    os.makedirs(out)
    log_cb = tf.keras.callbacks.CSVLogger(os.path.join(out, "train_log.csv"))
    stop = tf.keras.callbacks.EarlyStopping(patience=5, restore_best_weights=True)
    model.fit(ds("train", True), validation_data=ds("val", False), epochs=a.epochs,
              class_weight=cw, callbacks=[log_cb, stop], verbose=2)
    if a.finetune and a.weights == "imagenet":
        base.trainable = True
        for layer in base.layers[:-30]:
            layer.trainable = False
        model.compile(optimizer=tf.keras.optimizers.Adam(1e-5), loss="sparse_categorical_crossentropy", metrics=["accuracy"])
        log_cb2 = tf.keras.callbacks.CSVLogger(os.path.join(out, "train_log.csv"), append=True)
        model.fit(ds("train", True), validation_data=ds("val", False), epochs=a.finetune,
                  class_weight=cw, callbacks=[log_cb2, stop], verbose=2)

    # export float32 tflite (augmentation layers are inactive at inference)
    conv = tf.lite.TFLiteConverter.from_keras_model(model)
    tfl = os.path.join(out, "model.tflite")
    open(tfl, "wb").write(conv.convert())
    open(os.path.join(out, "labels.txt"), "w").write("\n".join(labels) + "\n")

    # evaluate with the EXPORTED model, the way the Pi will run it
    interp = tf.lite.Interpreter(model_path=tfl)
    interp.allocate_tensors()
    i_d, o_d = interp.get_input_details()[0], interp.get_output_details()[0]
    eval_set = "test" if sets["test"][0] else "val"
    cm = np.zeros((len(labels), len(labels)), int)
    max_diff = 0.0
    with open(os.path.join(out, "predictions.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["split", "file", "true", "pred", "conf"])
        for s in ("train", "val", "test"):
            for img, y, fn in zip(*sets[s]):
                x = (img.astype(np.float32) / 255.0)[None]
                interp.set_tensor(i_d["index"], x); interp.invoke()
                p = interp.get_tensor(o_d["index"])[0]
                if s == eval_set:
                    max_diff = max(max_diff, float(np.abs(p - model(x, training=False).numpy()[0]).max()))
                    cm[y, int(np.argmax(p))] += 1
                w.writerow([s, fn, labels[y], labels[int(np.argmax(p))], f"{float(p.max()):.3f}"])
    with open(os.path.join(out, "split.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "label", "item_id", "split"])
        for r in rows:
            w.writerow([r["file"], r["label"], r["item_id"], split[r["file"]]])

    acc = float(np.trace(cm) / max(1, cm.sum()))
    recall = {labels[i]: (float(cm[i, i] / cm[i].sum()) if cm[i].sum() else None) for i in range(len(labels))}
    report = {"time": stamp, "tensorflow": tf.__version__, "python": sys.version.split()[0],
              "weights": a.weights, "epochs": a.epochs, "finetune": a.finetune, "seed": a.seed,
              "input": [SIZE, SIZE, 3], "preprocess": "RGB, PIL resize, float pixel/255",
              "labels": labels, "smoke": a.smoke, "leaky_split": bool(notes), "notes": notes,
              "eval_split": eval_set, "eval_images": int(cm.sum()), "accuracy": acc,
              "recall": recall, "confusion_rows_true_cols_pred": cm.tolist(),
              "tflite_vs_keras_max_diff": max_diff}
    json.dump(report, open(os.path.join(out, "report.json"), "w"), indent=2)

    print(f"\n=== {eval_set} set, exported model ({int(cm.sum())} images) ===")
    print("true\\pred " + " ".join(f"{l:>6s}" for l in labels))
    for i, l in enumerate(labels):
        print(f"{l:9s} " + " ".join(f"{v:6d}" for v in cm[i]))
    print(f"accuracy {acc:.3f} | recall " + ", ".join(f"{k}={'n/a' if v is None else f'{v:.2f}'}" for k, v in recall.items()))
    print(f"tflite vs keras max difference: {max_diff:.2e} (should be < 1e-3)")
    if notes:
        print("THIS RUN IS LEAKY (--smoke): the numbers above prove the pipeline only, not the model.")
    print(f"saved to {out}")


if __name__ == "__main__":
    main()
