"""Clean recorded training rows before train.py / evaluate.py (T05).

    python clean.py data/hot_day.csv data/dark.csv -o data/clean
    python clean.py 'data/rec_*.csv' -o data/clean --report out/clean_report.json --plot out/plots/dataset_overview.png

Recorded rows (gateway Data tab or collect.py) come straight from the sensors, so they can hold
what a clean synthetic file never does. This script removes, in this order, and COUNTS each reason:

  unparsable   missing / non-numeric field (a sensor that returned NaN or an empty value)
  range        outside the physical range of the sensor (temp -10..60 C, others 0..100 %)
  warmup       the first --trim-start rows of every file (sensor still settling)
  stuck        runs longer than --stuck-run identical rows (frozen sensor or lost MQTT messages)
  spike        single samples far from the local median (Hampel filter, window +-k, n sigma)

Labels are not changed. Rows whose label contradicts a confident generating rule (synth.py) are only
COUNTED ("label_conflicts"): either the operator forgot to change the label or the rule is wrong.
The report also says whether there are enough rows per class and warns that each session has one label
combination, so evaluate with `evaluate.py --split-mode chrono`.
Only for RECORDED files, whose rows are in time order (synthetic.csv is shuffled: use --no-spike on it).
Uses numpy only (matplotlib for --plot).
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

import synth
from synth import COLUMNS

FEATURES = COLUMNS[:4]
OUTPUTS = COLUMNS[4:7]
RANGES = {"temp": (-10.0, 60.0), "hum": (0.0, 100.0), "light": (0.0, 100.0), "soil": (0.0, 100.0)}
MIN_SCALE = {"temp": 0.3, "hum": 1.5, "light": 3.0, "soil": 3.0}   # floor for the Hampel scale (sensor resolution)
MIN_ROWS_PER_CLASS = 300                                          # ~10 min at one row every 2 s


def hampel_mask(v: np.ndarray, k: int, n_sigma: float, min_scale: float) -> np.ndarray:
    """True where a sample is further than n_sigma * max(1.4826*MAD, min_scale) from the median of its window."""
    bad = np.zeros(len(v), bool)
    for i in range(len(v)):
        w = v[max(0, i - k): i + k + 1]
        med = np.median(w)
        scale = max(1.4826 * np.median(np.abs(w - med)), min_scale)
        bad[i] = abs(v[i] - med) > n_sigma * scale
    return bad


def parse(path: Path):
    """-> (rows, n_unparsable). Each row keeps its original columns plus a float vector under '_x'."""
    rows, bad = [], 0
    with path.open(newline="") as f:
        for r in csv.DictReader(f):
            try:
                x = [float(r[k]) for k in FEATURES]
                int(float(r[OUTPUTS[0]]))
            except (KeyError, TypeError, ValueError):
                bad += 1
                continue
            if not all(math.isfinite(v) for v in x):
                bad += 1
                continue
            r["_x"] = x
            rows.append(r)
    return rows, bad


def clean_file(path: Path, trim_start: int, stuck_run: int, k: int, n_sigma: float, spikes: bool = True):
    rows, n_unparsable = parse(path)
    reasons: Counter = Counter()
    reasons["unparsable"] = n_unparsable
    removed: list[tuple[list[float], str]] = []
    n_in = len(rows) + n_unparsable

    def drop(idx_set, why):
        nonlocal rows
        for i in sorted(idx_set):
            removed.append((rows[i]["_x"], why))
        reasons[why] += len(idx_set)
        rows = [r for i, r in enumerate(rows) if i not in idx_set]

    drop({i for i, r in enumerate(rows) if any(not (RANGES[f][0] <= v <= RANGES[f][1])
                                                for f, v in zip(FEATURES, r["_x"]))}, "range")
    drop(set(range(min(trim_start, len(rows)))), "warmup")
    run_start = 0                                       # runs of identical rows
    stuck: set[int] = set()
    for i in range(1, len(rows) + 1):
        if i == len(rows) or rows[i]["_x"] != rows[run_start]["_x"]:
            if i - run_start > stuck_run:
                stuck.update(range(run_start + 1, i))   # keep the first row of the run, drop the rest
            run_start = i
    drop(stuck, "stuck")
    if rows and spikes:
        arr = np.array([r["_x"] for r in rows])
        spikes = set()
        for j, f in enumerate(FEATURES):
            spikes.update(np.where(hampel_mask(arr[:, j], k, n_sigma, MIN_SCALE[f]))[0].tolist())
        drop(spikes, "spike")
    conflicts = Counter()
    for r in rows:
        probs = synth.label_probs(*r["_x"])
        for j, o in enumerate(OUTPUTS):
            lab = int(float(r[o]))
            if (probs[j] > 0.97 and lab == 0) or (probs[j] < 0.03 and lab == 1):
                conflicts[o] += 1
    return rows, {"rows_in": n_in, "rows_out": len(rows), "removed": dict(reasons),
                  "label_conflicts": dict(conflicts)}, removed


def plot_overview(path: Path, kept: np.ndarray, labels: np.ndarray, removed, reasons: Counter) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(2, 4, figsize=(12, 5.4))
    rem = np.array([x for x, _ in removed]) if removed else np.zeros((0, 4))
    units = ["°C", "%", "%", "%"]
    for j, f in enumerate(FEATURES):
        lo, hi = (min(kept[:, j].min(), rem[:, j].min() if len(rem) else 1e9),
                  max(kept[:, j].max(), rem[:, j].max() if len(rem) else -1e9)) if len(kept) else (0, 1)
        bins = np.linspace(lo, hi, 31) if hi > lo else 10
        ax[0, j].hist(kept[:, j], bins=bins, color="#56B4E9", label="kept")
        if len(rem):
            ax[0, j].hist(rem[:, j], bins=bins, color="#D55E00", label="removed")
        ax[0, j].set_title(f"{f} ({units[j]})"), ax[0, j].set_ylabel("rows" if j == 0 else "")
    ax[0, 0].legend(frameon=False)
    for j, o in enumerate(OUTPUTS):
        pos = int(labels[:, j].sum())
        ax[1, j].bar(["off", "on"], [len(labels) - pos, pos], color=["#56B4E9", "#D55E00"])
        ax[1, j].axhline(MIN_ROWS_PER_CLASS, color="grey", ls="--", lw=1)
        ax[1, j].set_title(f"label {o}: {pos / max(len(labels), 1):.0%} on")
    ax[1, 0].set_ylabel("rows (dashed = minimum per class)")
    ax[1, 3].axis("off")
    text = "removed rows\n" + "\n".join(f"  {k:<10}{v:>6}" for k, v in reasons.items()) + f"\n  {'kept':<10}{len(kept):>6}"
    ax[1, 3].text(0, 0.95, text, family="monospace", va="top", fontsize=9)
    fig.suptitle("Recorded dataset overview")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+", help="CSV files or glob patterns (columns as in synth.py)")
    ap.add_argument("-o", "--out", type=Path, required=True, help="folder for the cleaned CSV files")
    ap.add_argument("--trim-start", type=int, default=5)
    ap.add_argument("--stuck-run", type=int, default=30)
    ap.add_argument("--hampel-k", type=int, default=5)
    ap.add_argument("--hampel-sigma", type=float, default=5.0)
    ap.add_argument("--no-spike", action="store_true", help="skip the Hampel filter (rows not in time order)")
    ap.add_argument("--report", type=Path, help="write the JSON report here")
    ap.add_argument("--plot", type=Path, help="write dataset_overview.png here")
    args = ap.parse_args()

    paths = sorted({Path(f) for p in args.files for f in (glob.glob(p) or [p])})
    args.out.mkdir(parents=True, exist_ok=True)
    report: dict = {"files": {}, "params": {k: getattr(args, k) for k in
                                            ("trim_start", "stuck_run", "hampel_k", "hampel_sigma")}}
    all_x, all_y, all_removed, total = [], [], [], Counter()
    combos = []
    for p in paths:
        rows, info, removed = clean_file(p, args.trim_start, args.stuck_run, args.hampel_k, args.hampel_sigma,
                                             not args.no_spike)
        for r in rows:
            r.pop("_x")
        with (args.out / p.name).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows({c: r.get(c, "") for c in COLUMNS} for r in rows)
        report["files"][p.name] = info
        total.update(info["removed"])
        all_removed += removed
        for r in rows:
            all_x.append([float(r[f]) for f in FEATURES])
            all_y.append([int(float(r[o])) for o in OUTPUTS])
        labels = {tuple(int(float(r[o])) for o in OUTPUTS) for r in rows}
        combos.append(len(labels))
        print(f"{p.name}: {info['rows_in']} -> {info['rows_out']} rows, removed {info['removed']}, "
              f"label conflicts {info['label_conflicts']}")
    y = np.array(all_y)
    x = np.array(all_x)
    warnings = []
    for j, o in enumerate(OUTPUTS):
        pos = int(y[:, j].sum()) if len(y) else 0
        if pos < MIN_ROWS_PER_CLASS or len(y) - pos < MIN_ROWS_PER_CLASS:
            warnings.append(f"{o}: {pos} rows on / {len(y) - pos} off; record at least {MIN_ROWS_PER_CLASS} of each")
    if combos and max(combos) == 1:
        warnings.append("every file has one label combination: consecutive rows are near-identical, so "
                        "evaluate with `evaluate.py --split-mode chrono` (random row splits leak)")
    report["total"] = {"rows_out": int(len(y)), "removed": dict(total), "warnings": warnings,
                       "positive_rate": {o: round(float(y[:, j].mean()), 3) for j, o in enumerate(OUTPUTS)} if len(y) else {}}
    for w in warnings:
        print("WARNING:", w)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2))
    if args.plot and len(y):
        plot_overview(args.plot, x, y, all_removed, total)
    print(f"kept {len(y)} rows, cleaned files in {args.out}")


if __name__ == "__main__":
    main()
