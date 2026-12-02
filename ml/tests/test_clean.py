"""clean.py removes each kind of sensor fault, counts it, and leaves good rows alone.

    cd ml && python -m pytest tests -q        (numpy + pytest only, no TensorFlow)
"""
import csv
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import clean  # noqa: E402
from synth import COLUMNS  # noqa: E402


def _row(t, h, li, so, labels=(0, 0, 0)):
    return dict(zip(COLUMNS, [t, h, li, so, *labels, "recorded"]))


def _write(path: Path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def _good(n):
    """A slow, slightly noisy session: no fault anywhere."""
    return [_row(25 + 3 * math.sin(i / 40) + 0.1 * (i % 3), 60 + 5 * math.sin(i / 50) + 0.4 * (i % 4),
                 50 + 2 * (i % 5), 55 + (i % 3)) for i in range(n)]


def test_good_data_is_untouched_except_warmup(tmp_path):
    src = tmp_path / "good.csv"
    _write(src, _good(300))
    rows, info, _ = clean.clean_file(src, trim_start=5, stuck_run=30, k=5, n_sigma=5.0)
    assert info["rows_in"] == 300 and info["rows_out"] == 295
    assert {k: v for k, v in info["removed"].items() if v} == {"warmup": 5}


def test_each_fault_is_found_and_counted(tmp_path):
    rows = _good(300)
    rows[50]["temp"] = ""                       # unparsable (sensor returned nothing)
    rows[51]["hum"] = "nan"                     # unparsable
    rows[60]["hum"] = 140                       # out of range
    rows[61]["temp"] = -50                      # out of range
    rows[120]["temp"] = float(rows[120]["temp"]) + 15   # spike
    rows[200:240] = [_row(26.0, 61.0, 50.0, 55.0)] * 40  # frozen sensor: 40 identical rows
    src = tmp_path / "faulty.csv"
    _write(src, rows)
    kept, info, removed = clean.clean_file(src, trim_start=5, stuck_run=30, k=5, n_sigma=5.0)
    r = info["removed"]
    assert r["unparsable"] == 2
    assert r["range"] == 2
    assert r["warmup"] == 5
    assert r["stuck"] == 39                     # first row of the run is kept
    assert r["spike"] == 1
    assert info["rows_out"] == 300 - 2 - 2 - 5 - 39 - 1
    assert all(clean.RANGES["temp"][0] <= x["_x"][0] <= clean.RANGES["temp"][1] for x in kept)
    assert {why for _, why in removed} == {"range", "warmup", "stuck", "spike"}


def test_a_real_step_is_not_a_spike(tmp_path):
    """Heating the sensor (a step that lasts) must survive: only isolated samples are spikes."""
    rows = _good(300)
    for i in range(150, 300):
        rows[i]["temp"] = float(rows[i]["temp"]) + 8   # hair dryer on from sample 150
    src = tmp_path / "step.csv"
    _write(src, rows)
    _, info, _ = clean.clean_file(src, trim_start=0, stuck_run=30, k=5, n_sigma=5.0)
    assert info["removed"].get("spike", 0) == 0


def test_label_conflicts_are_counted_not_removed(tmp_path):
    # a whole session at 38 C labelled "fan not needed": the operator forgot to change the label
    rows = [_row(38 + 0.1 * (i % 3), 50 + 0.3 * (i % 4), 80, 60, labels=(0, 0, 0)) for i in range(60)]
    src = tmp_path / "labels.csv"
    _write(src, rows)
    kept, info, _ = clean.clean_file(src, trim_start=0, stuck_run=30, k=5, n_sigma=5.0)
    assert info["label_conflicts"]["need_fan"] == 60
    assert info["rows_out"] == 60            # conflicts are reported, never deleted
