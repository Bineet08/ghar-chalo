"""Set SAM_HTTP=1 to exercise a fresh local SAM session on port 3000."""
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from backend import api

ROW = dict(id="s1", name="Asha", gender="F", women_only=True, pickup="gate_a",
           destination="station_bsb", earliest=180, latest=240, luggage=1)


@pytest.fixture(autouse=True)
def reset_handler(monkeypatch):
    monkeypatch.setattr(api, "local", api.State())
    monkeypatch.setattr(api, "_store", lambda: None)


def call(method, path, status, data=None):
    body = data if isinstance(data, str) or data is None else json.dumps(data)
    if os.getenv("SAM_HTTP") == "1":
        req = Request("http://127.0.0.1:3000" + path, method=method,
                      headers={"Content-Type": "application/json"},
                      data=body.encode() if body is not None else None)
        try:
            response = urlopen(req, timeout=180)
        except HTTPError as exc:
            response = exc
        code, headers, raw = response.status, response.headers, response.read()
    else:
        resource = "/requests/{id}" if method == "DELETE" else path
        result = api.handler(dict(httpMethod=method, resource=resource, body=body,
                                  pathParameters={"id": path.split("/")[-1]}), None)
        code, headers, raw = result["statusCode"], result["headers"], result["body"]
    assert code == status, (method, path, raw)
    assert headers["Access-Control-Allow-Origin"] == "*"
    assert "application/json" in headers["Content-Type"]
    value = json.loads(raw)
    if status >= 400:
        assert value["error"]
    return value


def test_lifecycle():
    call("GET", "/plan", 404)
    assert call("POST", "/requests", 201, ROW) == ROW
    call("POST", "/requests", 400, ROW)
    assert call("GET", "/requests", 200) == [ROW]
    assert call("POST", "/solve", 200)["version"] == 1
    assert call("POST", "/solve", 200)["version"] == 2
    call("POST", "/requests", 201, ROW | {"id": "s2"})
    call("POST", "/delay", 400, {"request_id": "s1", "minutes": 1200})
    plan = call("POST", "/delay", 200, {"request_id": "s1", "minutes": 90})
    assert plan["version"] == 4 and plan["moved"][0]["request_id"] == "s1"
    assert call("GET", "/plan", 200) == plan
    assert call("GET", "/requests", 200)[0]["earliest"] == 270
    assert call("DELETE", "/requests/s1", 200)["version"] == 5
    call("DELETE", "/requests/s1", 404)
    assert call("DELETE", "/requests/s2", 200)["groups"] == []
    assert call("GET", "/requests", 200) == []


@pytest.mark.parametrize("data", ["{", [], {}, ROW | {"id": 2}, ROW | {"name": " "},
                                  ROW | {"gender": "M"}, ROW | {"women_only": 1},
                                  ROW | {"pickup": "airport"}, ROW | {"destination": []},
                                  ROW | {"latest": 189}, ROW | {"earliest": False},
                                  ROW | {"luggage": 5}, ROW | {"extra": True}])
def test_invalid_request(data):
    call("POST", "/requests", 400, data)


@pytest.mark.parametrize("minutes", [-1, 0, True, 1.5, "5"])
def test_invalid_delay(minutes):
    call("POST", "/delay", 400, dict(request_id="s1", minutes=minutes))


def test_preflight():
    call("OPTIONS", "/requests", 200)
