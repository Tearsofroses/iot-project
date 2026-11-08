import json

from fastapi.testclient import TestClient

from greenhouse_gw.web.app import create_app


def test_web_api(hub, tmp_path):
    fw = tmp_path / "fw"
    fw.mkdir()
    (fw / "gh-sensor-1.1.0.bin").write_bytes(b"\x01\x02")
    c = TestClient(create_app(hub, fw, tmp_path / "ds"))
    assert "Greenhouse gateway" in c.get("/").text
    hub.handle_local("gh/gh-sensor-01/telemetry", json.dumps({"temp": 25, "hum": 60}).encode())
    st = c.get("/api/state").json()
    assert st["nodes"]["gh-sensor-01"]["online"] and st["cloud_online"]
    assert c.get("/api/history/gh-sensor-01").json()["temp"] == [25]
    assert c.get("/api/history/zzz").status_code == 404
    files = c.get("/api/firmware").json()
    assert files[0]["sha256"] == "a12871fee210fb8619291eaea194581cbd2531e4b23759d225f6806923f63222"
    assert c.get("/fw/gh-sensor-1.1.0.bin").content == b"\x01\x02"
    assert c.get("/fw/..%2Fsecret").status_code == 404
    assert c.post("/api/record/start", json={"name": "a b", "need_fan": 1}).json()["file"] == "a_b.csv"
    assert c.post("/api/record/stop").json()["recording"] is False
    assert c.get("/api/events").json() == []
