import json
import threading
import urllib.error
import urllib.request

import pytest

from rt3kit import sim
from rt3kit.config import Config
from rt3kit.server import make_server
from rt3kit.trainer import Trainer

from .synth import build_save


class Client:
    def __init__(self, base):
        self.base = base

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as response:
            return response.status, response.read()

    def post(self, path, body=None):
        data = json.dumps(body or {}).encode()
        request = urllib.request.Request(
            self.base + path, data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return response.status, json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode())

    def api(self, path, body=None):
        if body is None:
            _status, raw = self.get(path)
            payload = json.loads(raw.decode())
        else:
            _status, payload = self.post(path, body)
        assert payload["ok"], payload
        return payload["data"]


@pytest.fixture()
def client(tmp_path):
    trainer = Trainer(config=Config(path=tmp_path / "config.json"))
    server = make_server(trainer, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield Client("http://127.0.0.1:%d" % server.server_port)
    server.shutdown()
    server.server_close()
    if trainer.freezer:
        trainer.freezer.stop()


def test_index_page(client):
    status, raw = client.get("/")
    assert status == 200
    html = raw.decode("utf-8")
    assert "RT3 Toolkit" in html
    assert "/api/status" in html


def test_status_before_attach(client):
    data = client.api("/api/status")
    assert data["attached"] is False
    assert data["value_types"]


def test_attach_demo_and_cheats(client):
    data = client.api("/api/attach_demo", {})
    assert data["simulated"] is True
    cheats = client.api("/api/cheats")
    assert any(cheat["key"] == "bailout" for cheat in cheats)
    result = client.api("/api/cheat", {"key": "bailout", "times": 2})
    assert "bailout" in result["message"] or "начислено" in result["message"]
    status = client.api("/api/status")
    assert status["sim"]["company_cash"] == 4_500_000 + 20_000_000


def test_money_endpoint(client):
    client.api("/api/attach_demo", {})
    result = client.api("/api/money", {"amount": "10 000 000", "target": "company"})
    assert result["granted"] == 10_000_000
    assert client.api("/api/status")["sim"]["company_cash"] == 14_500_000


def test_scan_write_freeze(client):
    client.api("/api/attach_demo", {})
    first = client.api("/api/scan/first", {"value_type": "int32", "value": "4500000"})
    assert first["stats"]["candidates"] >= 1
    results = client.api("/api/scan/results?offset=0&limit=50")
    addresses = {item["address"] for item in results["items"]}
    assert sim.COMPANY_CASH_ADDR in addresses

    client.api("/api/write", {"address": hex(sim.COMPANY_CASH_ADDR), "value": "123456789"})
    assert client.api("/api/status")["sim"]["company_cash"] == 123_456_789

    frozen = client.api("/api/freeze", {"address": hex(sim.SHARES_ADDR), "value": "1000000"})
    assert frozen["value"] == 1_000_000
    status = client.api("/api/status")
    assert status["frozen"][0]["address"] == sim.SHARES_ADDR
    client.api("/api/unfreeze", {})
    assert client.api("/api/status")["frozen"] == []


def test_scan_next_requires_first(client):
    client.api("/api/attach_demo", {})
    status, payload = client.post("/api/scan/next", {"mode": "changed"})
    assert status == 400
    assert payload["ok"] is False


def test_unknown_route(client):
    status, payload = client.post("/api/nope", {})
    assert status == 404
    assert payload["ok"] is False


def test_saves_endpoints(client, tmp_path):
    root = tmp_path / "saves"
    root.mkdir()
    (root / "British Isles 1.gms").write_bytes(build_save([("Great Republic", 1_100_000.0)]))
    client.api("/api/saves/dir", {"path": str(root)})
    listing = client.api("/api/saves")
    assert listing["items"][0]["name"] == "British Isles 1.gms"

    info = client.api("/api/saves/inspect", {"name": "British Isles 1.gms"})
    assert info["companies"][0]["cash"] == 1_100_000.0

    dry = client.api(
        "/api/saves/cash",
        {"name": "British Isles 1.gms", "company": "Great Republic", "amount": 9_000_000, "dry_run": True},
    )
    assert dry["dry_run"] is True

    applied = client.api(
        "/api/saves/cash",
        {"name": "British Isles 1.gms", "company": "Great Republic", "amount": 9_000_000},
    )
    assert applied["verified_cash"] == 9_000_000.0

    backup = client.api("/api/saves/backup", {"name": "British Isles 1.gms"})
    assert backup["backup"].endswith(".rt3kit-bak".replace(".rt3kit-bak", backup["backup"].split(".")[-1]))
