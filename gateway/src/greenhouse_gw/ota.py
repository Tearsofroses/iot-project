"""T14: firmware files served by the gateway at /fw/<name>, with size and SHA-256 for CoreIOT."""
from __future__ import annotations

import hashlib
from pathlib import Path


def fw_info(path: Path) -> dict:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return {"name": path.name, "size": path.stat().st_size, "sha256": h.hexdigest()}


def list_firmware(folder: Path) -> list[dict]:
    if not folder.exists():
        return []
    return [fw_info(p) for p in sorted(folder.glob("*.bin"))]
