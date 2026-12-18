"""One event per stack. Version zero holds the optimistic concurrency token."""
import json
from dataclasses import dataclass, field


@dataclass
class State:
    requests: dict = field(default_factory=dict)
    plan: dict | None = None
    revision: int = 0
    changed_id: str | None = None


class Conflict(Exception):
    """Another invocation committed while this invocation was working."""


def _item(row):
    return {k: ({"BOOL": v} if type(v) is bool else
                {"N": str(v)} if type(v) is int else {"S": v})
            for k, v in row.items()}


def _request(item):
    return {key: int(v["N"]) if "N" in v else v.get("BOOL", v.get("S"))
            for key, v in item.items()}


class DynamoStore:
    def __init__(self, client, requests, plans, event):
        self.db = client
        self.requests = requests
        self.plans = plans
        self.event = event
        self.head = _item(dict(event_id=event, version=0))

    def _revision(self):
        result = self.db.get_item(TableName=self.plans, Key=self.head, ConsistentRead=True)
        return int(result.get("Item", {}).get("revision", {}).get("N", "0"))

    def _rows(self):
        pages = self.db.get_paginator("scan").paginate(
            TableName=self.requests, ConsistentRead=True)
        rows = [_request(item) for page in pages for item in page["Items"]]
        return {r["id"]: r for r in sorted(rows, key=lambda r: r["id"])}

    def load(self):
        revision = self._revision()
        rows = self._rows()
        latest = self.db.query(
            TableName=self.plans, ConsistentRead=True, ScanIndexForward=False, Limit=1,
            KeyConditionExpression="event_id = :event AND #v > :zero",
            ExpressionAttributeNames={"#v": "version"},
            ExpressionAttributeValues=_item({":event": self.event, ":zero": 0}))
        if revision != self._revision():
            raise Conflict
        items = latest["Items"]
        return State(rows, json.loads(items[0]["payload"]["S"]) if items else None, revision)

    def save(self, state, key, write_plan):
        # Atomically advance the revision even for creates before the first solve.
        actions = [{"Put": {
            "TableName": self.plans,
            "Item": self.head | _item({"revision": state.revision + 1}),
            "ConditionExpression": "revision = :old" if state.revision else "attribute_not_exists(event_id)",
        }}]
        if state.revision:
            actions[0]["Put"]["ExpressionAttributeValues"] = _item({":old": state.revision})
        if key in state.requests:
            actions.append({"Put": {"TableName": self.requests, "Item": _item(state.requests[key])}})
        elif key is not None:
            actions.append({"Delete": {"TableName": self.requests, "Key": _item({"id": key})}})
        if write_plan:
            payload = json.dumps(state.plan, separators=(",", ":"))
            if len(payload) > 400000:
                raise ValueError("Plan exceeds DynamoDB item size")
            actions.append({"Put": {
                "TableName": self.plans,
                "Item": _item(dict(event_id=self.event, version=state.plan["version"], payload=payload)),
                "ConditionExpression": "attribute_not_exists(event_id)"}})
        try:
            self.db.transact_write_items(TransactItems=actions)
        except self.db.exceptions.TransactionCanceledException as exc:
            reasons = exc.response.get("CancellationReasons", [])
            if any(r["Code"] in ("ConditionalCheckFailed", "TransactionConflict") for r in reasons):
                raise Conflict from exc
            raise
