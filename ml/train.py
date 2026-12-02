"""Train the greenhouse TinyML model and export it for the ESP32-S3 (T05).

    python train.py                       # data/*.csv -> firmware/sensor_node/include/
    python train.py --data data/real_*.csv --epochs 200

Outputs
  out/greenhouse_model.tflite            float32 TFLite model
  out/metrics.json                       accuracy / F1 / confusion per output
  <fw>/greenhouse_model.h                model bytes as a C array (xxd -i equivalent)
  <fw>/model_weights.h                   weights + normalisation for the C fallback and USE_TFLM
  <fw>/../test_host/test_vectors.h       inputs + Keras outputs for the host test

Use TensorFlow 2.13 (as in the Week 11 lecture) so the FULLY_CONNECTED/LOGISTIC
op versions match tanakamasayuki/TensorFlowLite_ESP32@1.0.0.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
from pathlib import Path

import numpy as np

FEATURES = ["temp", "hum", "light", "soil"]
OUTPUTS = ["need_fan", "need_mist", "need_light"]
HERE = Path(__file__).resolve().parent
FW_INCLUDE = HERE.parent / "firmware" / "sensor_node" / "include"


def load(patterns: list[str]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    files = sorted({f for p in patterns for f in glob.glob(p)})
    if not files:
        raise SystemExit(f"no CSV files match {patterns}")
    xs, ys = [], []
    for fn in files:
        with open(fn, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    xs.append([float(row[k]) for k in FEATURES])
                    ys.append([int(float(row[k])) for k in OUTPUTS])
                except (KeyError, ValueError):
                    continue
    return np.array(xs, np.float32), np.array(ys, np.float32), files


def c_array(name: str, data: bytes, per_line: int = 12) -> str:
    lines = []
    for i in range(0, len(data), per_line):
        lines.append("  " + ", ".join(f"0x{b:02x}" for b in data[i:i + per_line]))
    return (f"alignas(16) const unsigned char {name}[] = {{\n" + ",\n".join(lines) +
            f"\n}};\nconst unsigned int {name}_len = {len(data)};\n")


def floats(name: str, arr: np.ndarray) -> str:
    flat = ", ".join(f"{v:.9e}f" for v in np.asarray(arr, np.float32).ravel())
    return f"static const float {name}[{arr.size}] = {{{flat}}};\n"


def metrics(y_true: np.ndarray, p: np.ndarray) -> dict:
    out = {}
    pred = (p > 0.5).astype(int)
    for i, name in enumerate(OUTPUTS):
        t, q = y_true[:, i].astype(int), pred[:, i]
        tp, tn = int(((t == 1) & (q == 1)).sum()), int(((t == 0) & (q == 0)).sum())
        fp, fn = int(((t == 0) & (q == 1)).sum()), int(((t == 1) & (q == 0)).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        out[name] = {
            "accuracy": round((tp + tn) / len(t), 4),
            "precision": round(prec, 4), "recall": round(rec, 4),
            "f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
            "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        }
    return out


def build_model(tf):
    """4 -> 16 -> 8 -> 3 MLP (243 parameters). Shared with evaluate.py so both use one architecture."""
    model = tf.keras.Sequential([
        tf.keras.layers.Input(shape=(len(FEATURES),)),
        tf.keras.layers.Dense(16, activation="relu"),
        tf.keras.layers.Dense(8, activation="relu"),
        tf.keras.layers.Dense(len(OUTPUTS), activation="sigmoid"),
    ])
    model.compile(optimizer=tf.keras.optimizers.Adam(0.01), loss="binary_crossentropy",
                  metrics=["binary_accuracy"])
    return model


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", nargs="+", default=[str(HERE / "data" / "*.csv")])
    ap.add_argument("--epochs", type=int, default=120)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--fw-include", type=Path, default=FW_INCLUDE)
    args = ap.parse_args()

    import tensorflow as tf

    tf.keras.utils.set_random_seed(args.seed)
    x, y, files = load(args.data)
    rng = np.random.default_rng(args.seed)
    idx = rng.permutation(len(x))
    split = int(0.8 * len(x))
    tr, te = idx[:split], idx[split:]
    mean, std = x[tr].mean(0), x[tr].std(0) + 1e-6
    xn = (x - mean) / std

    model = build_model(tf)
    hist = model.fit(xn[tr], y[tr], epochs=args.epochs, batch_size=64, validation_split=0.1, verbose=0)
    p_test = model.predict(xn[te], verbose=0)
    # Keep what evaluate.py needs to draw the deployed model's plots (training curves, score histograms ...).
    (HERE / "out").mkdir(exist_ok=True)
    (HERE / "out" / "history.json").write_text(json.dumps(
        {k: [round(float(v), 6) for v in vals] for k, vals in hist.history.items()}))
    np.savez_compressed(HERE / "out" / "ref_split.npz", x_test=x[te], y_test=y[te], p_test=p_test,
                        mean=mean, std=std, seed=args.seed)
    m = metrics(y[te], p_test)
    m["_info"] = {"rows": int(len(x)), "train": int(len(tr)), "test": int(len(te)),
                  "files": [str(Path(f).name) for f in files], "params": int(model.count_params()),
                  "tensorflow": tf.__version__}

    tflite = tf.lite.TFLiteConverter.from_keras_model(model).convert()
    out = HERE / "out"
    out.mkdir(exist_ok=True)
    (out / "greenhouse_model.tflite").write_bytes(tflite)
    m["_info"]["tflite_bytes"] = len(tflite)

    # Check the .tflite gives the same answers as Keras.
    interp = tf.lite.Interpreter(model_content=tflite)
    interp.allocate_tensors()
    i_in, i_out = interp.get_input_details()[0]["index"], interp.get_output_details()[0]["index"]
    diffs = []
    for row, ref in zip(xn[te][:200], p_test[:200]):
        interp.set_tensor(i_in, row[None, :])
        interp.invoke()
        diffs.append(float(np.abs(interp.get_tensor(i_out)[0] - ref).max()))
    m["_info"]["tflite_vs_keras_max_abs_diff"] = max(diffs)
    (out / "metrics.json").write_text(json.dumps(m, indent=2))

    fw = args.fw_include
    fw.mkdir(parents=True, exist_ok=True)
    guard = "// Generated by ml/train.py - do not edit by hand.\n"
    (fw / "greenhouse_model.h").write_text(
        guard + "#pragma once\n#include <stdalign.h>\n\n" + c_array("greenhouse_model_tflite", tflite))

    dense = [l for l in model.layers if isinstance(l, tf.keras.layers.Dense)]
    parts = [guard, "#pragma once\n\n",
             f"#define GH_N_IN {len(FEATURES)}\n#define GH_N_H1 {dense[0].units}\n",
             f"#define GH_N_H2 {dense[1].units}\n#define GH_N_OUT {len(OUTPUTS)}\n\n",
             "// Input order: temp (C), hum (%), light (%), soil (%). x_norm = (x - mean) / std\n",
             floats("GH_MEAN", mean), floats("GH_STD", std)]
    for i, layer in enumerate(dense, 1):
        w, b = layer.get_weights()  # w: [in, out]
        parts += [floats(f"GH_W{i}", w), floats(f"GH_B{i}", b)]
    (fw / "model_weights.h").write_text("".join(parts))

    tv = x[te][:20]
    pv = model.predict((tv - mean) / std, verbose=0)
    test_dir = fw.parent / "test_host"
    test_dir.mkdir(exist_ok=True)
    (test_dir / "test_vectors.h").write_text(
        guard + "#pragma once\n#define GH_N_VECTORS 20\n" + floats("TV_IN", tv) + floats("TV_OUT", pv))

    print(json.dumps(m, indent=2))
    print(f"\nwrote {out/'greenhouse_model.tflite'} ({len(tflite)} B) and headers in {fw}")


if __name__ == "__main__":
    main()
