"""Set DYNAMODB_LOCAL_PORT to an ephemeral DynamoDB Local server's port."""
import os
from uuid import uuid4

import pytest

from backend import api
from backend.storage import Conflict
from .test_api import ROW, call

PORT = os.getenv("DYNAMODB_LOCAL_PORT")
pytestmark = pytest.mark.skipif(not PORT, reason="requires DynamoDB Local")


@pytest.fixture
def store(monkeypatch):
    import boto3

    prefix = uuid4().hex
    names = [prefix + suffix for suffix in ("Requests", "Plans")]
    # Use disposable credentials only on loopback.
    db = boto3.client("dynamodb", endpoint_url=f"http://127.0.0.1:{int(PORT)}",
                      region_name="ap-south-1", aws_access_key_id=prefix,
                      aws_secret_access_key=uuid4().hex)
    created = []
    try:
        for name, keys in zip(names, [("id",), ("event_id", "version")]):
            db.create_table(TableName=name, BillingMode="PAY_PER_REQUEST",
                            AttributeDefinitions=[dict(AttributeName=k, AttributeType=t)
                                                  for k, t in zip(keys, ("S", "N"))],
                            KeySchema=[dict(AttributeName=k, KeyType=t)
                                       for k, t in zip(keys, ("HASH", "RANGE"))])
            created.append(name)
        monkeypatch.delenv("AWS_SAM_LOCAL", raising=False)
        monkeypatch.delenv("SAM_HTTP", raising=False)
        monkeypatch.setenv("REQUESTS_TABLE", names[0])
        monkeypatch.setenv("PLANS_TABLE", names[1])
        monkeypatch.setenv("EVENT_ID", "winter-2026")
        monkeypatch.setattr(boto3, "client", lambda service: db)
        yield api._store()
    finally:
        for name in created:
            db.delete_table(TableName=name)


def test_persistent_lifecycle(store, monkeypatch):
    call("POST", "/requests", 201, ROW)
    call("POST", "/requests", 400, ROW)
    assert call("GET", "/requests", 200) == [ROW]
    call("GET", "/plan", 404)
    first = call("POST", "/solve", 200)
    monkeypatch.setattr(api, "local", api.State())
    assert call("GET", "/plan", 200) == first
    call("POST", "/requests", 201, ROW | {"id": "s2"})
    changed = call("POST", "/delay", 200, dict(request_id="s1", minutes=100))
    assert changed["version"] == 3
    assert call("GET", "/plan", 200) == changed
    assert call("GET", "/requests", 200)[0]["earliest"] == 280
    last = call("DELETE", "/requests/s2", 200)
    assert call("GET", "/plan", 200) == last
    assert list(store.load().requests) == ["s1"]
    items = store.db.scan(TableName=store.plans, ConsistentRead=True)["Items"]
    assert sorted(int(i["version"]["N"]) for i in items) == [0, 1, 2, 3, 4]


def test_stale_write_is_atomic(store):
    stale = store.load()
    call("POST", "/requests", 201, ROW)
    stale.requests["other"] = ROW | {"id": "other"}
    stale.plan = {"version": 1}
    with pytest.raises(Conflict):
        store.save(stale, "other", True)
    current = store.load()
    assert current.requests == {"s1": ROW}
    assert current.plan is None
