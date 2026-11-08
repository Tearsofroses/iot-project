"""T10 + N06: monitoring/control web app on the gateway (FastAPI).

Pages: / (single-page UI in static/index.html). JSON API:
  GET  /api/state                     all nodes, thresholds, cloud link, anomaly score
  GET  /api/history/{node}?seconds=   time series for charts
  POST /api/nodes/{node}/rpc          {"method": "...", "params": {...}} -> node reply
  GET  /api/events?limit=&node=&severity=
  GET  /api/events/{id}               with the 10-minute snapshot (chart around the event)
  POST /api/events/{id}/ack, DELETE /api/events
  GET/POST /api/record[/start|/stop]  T05 labelled data recording
  GET  /api/datasets, /api/datasets/{name}
  POST /api/train, GET /api/train     run ml/train.py on the recorded data
  GET  /api/firmware, /fw/{name}      OTA images (T14)
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from ..hub import Hub
from ..ota import list_firmware

STATIC = Path(__file__).parent / "static"
REPO = Path(__file__).resolve().parents[4]  # gateway/src/greenhouse_gw/web -> repo root


class Rpc(BaseModel):
    method: str
    params: dict = {}


class RecordStart(BaseModel):
    name: str = "session"
    need_fan: int = 0
    need_mist: int = 0
    need_light: int = 0


class Trainer:
    def __init__(self, datasets: Path) -> None:
        self.datasets = datasets
        self.proc: subprocess.Popen | None = None
        self.log = ""
        self.started = 0.0

    def start(self) -> dict:
        if self.proc and self.proc.poll() is None:
            raise HTTPException(409, "training already running")
        script = REPO / "ml" / "train.py"
        py = os.environ.get("GH_ML_PYTHON", sys.executable)
        data = [str(self.datasets / "*.csv"), str(REPO / "ml" / "data" / "*.csv")]
        self.log, self.started = "", time.time()
        self.proc = subprocess.Popen([py, str(script), "--data", *data], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, cwd=REPO / "ml")
        threading.Thread(target=self._pump, daemon=True).start()
        return self.status()

    def _pump(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            self.log = (self.log + line)[-20000:]

    def status(self) -> dict:
        if not self.proc:
            return {"state": "idle"}
        rc = self.proc.poll()
        return {"state": "running" if rc is None else ("done" if rc == 0 else "failed"),
                "returncode": rc, "seconds": round(time.time() - self.started), "log": self.log[-4000:]}


def create_app(hub: Hub, firmware_dir: Path, datasets_dir: Path) -> FastAPI:
    app = FastAPI(title="Greenhouse gateway", version="1.0.0")
    trainer = Trainer(datasets_dir)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (STATIC / "index.html").read_text(encoding="utf-8")

    @app.get("/api/state")
    def state() -> dict:
        return hub.state()

    @app.get("/api/history/{node}")
    def history(node: str, seconds: float = 1800) -> dict:
        if node not in hub.nodes:
            raise HTTPException(404, "unknown node")
        return hub.history_of(node, seconds)

    @app.post("/api/nodes/{node}/rpc")
    def rpc(node: str, body: Rpc) -> dict:
        if node not in hub.nodes:
            raise HTTPException(404, "unknown node")
        return hub.command(node, body.method, body.params)

    @app.get("/api/events")
    def events(limit: int = 100, node: str | None = None, severity: str | None = None) -> list[dict]:
        return hub.events.list(limit, node, severity)

    @app.get("/api/events/{event_id}")
    def event(event_id: int) -> dict:
        ev = hub.events.get(event_id)
        if not ev:
            raise HTTPException(404, "no such event")
        return ev

    @app.post("/api/events/{event_id}/ack")
    def ack(event_id: int) -> dict:
        return {"ok": hub.events.ack(event_id)}

    @app.delete("/api/events")
    def clear() -> dict:
        return {"deleted": hub.events.clear()}

    @app.get("/api/record")
    def record_status() -> dict:
        return hub.recorder.status()

    @app.post("/api/record/start")
    def record_start(body: RecordStart) -> dict:
        return hub.recorder.start(body.name, body.need_fan, body.need_mist, body.need_light)

    @app.post("/api/record/stop")
    def record_stop() -> dict:
        return hub.recorder.stop()

    @app.get("/api/datasets")
    def datasets() -> list[dict]:
        return hub.recorder.datasets()

    @app.get("/api/datasets/{name}")
    def dataset(name: str) -> FileResponse:
        p = (datasets_dir / name).resolve()
        if p.parent != datasets_dir.resolve() or not p.exists():
            raise HTTPException(404, "no such dataset")
        return FileResponse(p, media_type="text/csv", filename=p.name)

    @app.post("/api/train")
    def train() -> dict:
        return trainer.start()

    @app.get("/api/train")
    def train_status() -> dict:
        return trainer.status()

    @app.get("/api/firmware")
    def firmware() -> list[dict]:
        return list_firmware(firmware_dir)

    @app.get("/fw/{name}")
    def fw(name: str) -> FileResponse:
        p = (firmware_dir / name).resolve()
        if p.parent != firmware_dir.resolve() or not p.exists():
            raise HTTPException(404, "no such firmware")
        return FileResponse(p, media_type="application/octet-stream")

    return app
