"""Generate a bootstrap dataset for the greenhouse TinyML model (T05).

The rows follow simple agronomy rules with noise near the boundaries, so the
whole pipeline (train -> .tflite -> C header -> firmware) can run before any
real data is recorded. Replace or extend it with rows recorded by the gateway
(Data tab) or by collect.py, and say in the report which data the final model
was trained on.

Columns: temp, hum, light, soil, need_fan, need_mist, need_light, source
"""
from __future__ import annotations

import argparse
import csv
import math
import random
from pathlib import Path

COLUMNS = ["temp", "hum", "light", "soil", "need_fan", "need_mist", "need_light", "source"]


def _soft(x: float, k: float = 1.5) -> float:
    """Probability that a label is on, given a signed margin x (> 0 means on)."""
    return 1.0 / (1.0 + math.exp(-x * k))


def label_probs(t: float, h: float, light: float, soil: float) -> tuple[float, float, float]:
    # Fan: too hot, or warm and very humid (fungus risk).
    fan = max(_soft(t - 30.0), _soft(min(h - 85.0, t - 24.0) / 2.0))
    # Mist / water pump: dry soil, or hot and dry air.
    mist = max(_soft((35.0 - soil) / 3.0), _soft(min(45.0 - h, t - 28.0) / 2.0))
    # Grow light: too dark.
    grow = _soft((30.0 - light) / 3.0)
    return fan, mist, grow


def sample(rng: random.Random) -> tuple[float, float, float, float]:
    scenario = rng.random()
    if scenario < 0.25:  # hot afternoon
        t, h, light, soil = rng.gauss(33, 3), rng.gauss(50, 12), rng.gauss(80, 12), rng.gauss(45, 20)
    elif scenario < 0.45:  # humid morning
        t, h, light, soil = rng.gauss(25, 2.5), rng.gauss(85, 7), rng.gauss(45, 20), rng.gauss(60, 15)
    elif scenario < 0.65:  # night / cloudy
        t, h, light, soil = rng.gauss(22, 3), rng.gauss(70, 10), rng.gauss(12, 10), rng.gauss(55, 20)
    else:  # anything
        t, h, light, soil = rng.uniform(15, 40), rng.uniform(25, 95), rng.uniform(0, 100), rng.uniform(0, 100)
    clamp = lambda v, lo, hi: max(lo, min(hi, v))
    return clamp(t, 10, 45), clamp(h, 15, 99), clamp(light, 0, 100), clamp(soil, 0, 100)


def generate(n: int, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        t, h, light, soil = sample(rng)
        pf, pm, pl = label_probs(t, h, light, soil)
        rows.append({
            "temp": round(t, 2), "hum": round(h, 2), "light": round(light, 1), "soil": round(soil, 1),
            "need_fan": int(rng.random() < pf), "need_mist": int(rng.random() < pm),
            "need_light": int(rng.random() < pl), "source": "synthetic",
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-n", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("-o", "--out", type=Path, default=Path(__file__).parent / "data" / "synthetic.csv")
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    rows = generate(args.n, args.seed)
    with args.out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {args.out}")


if __name__ == "__main__":
    main()
