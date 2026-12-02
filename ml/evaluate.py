"""Evaluate the greenhouse TinyML model and draw the report figures (T04 / T05 evidence).

    python evaluate.py                         # 50 random splits, writes out/plots/*.png + out/eval_summary.json
    python evaluate.py --splits 100 --split-mode chrono --data 'data/*.csv'

What it does (all on CPU, a few minutes):
  1. REPEATED SPLITS. For every seed it draws a new 80/20 split, TRAINS A FRESH MODEL on the 80 % and
     scores the 20 %. Mean +- std over the seeds says how much the number depends on luck. (Scoring one
     already-trained model on many splits would not: the model has seen most of those "test" rows.)
  2. DEPLOYED MODEL. Weights are read from the firmware header model_weights.h and run with a numpy
     forward pass identical to gh_infer.h, on the same test split as train.py (seed 1). Confusion
     matrices, score histograms, reliability diagram, threshold sweep, decision regions and the sensor
     noise test below therefore describe the model that is flashed, not a retrained copy.
  3. LEARNING CURVE: accuracy vs number of training rows (how much recorded data is enough).
  4. BAYES BOUND: the synthetic labels are drawn from known probabilities (synth.py), so the best any
     model can score on them is known. A test accuracy near that bound proves nothing about real
     greenhouses; it only shows the network learned the rule. Said plainly in the report.

--split-mode chrono holds out the LAST 20 % OF EVERY CSV FILE instead of random rows. Use it for recorded
data: consecutive samples of a session are almost identical, so random row splits leak.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import math
import re
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from train import FEATURES, OUTPUTS, metrics  # noqa: E402  (same labels, same metric code as training)
import synth  # noqa: E402

FW_WEIGHTS = HERE.parent / "firmware" / "sensor_node" / "include" / "model_weights.h"
COLORS = {"need_fan": "#D55E00", "need_mist": "#0072B2", "need_light": "#E69F00"}
NICE = {"need_fan": "fan", "need_mist": "mist pump", "need_light": "grow light"}
# Sensor accuracy assumed for the noise test: DHT20 +-0.5 C / +-3 %RH (datasheet); light and soil are
# ADC readings of cheap modules, 3 percentage points is an assumption, not a measurement.
SENSOR_SIGMA = np.array([0.5, 3.0, 3.0, 3.0], np.float32)


# ----------------------------------------------------------------------------- data
def load_rows(patterns: list[str]):
    files = sorted({f for p in patterns for f in glob.glob(p)})
    if not files:
        raise SystemExit(f"no CSV files match {patterns}")
    xs, ys, grp, syn = [], [], [], []
    for gi, fn in enumerate(files):
        with open(fn, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    x = [float(row[k]) for k in FEATURES]
                    y = [int(float(row[k])) for k in OUTPUTS]
                except (KeyError, ValueError):
                    continue
                if not all(math.isfinite(v) for v in x):
                    continue
                xs.append(x), ys.append(y), grp.append(gi), syn.append(row.get("source") == "synthetic")
    return (np.array(xs, np.float32), np.array(ys, np.float32), np.array(grp), np.array(syn), files)


def make_split(n: int, seed: int, groups: np.ndarray, mode: str):
    if mode == "chrono":
        te = np.concatenate([np.where(groups == g)[0][int(0.8 * (groups == g).sum()):] for g in np.unique(groups)])
        return np.setdiff1d(np.arange(n), te), te
    idx = np.random.default_rng(seed).permutation(n)   # identical to train.py for seed 1
    cut = int(0.8 * n)
    return idx[:cut], idx[cut:]


# ----------------------------------------------------------------------------- deployed model (numpy)
class HeaderModel:
    """Forward pass of firmware/sensor_node/include/model_weights.h (same maths as gh_infer.h)."""

    def __init__(self, path: Path) -> None:
        t = Path(path).read_text()
        num = lambda name: int(re.search(rf"#define {name} (\d+)", t).group(1))
        arr = lambda name: np.array([float(v.strip().rstrip("f")) for v in
                                     re.search(rf"{name}\[\d+\]\s*=\s*\{{([^}}]*)\}}", t).group(1).split(",")], np.float32)
        n_in, n1, n2, n_out = num("GH_N_IN"), num("GH_N_H1"), num("GH_N_H2"), num("GH_N_OUT")
        self.mean, self.std = arr("GH_MEAN"), arr("GH_STD")
        self.w = [arr("GH_W1").reshape(n_in, n1), arr("GH_W2").reshape(n1, n2), arr("GH_W3").reshape(n2, n_out)]
        self.b = [arr("GH_B1"), arr("GH_B2"), arr("GH_B3")]
        self.params = sum(w.size for w in self.w) + sum(b.size for b in self.b)

    def __call__(self, x: np.ndarray) -> np.ndarray:
        h = (np.asarray(x, np.float32) - self.mean) / self.std
        h = np.maximum(h @ self.w[0] + self.b[0], 0)
        h = np.maximum(h @ self.w[1] + self.b[1], 0)
        return 1 / (1 + np.exp(-(h @ self.w[2] + self.b[2])))


# ----------------------------------------------------------------------------- keras helpers
def fit_keras(tf, build_model, x, y, tr, epochs: int, seed: int):
    tf.keras.backend.clear_session()
    tf.keras.utils.set_random_seed(seed)
    mean, std = x[tr].mean(0), x[tr].std(0) + 1e-6
    model = build_model(tf)
    model.fit((x[tr] - mean) / std, y[tr], epochs=epochs, batch_size=64, validation_split=0.1, verbose=0)
    return lambda xx: model((np.asarray(xx, np.float32) - mean) / std, training=False).numpy()


# ----------------------------------------------------------------------------- plots
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.alpha": 0.25, "figure.dpi": 100, "savefig.dpi": 160})
    return plt


def save(fig, out: Path, name: str) -> None:
    if fig.get_layout_engine() is None:
        fig.tight_layout()
    fig.savefig(out / name)
    import matplotlib.pyplot as plt
    plt.close(fig)
    print("  wrote", name)


def plot_splits(plt, out, per_split: dict, n: int) -> None:
    fig, ax = plt.subplots(2, 3, figsize=(11, 5.2), sharey="row")
    for j, o in enumerate(OUTPUTS):
        for i, m in enumerate(("accuracy", "f1")):
            v = np.array(per_split[o][m])
            ax[i, j].hist(v, bins=18, color=COLORS[o], alpha=0.85, edgecolor="white")
            ax[i, j].axvline(v.mean(), color="black", lw=1.2)
            ax[i, j].set_title(f"{NICE[o]}: {m}  {v.mean():.3f} ± {v.std():.3f}")
            ax[i, j].set_xlabel(m)
        ax[0, j].set_ylabel("number of splits")
        ax[1, j].set_ylabel("number of splits")
    fig.suptitle(f"Test metrics over {n} random 80/20 splits, a fresh model trained for each split")
    save(fig, out, "splits_distribution.png")


def plot_confusion(plt, out, y, p) -> None:
    fig, ax = plt.subplots(2, 3, figsize=(10, 6))
    for j, o in enumerate(OUTPUTS):
        t, q = y[:, j].astype(int), (p[:, j] > 0.5).astype(int)
        cm = np.array([[((t == a) & (q == b)).sum() for b in (0, 1)] for a in (0, 1)])
        for i, (mat, fmt) in enumerate(((cm, "{:d}"), (cm / cm.sum(1, keepdims=True), "{:.1%}"))):
            a = ax[i, j]
            a.imshow(mat, cmap="Blues", vmin=0, vmax=mat.max() if i == 0 else 1)
            for r in (0, 1):
                for c in (0, 1):
                    a.text(c, r, fmt.format(mat[r, c]), ha="center", va="center",
                           color="white" if mat[r, c] > mat.max() * 0.55 else "black", fontsize=11)
            a.set_xticks([0, 1], ["off", "on"]), a.set_yticks([0, 1], ["off", "on"])
            a.set_xlabel("predicted"), a.set_ylabel("true label"), a.grid(False)
            a.set_title(f"{NICE[o]} ({'counts' if i == 0 else 'row-normalised'})")
    save(fig, out, "confusion_matrices.png")


def plot_scores(plt, out, y, p) -> None:
    fig, ax = plt.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    for j, o in enumerate(OUTPUTS):
        t = y[:, j].astype(int)
        bins = np.linspace(0, 1, 21)
        ax[j].hist(p[t == 0, j], bins=bins, color="#56B4E9", alpha=0.8, label="label off")
        ax[j].hist(p[t == 1, j], bins=bins, color="#D55E00", alpha=0.7, label="label on")
        ax[j].axvline(0.5, color="black", ls="--", lw=1)
        ax[j].set_title(NICE[o]), ax[j].set_xlabel("model score")
    ax[0].set_ylabel("test rows"), ax[0].legend(frameon=False)
    save(fig, out, "score_distribution.png")


def reliability(y, p, bins: int = 10):
    edges = np.linspace(0, 1, bins + 1)
    which = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    conf, acc, cnt = [], [], []
    for b in range(bins):
        m = which == b
        if m.any():
            conf.append(p[m].mean()), acc.append(y[m].mean()), cnt.append(int(m.sum()))
    conf, acc, cnt = np.array(conf), np.array(acc), np.array(cnt)
    return conf, acc, cnt, float((cnt / cnt.sum() * np.abs(acc - conf)).sum())


def plot_reliability(plt, out, y, p) -> dict:
    fig, ax = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
    ece = {}
    for j, o in enumerate(OUTPUTS):
        conf, acc, cnt, ece[o] = reliability(y[:, j], p[:, j])
        ax[j].plot([0, 1], [0, 1], color="grey", ls="--", lw=1)
        ax[j].plot(conf, acc, "o-", color=COLORS[o])
        for c, a, n in zip(conf, acc, cnt):
            ax[j].annotate(str(n), (c, a), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=7)
        ax[j].set_title(f"{NICE[o]}: ECE = {ece[o]:.3f}"), ax[j].set_xlabel("mean predicted score")
    ax[0].set_ylabel("observed fraction 'on'")
    fig.suptitle("Reliability diagram (numbers = rows per bin)")
    save(fig, out, "reliability.png")
    return ece


def plot_threshold(plt, out, y, p) -> dict:
    ths = np.linspace(0.05, 0.95, 91)
    fig, ax = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
    best = {}
    for j, o in enumerate(OUTPUTS):
        t = y[:, j].astype(int)
        rows = []
        for th in ths:
            q = p[:, j] > th
            tp, fp = int((q & (t == 1)).sum()), int((q & (t == 0)).sum())
            fn, tn = int((~q & (t == 1)).sum()), int((~q & (t == 0)).sum())
            pr = tp / (tp + fp) if tp + fp else 1.0
            rc = tp / (tp + fn) if tp + fn else 0.0
            rows.append((pr, rc, 2 * pr * rc / (pr + rc) if pr + rc else 0.0, (tp + tn) / len(t)))
        r = np.array(rows)
        for k, (lab, c) in enumerate((("precision", "#0072B2"), ("recall", "#D55E00"), ("F1", "black"), ("accuracy", "#009E73"))):
            ax[j].plot(ths, r[:, k], label=lab, color=c, lw=1.6 if lab == "F1" else 1.1)
        i = int(r[:, 2].argmax())
        best[o] = {"threshold": round(float(ths[i]), 2), "f1": round(float(r[i, 2]), 4)}
        ax[j].axvline(0.5, color="grey", ls="--", lw=1)
        ax[j].set_title(f"{NICE[o]}: best F1 at τ = {ths[i]:.2f}"), ax[j].set_xlabel("decision threshold τ")
    ax[0].legend(frameon=False, fontsize=8, loc="lower center")
    save(fig, out, "threshold_sweep.png")
    return best


def plot_training(plt, out, hist: dict) -> None:
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.4))
    ep = np.arange(1, len(hist["loss"]) + 1)
    ax[0].plot(ep, hist["loss"], label="train"), ax[0].plot(ep, hist["val_loss"], label="validation")
    ax[0].set_ylabel("binary cross-entropy"), ax[0].set_ylim(top=min(max(hist["loss"]), 1.0))
    ax[1].plot(ep, hist["binary_accuracy"], label="train"), ax[1].plot(ep, hist["val_binary_accuracy"], label="validation")
    ax[1].set_ylabel("binary accuracy (3 outputs averaged)")
    for a in ax:
        a.set_xlabel("epoch"), a.legend(frameon=False)
    fig.suptitle("Training curves of the reference run (seed 1)")
    save(fig, out, "training_curves.png")


def plot_decision(plt, out, model: HeaderModel, x, y, syn) -> dict:
    """Score map over the two inputs that drive each output, other inputs fixed; dashed line = score 0.5
    of the generating rule (synthetic data) so the learned boundary can be compared with the truth."""
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.0), constrained_layout=True)
    gap = {}
    specs = [("need_fan", 0, 1, (15, 42), (20, 100), "temperature (°C)", "humidity (%)", {2: 50.0, 3: 50.0}),
             ("need_mist", 3, 1, (0, 100), (20, 100), "soil moisture (%)", "humidity (%)", {0: 30.0, 2: 50.0}),
             ("need_light", 2, 3, (0, 100), (0, 100), "light (%)", "soil moisture (%)", {0: 25.0, 1: 65.0})]
    for a, (o, i, k, xr, yr, xl, yl, fixed) in zip(ax, specs):
        gx, gy = np.meshgrid(np.linspace(*xr, 120), np.linspace(*yr, 120))
        grid = np.zeros((gx.size, 4), np.float32)
        for c, v in fixed.items():
            grid[:, c] = v
        grid[:, i], grid[:, k] = gx.ravel(), gy.ravel()
        s = model(grid)[:, OUTPUTS.index(o)].reshape(gx.shape)
        truth = np.array([synth.label_probs(*row)[OUTPUTS.index(o)] for row in grid]).reshape(gx.shape)
        gap[o] = float(np.abs(s - truth).mean())
        im = a.pcolormesh(gx, gy, s, cmap="RdYlBu_r", vmin=0, vmax=1, shading="auto")
        a.contour(gx, gy, s, levels=[0.5], colors="black", linewidths=1.4)
        a.contour(gx, gy, truth, levels=[0.5], colors="black", linewidths=1.2, linestyles="--")
        sel = syn & np.all([np.abs(x[:, c] - v) < (8 if c != 0 else 4) for c, v in fixed.items()], axis=0)
        a.scatter(x[sel, i], x[sel, k], c=y[sel, OUTPUTS.index(o)], cmap="coolwarm", s=6, edgecolor="none", alpha=0.45)
        a.set_xlabel(xl), a.set_ylabel(yl), a.grid(False)
        a.set_title(f"{NICE[o]} (fixed: " + ", ".join(f"{FEATURES[c]}={v:g}" for c, v in fixed.items()) + ")", fontsize=8.5)
    fig.colorbar(im, ax=list(ax), shrink=0.85, pad=0.02, label="model score")
    fig.suptitle("Learned decision regions (solid: score 0.5; dashed: generating rule; dots: nearby training rows)")
    save(fig, out, "decision_regions.png")
    return gap


def plot_noise(plt, out, model: HeaderModel, x, y, rng) -> dict:
    ks = [0, 0.5, 1, 2, 3, 4]
    table = {o: [] for o in OUTPUTS}
    for k in ks:
        accs = []
        for _ in range(20 if k else 1):
            p = model(x + rng.normal(0, 1, x.shape).astype(np.float32) * SENSOR_SIGMA * k)
            accs.append([((p[:, j] > 0.5) == (y[:, j] > 0.5)).mean() for j in range(3)])
        for j, o in enumerate(OUTPUTS):
            table[o].append(round(float(np.mean(np.array(accs)[:, j])), 4))
    fig, ax = plt.subplots(figsize=(6.2, 3.8))
    for o in OUTPUTS:
        ax.plot(ks, table[o], "o-", color=COLORS[o], label=NICE[o])
    ax.set_xlabel("sensor noise, multiples of (0.5 °C, 3 %RH, 3 %, 3 %)"), ax.set_ylabel("test accuracy")
    ax.set_title("Accuracy when Gaussian noise is added to the inputs"), ax.legend(frameon=False)
    save(fig, out, "noise_robustness.png")
    return {"sigma": SENSOR_SIGMA.tolist(), "multiples": ks, "accuracy": table}


def plot_learning(plt, out, curve: dict) -> None:
    fig, ax = plt.subplots(figsize=(6.2, 3.8))
    sizes = curve["sizes"]
    for o in OUTPUTS:
        m, s = np.array(curve[o]["mean"]), np.array(curve[o]["std"])
        ax.errorbar(sizes, m, yerr=s, fmt="o-", capsize=3, color=COLORS[o], label=NICE[o])
    ax.set_xscale("log"), ax.set_xlabel("training rows (log scale)"), ax.set_ylabel("accuracy on the fixed test set")
    ax.set_title("Learning curve: how much data is enough"), ax.legend(frameon=False)
    save(fig, out, "learning_curve.png")


def plot_architecture(plt, out, sizes=(4, 16, 8, 3)) -> None:
    fig, ax = plt.subplots(figsize=(8.5, 3.6))
    ax.axis("off")
    names = ["input", "dense + ReLU", "dense + ReLU", "dense + sigmoid"]
    labels = [FEATURES, None, None, [NICE[o] for o in OUTPUTS]]
    pos = []
    for li, n in enumerate(sizes):
        ys = -(np.arange(n) - (n - 1) / 2) * 0.55   # first node on top
        pos.append([(li * 2.6, v) for v in ys])
    for a, b in zip(pos, pos[1:]):
        for (x0, y0) in a:
            for (x1, y1) in b:
                ax.plot([x0, x1], [y0, y1], color="#999999", lw=0.25, alpha=0.5, zorder=1)
    for li, pts in enumerate(pos):
        ax.scatter(*zip(*pts), s=90, color=["#56B4E9", "#9aa0a6", "#9aa0a6", "#D55E00"][li], zorder=2, edgecolor="white")
        ax.text(li * 2.6, 4.5, f"{names[li]}\n({sizes[li]})", ha="center", va="bottom", fontsize=9)
        if labels[li]:
            for (x0, y0), lab in zip(pts, labels[li]):
                ax.text(x0 + (-0.25 if li == 0 else 0.25), y0, lab, ha="right" if li == 0 else "left", va="center", fontsize=8)
    params = sum(a * b + b for a, b in zip(sizes, sizes[1:]))
    ax.set_xlim(-1.6, 9.8), ax.set_ylim(-6.0, 6.2)
    ax.text(3.9, -5.5, f"{params} parameters; scores > 0.5 become relay decisions", ha="center", fontsize=9)
    save(fig, out, "nn_architecture.png")


# ----------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", nargs="+", default=[str(HERE / "data" / "*.csv")])
    ap.add_argument("--splits", type=int, default=50, help="number of random splits, each trains a fresh model")
    ap.add_argument("--epochs", type=int, default=120)
    ap.add_argument("--split-mode", choices=["random", "chrono"], default="random")
    ap.add_argument("--weights", type=Path, default=FW_WEIGHTS, help="model_weights.h of the deployed model")
    ap.add_argument("--out", type=Path, default=HERE / "out")
    ap.add_argument("--learning-seeds", type=int, default=5)
    ap.add_argument("--skip-train", action="store_true", help="only the plots that need no retraining")
    args = ap.parse_args()

    plt = _plt()
    import tensorflow as tf
    from train import build_model

    plots = args.out / "plots"
    plots.mkdir(parents=True, exist_ok=True)
    x, y, groups, syn, files = load_rows(args.data)
    n = len(x)
    summary: dict = {"rows": n, "files": [Path(f).name for f in files], "split_mode": args.split_mode,
                     "synthetic_rows": int(syn.sum()), "tensorflow": tf.__version__, "epochs": args.epochs}
    print(f"{n} rows from {len(files)} file(s), split mode {args.split_mode}")

    # 1. repeated splits, fresh model each ------------------------------------------------------------------
    if not args.skip_train:
        per = {o: {"accuracy": [], "precision": [], "recall": [], "f1": []} for o in OUTPUTS}
        t0 = time.time()
        for s in range(1, args.splits + 1):
            tr, te = make_split(n, s, groups, args.split_mode)
            pred = fit_keras(tf, build_model, x, y, tr, args.epochs, s)
            m = metrics(y[te], pred(x[te]))
            for o in OUTPUTS:
                for k in per[o]:
                    per[o][k].append(m[o][k])
            if s % 10 == 0 or s == args.splits:
                print(f"  split {s}/{args.splits}  {time.time() - t0:.0f}s")
            if args.split_mode == "chrono":
                break   # the chronological split has no randomness except training; one run is enough
        summary["splits"] = {"n": len(per[OUTPUTS[0]]["accuracy"]),
                             **{o: {k: {"mean": round(float(np.mean(v)), 4), "std": round(float(np.std(v)), 4),
                                        "min": round(float(np.min(v)), 4), "max": round(float(np.max(v)), 4)}
                                   for k, v in per[o].items()} for o in OUTPUTS}}
        plot_splits(plt, plots, per, len(per[OUTPUTS[0]]["accuracy"]))

    # 2. the deployed model on the train.py reference split ----------------------------------------------------
    model = HeaderModel(args.weights)
    tr, te = make_split(n, 1, groups, args.split_mode)
    p = model(x[te])
    ref = metrics(y[te], p)
    summary["deployed"] = {"weights": str(args.weights.name), "parameters": model.params,
                           "test_rows": int(len(te)), **{o: ref[o] for o in OUTPUTS}}
    npz = args.out / "ref_split.npz"
    if npz.exists():
        d = np.load(npz)
        if len(d["p_test"]) == len(te) and np.allclose(d["x_test"], x[te]):
            summary["deployed"]["max_abs_diff_numpy_vs_keras"] = float(np.abs(d["p_test"] - p).max())
    plot_confusion(plt, plots, y[te], p)
    plot_scores(plt, plots, y[te], p)
    summary["deployed"]["ece"] = plot_reliability(plt, plots, y[te], p)
    summary["deployed"]["best_threshold"] = plot_threshold(plt, plots, y[te], p)
    hist_path = args.out / "history.json"
    if hist_path.exists():
        plot_training(plt, plots, json.loads(hist_path.read_text()))
    summary["deployed"]["decision_map_mean_abs_gap_to_rule"] = plot_decision(plt, plots, model, x, y, syn)
    summary["noise_test"] = plot_noise(plt, plots, model, x[te], y[te], np.random.default_rng(5))
    plot_architecture(plt, plots)

    # 3. Bayes bound of the synthetic labels --------------------------------------------------------------------
    te_syn = te[syn[te]]
    if len(te_syn):
        pr = np.array([synth.label_probs(*row) for row in x[te_syn]])
        summary["bayes_bound_synthetic_test"] = {
            o: {"expected_accuracy": round(float(np.maximum(pr[:, j], 1 - pr[:, j]).mean()), 4),
                "rule_accuracy_on_labels": round(float(((pr[:, j] > 0.5) == (y[te_syn, j] > 0.5)).mean()), 4),
                "model_accuracy": round(float(((p[np.isin(te, te_syn)][:, j] > 0.5) == (y[te_syn, j] > 0.5)).mean()), 4)}
            for j, o in enumerate(OUTPUTS)}

    # 4. learning curve ----------------------------------------------------------------------------------------
    if not args.skip_train:
        sizes = [s for s in (100, 250, 500, 1000, 2000, 3200) if s <= len(tr)]
        curve = {"sizes": sizes, **{o: {"mean": [], "std": []} for o in OUTPUTS}}
        for size in sizes:
            accs = []
            for seed in range(args.learning_seeds):
                sub = np.random.default_rng(100 + seed).choice(tr, size=size, replace=False)
                pred = fit_keras(tf, build_model, x, y, sub, args.epochs, 100 + seed)
                q = pred(x[te])
                accs.append([((q[:, j] > 0.5) == (y[te, j] > 0.5)).mean() for j in range(3)])
            a = np.array(accs)
            for j, o in enumerate(OUTPUTS):
                curve[o]["mean"].append(round(float(a[:, j].mean()), 4))
                curve[o]["std"].append(round(float(a[:, j].std()), 4))
            print(f"  learning curve n={size}: " + " ".join(f"{curve[o]['mean'][-1]:.3f}" for o in OUTPUTS))
        summary["learning_curve"] = curve
        plot_learning(plt, plots, curve)

    (args.out / "eval_summary.json").write_text(json.dumps(summary, indent=2))
    print(f"\nwrote {args.out / 'eval_summary.json'} and figures in {plots}")


if __name__ == "__main__":
    main()
