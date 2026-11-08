"""T05: record labelled training rows from live telemetry (gateway Data tab)."""
from __future__ import annotations

import csv
import re
import threading
import time
from pathlib import Path

COLUMNS = ["temp", "hum", "light", "soil", "need_fan", "need_mist", "need_light", "source"]


class Recorder:
    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)
        self._lock = threading.Lock()
        self.active: dict | None = None  # {"file", "labels", "rows", "started"}

    def start(self, name: str, fan: int, mist: int, light: int) -> dict:
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", name or "session") or "session"
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{safe}.csv"
        with self._lock:
            new = not path.exists()
            f = path.open("a", newline="")
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            if new:
                w.writeheader()
            self.active = {"file": path, "fh": f, "writer": w, "rows": 0, "started": time.time(),
                           "labels": {"need_fan": int(bool(fan)), "need_mist": int(bool(mist)),
                                      "need_light": int(bool(light))}}
        return self.status()

    def stop(self) -> dict:
        with self._lock:
            if self.active:
                self.active["fh"].close()
            st, self.active = self._status_locked(), None
        st["recording"] = False
        return st

    def feed(self, values: dict) -> bool:
        with self._lock:
            if not self.active or not all(isinstance(values.get(k), (int, float)) for k in COLUMNS[:4]):
                return False
            row = {k: values[k] for k in COLUMNS[:4]}
            row.update(self.active["labels"], source="recorded")
            self.active["writer"].writerow(row)
            self.active["fh"].flush()
            self.active["rows"] += 1
            return True

    def _status_locked(self) -> dict:
        if not self.active:
            return {"recording": False}
        a = self.active
        return {"recording": True, "file": a["file"].name, "rows": a["rows"], "labels": a["labels"],
                "seconds": round(time.time() - a["started"])}

    def status(self) -> dict:
        with self._lock:
            return self._status_locked()

    def datasets(self) -> list[dict]:
        if not self.folder.exists():
            return []
        out = []
        for p in sorted(self.folder.glob("*.csv")):
            with p.open() as f:
                rows = max(0, sum(1 for _ in f) - 1)
            out.append({"name": p.name, "rows": rows, "bytes": p.stat().st_size})
        return out
