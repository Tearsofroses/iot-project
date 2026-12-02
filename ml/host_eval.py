"""Evaluate the firmware's plain-C inference on the host over the same test split as train.py.

Rebuilds the 80/20 split of train.py (same seed), writes the test rows to the C harness
firmware/sensor_node/test_host/eval_host.c and prints its accuracy / F1 and host timing.
No TensorFlow needed. Usage: python ml/host_eval.py [--data 'ml/data/*.csv'] [--seed 1]
"""
import argparse
import pathlib
import shutil
import subprocess

import numpy as np

from train import load  # same loader as training

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOST = ROOT / "firmware" / "sensor_node" / "test_host"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", nargs="+", default=[str(ROOT / "ml" / "data" / "*.csv")])
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    x, y, _ = load(a.data)
    idx = np.random.default_rng(a.seed).permutation(len(x))
    te = idx[int(0.8 * len(x)):]
    rows = "\n".join(",".join([*(f"{v:.4f}" for v in x[i]), *(str(int(v)) for v in y[i])]) for i in te)
    exe = HOST / "eval_host"
    cc = next((c for c in ("cc", "gcc", "clang") if shutil.which(c)), None)   # Windows has gcc, not cc
    if cc is None:
        raise SystemExit("no C compiler on PATH (cc, gcc or clang)")
    subprocess.run([cc, "-std=c11", "-O2", "-Wall", "-o", str(exe), str(HOST / "eval_host.c"), "-lm"], check=True)
    print(subprocess.run([str(exe)], input=rows + "\n", text=True, capture_output=True, check=True).stdout, end="")


if __name__ == "__main__":
    main()
