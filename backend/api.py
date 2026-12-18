"""SAM API with transactional storage on AWS."""
import base64
import json
import os
import re

from . import optional
from .storage import Conflict, DynamoStore, State

from solver import resolve, solve
from solver.config import MIN_WINDOW_OVERLAP

PICKUPS = ("gate_a", "gate_b", "gate_c")
DESTINATIONS = ("station_bsb", "station_banaras", "airport")
STOPS = PICKUPS + DESTINATIONS
# Placeholder minutes until real travel estimates are available.
PLACES = {"travel_times": {
    a: {b: 0 if a == b else 5 if a in PICKUPS and b in PICKUPS else 35
        for b in STOPS} for a in STOPS}}
HEADERS = {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*",
           "Access-Control-Allow-Headers": "Content-Type",
           "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS"}
local = State()


def _store():
    if os.getenv("AWS_SAM_LOCAL") == "true":
        return None
    import boto3
    return DynamoStore(boto3.client("dynamodb"), os.environ["REQUESTS_TABLE"],
                       os.environ["PLANS_TABLE"], os.environ["EVENT_ID"])


def _body(event):
    raw = event.get("body")
    if raw is None or raw == "":
        return {}
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw, validate=True)
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("Malformed JSON") from None
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def _id(value):
    if not isinstance(value, str) or len(value) > 2048 or not re.fullmatch(r"[A-Za-z0-9_.~-]+", value) or value in (".", ".."):
        raise ValueError("Expected a nonempty URL-safe request id")
    return value


def _validate(row, requests):
    fields = {"id", "name", "gender", "pickup", "destination", "earliest",
              "latest", "luggage", "women_only"}
    if fields != row.keys():
        raise ValueError("Missing or unexpected fields: " + ", ".join(sorted(fields ^ row.keys())))
    if _id(row["id"]) in requests:
        raise ValueError("Duplicate request id")
    if not isinstance(row["name"], str) or not row["name"].strip():
        raise ValueError("Name must be a nonempty string")
    if len(row["name"].encode()) > 390000:
        raise ValueError("Name exceeds storage limit")
    if row["pickup"] not in PICKUPS or row["destination"] not in DESTINATIONS:
        raise ValueError("Unknown pickup or destination")
    if row["gender"] not in ("F", "M", "O") or type(row["women_only"]) is not bool:
        raise ValueError("Expected gender F, M or O and a boolean women_only")
    if row["women_only"] and row["gender"] != "F":
        raise ValueError("Women-only requests require gender F")
    if type(row["luggage"]) is not int or not 0 <= row["luggage"] <= 4:
        raise ValueError("Luggage must be an integer from 0 to 4")
    a, b = row["earliest"], row["latest"]
    if type(a) is not int or type(b) is not int or not 0 <= a < b < 1440 or b-a < MIN_WINDOW_OVERLAP:
        raise ValueError(f"Expected integer minutes 0-1439 at least {MIN_WINDOW_OVERLAP} apart")


def _dispatch(event, state):
    requests, plan = state.requests, state.plan
    method = event["httpMethod"]
    route = method, event["resource"]
    data = _body(event)
    rows = list(requests.values())
    if route == ("POST", "/requests"):
        if "draft" in data:
            if (set(data) != {"draft", "confirmed"} or data["confirmed"] is not True
                    or not isinstance(data["draft"], dict)):
                raise ValueError("Review and confirm the draft first")
            data = data["draft"]
        _validate(data, requests)
        if plan is not None:
            state.plan = plan = resolve(plan, rows, dict(type="add", request=data), PLACES)
        state.changed_id = data["id"]
        requests[data["id"]] = data
        return 201, data
    if route == ("POST", "/delay"):
        if data.keys() != {"request_id", "minutes"}:
            raise ValueError("Expected request_id and minutes")
        key, minutes = _id(data["request_id"]), data["minutes"]
        if type(minutes) is not int or not 0 < minutes < 1440:
            raise ValueError("Expected a positive integer delay under one day")
        if key not in requests or plan is None:
            return 404, {"error": "Request or plan not found"}
        state.changed_id = key
        row = requests[key]
        if row["latest"] + minutes >= 1440:
            raise ValueError("Delay crosses midnight")
        state.plan = plan = resolve(plan, rows, dict(type="delay", **data), PLACES)
        row["earliest"] += minutes
        row["latest"] += minutes
        return 200, plan
    if data:
        raise ValueError("Unexpected request body")
    if route == ("GET", "/requests"):
        return 200, rows
    if route == ("POST", "/solve"):
        version = plan["version"] + 1 if plan else 1
        state.plan = plan = solve(rows, PLACES) | {"version": version}
        return 200, plan
    if route == ("GET", "/plan") and plan:
        return 200, plan
    if route == ("DELETE", "/requests/{id}"):
        key = _id(event["pathParameters"]["id"])
        if key in requests:
            initial = plan or solve(rows, PLACES)
            state.plan = plan = resolve(initial, rows, dict(type="cancel", request_id=key), PLACES)
            state.changed_id = key
            del requests[key]
            return 200, plan
    return 404, {"error": "Resource not found"}


def _run(event):
    if event["httpMethod"] == "OPTIONS":
        return 200, {}
    if (event["httpMethod"], event["resource"]) == ("POST", "/parse"):
        return optional.parse(_body(event), PICKUPS, DESTINATIONS)
    store = _store()
    if store is None:
        return _dispatch(event, local)
    for _ in range(3):
        try:
            state = store.load()
            previous = state.plan
            status, result = _dispatch(event, state)
            if status < 300 and event["httpMethod"] != "GET":
                store.save(state, state.changed_id, state.plan is not previous)
                if state.plan is not previous:
                    optional.notify(previous, state.plan)
            return status, result
        except Conflict:
            continue
    return 409, {"error": "Concurrent change, retry the request"}


def handler(event, context):
    try:
        status, result = _run(event)
    except ValueError as exc:
        status, result = 400, {"error": str(exc)}
    return {"statusCode": status, "headers": HEADERS, "body": json.dumps(result)}
