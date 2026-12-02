"""evaluate.py: the numpy forward pass reads model_weights.h correctly, and the split matches train.py.

    cd ml && python -m pytest tests -q        (numpy + pytest only, no TensorFlow)
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import evaluate  # noqa: E402


def _floats(name, arr):
    return f"static const float {name}[{np.size(arr)}] = {{" + ", ".join(f"{v:.9e}f" for v in np.ravel(arr)) + "};\n"


def _header(path, mean, std, w, b):
    txt = "#define GH_N_IN 4\n#define GH_N_H1 3\n#define GH_N_H2 2\n#define GH_N_OUT 3\n"
    txt += _floats("GH_MEAN", mean) + _floats("GH_STD", std)
    for i, (wi, bi) in enumerate(zip(w, b), 1):
        txt += _floats(f"GH_W{i}", wi) + _floats(f"GH_B{i}", bi)
    path.write_text(txt)


def test_header_model_matches_a_hand_computed_forward_pass(tmp_path):
    rng = np.random.default_rng(0)
    mean, std = rng.normal(size=4).astype(np.float32), (rng.random(4) + 0.5).astype(np.float32)
    w = [rng.normal(size=(4, 3)).astype(np.float32), rng.normal(size=(3, 2)).astype(np.float32),
         rng.normal(size=(2, 3)).astype(np.float32)]
    b = [rng.normal(size=3).astype(np.float32), rng.normal(size=2).astype(np.float32), rng.normal(size=3).astype(np.float32)]
    hdr = tmp_path / "model_weights.h"
    _header(hdr, mean, std, w, b)
    m = evaluate.HeaderModel(hdr)
    assert m.params == 4 * 3 + 3 + 3 * 2 + 2 + 2 * 3 + 3

    x = rng.normal(size=(5, 4)).astype(np.float32)
    h = (x - mean) / std
    h = np.maximum(h @ w[0] + b[0], 0)
    h = np.maximum(h @ w[1] + b[1], 0)
    expect = 1 / (1 + np.exp(-(h @ w[2] + b[2])))
    assert np.allclose(m(x), expect, atol=1e-6)


def test_random_split_is_the_one_train_py_uses():
    n = 1000
    tr, te = evaluate.make_split(n, 1, np.zeros(n, int), "random")
    idx = np.random.default_rng(1).permutation(n)
    assert np.array_equal(tr, idx[:800]) and np.array_equal(te, idx[800:])


def test_chrono_split_holds_out_the_last_fifth_of_every_file():
    groups = np.array([0] * 100 + [1] * 50)
    tr, te = evaluate.make_split(150, 1, groups, "chrono")
    assert list(te) == list(range(80, 100)) + list(range(140, 150))
    assert len(tr) + len(te) == 150 and not set(tr) & set(te)
