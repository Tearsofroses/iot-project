"""Print size and SHA-256 of a firmware image for the CoreIOT OTA package (T14).

    python tools/fw_info.py firmware/sensor_node/.pio/build/yolo_uno/firmware.bin
"""
import hashlib
import sys
from pathlib import Path

for name in sys.argv[1:]:
    data = Path(name).read_bytes()
    print(f"{name}\n  size   {len(data)}\n  sha256 {hashlib.sha256(data).hexdigest()}")
