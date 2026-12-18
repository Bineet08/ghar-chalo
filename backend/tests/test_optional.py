from unittest.mock import Mock

import pytest

from backend import api, optional
from backend.storage import Conflict, State
from .test_api import ROW, call


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.delenv("SAM_HTTP", raising=False)
    monkeypatch.setattr(api, "local", State())
    monkeypatch.setattr(api, "_store", lambda: None)
    monkeypatch.setenv("UPDATES_TOPIC", "test-topic")
    monkeypatch.setenv("MODEL_ID", "test-model")
    client = Mock()
    monkeypatch.setattr(optional, "_client", lambda service: client)
    return client


def test_review_before_solve(isolated):
    raw = ROW | dict(earliest="03:30", latest="04:15", confirmed=True, luggage=6)
    isolated.converse.return_value = {"output": {"message": {"content": [
        {"toolUse": {"name": "ride", "input": raw}}]}}}
    result = call("POST", "/parse", 200, {"text": "5 AM train, leave 3:30 to 4:15"})
    assert result["draft"]["earliest"] == 210
    assert result["draft"]["latest"] == 255
    assert not {"id", "confirmed", "luggage"} & result["draft"].keys()
    assert not {"pickup", "destination"} & result["draft"].keys()
    result["draft"].update(id="s1", luggage=1, pickup="gate_a", destination="station_bsb")
    call("POST", "/requests", 400, result)
    call("POST", "/requests", 400, result | {"confirmed": 1})
    assert call("GET", "/requests", 200) == []
    result["confirmed"] = True
    result["draft"]["latest"] = 211
    call("POST", "/requests", 400, result)
    result["draft"]["latest"] = 255
    assert call("POST", "/requests", 201, result) == result["draft"]


@pytest.mark.parametrize("value", [" ", 1, "x"*501])
def test_invalid_text(isolated, value):
    call("POST", "/parse", 400, {"text": value})
    isolated.converse.assert_not_called()


def test_unavailable(isolated):
    isolated.converse.side_effect = RuntimeError()
    call("POST", "/parse", 503, {"text": "Gate A"})
    assert not api.local.requests


def test_notify_after_commit_only(isolated, monkeypatch):
    rows = [ROW, ROW | {"id": "s2"}, ROW | {"id": "s3", "destination": "airport"}]
    store = Mock()
    store.load.side_effect = lambda: State({r["id"]: r.copy() for r in rows},
                                          api.solve(rows, api.PLACES))
    store.save.side_effect = [Conflict(), None]
    monkeypatch.setattr(api, "_store", lambda: store)
    call("POST", "/delay", 200, dict(request_id="s1", minutes=90))
    assert store.save.call_count == 2
    sent = isolated.publish.call_args_list
    assert len(sent) == 2
    assert {x.kwargs["MessageAttributes"]["request_id"]["StringValue"] for x in sent} == {"s1", "s2"}
    isolated.publish.reset_mock()
    store.save.side_effect = Conflict
    call("POST", "/delay", 409, dict(request_id="s1", minutes=90))
    isolated.publish.assert_not_called()
