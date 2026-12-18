import json
from pathlib import Path

import pytest

from solver import check_plan, solve


def matrix(gap=5):
    return {"travel_times": {
        "a": {"a": 0, "b": gap, "d": 30, "e": 40},
        "b": {"a": gap, "b": 0, "d": 30, "e": 40},
        "d": {"a": 30, "b": 30, "d": 0, "e": 10},
        "e": {"a": 40, "b": 40, "d": 10, "e": 0},
    }}


def rider(key, **changes):
    return dict(id=str(key), name=str(key), gender="F", pickup="a", destination="d",
                earliest=180, latest=220, luggage=1, women_only=False) | changes


@pytest.mark.parametrize("rows,issue", [
    ([rider(i) for i in range(5)], "capacity"),
    ([rider(1, luggage=4), rider(2, luggage=3)], "luggage"),
    ([rider(1), rider(2, destination="e")], "destination"),
    ([rider(1), rider(2, earliest=211, latest=230)], "window"),
    ([rider(1, women_only=True), rider(2, gender="M")], "women-only"),
    ([rider(1), rider(2, pickup="b")], "detour"),
])
def test_hard_rules(rows, issue):
    places = matrix(21)
    plan = solve(rows, places)
    assert len(plan["groups"]) == 2
    assert check_plan(plan, rows, places) == []
    first, second = plan["groups"]
    first["member_ids"].extend(second["member_ids"])
    plan["groups"].pop()
    if issue == "detour":
        first.update(pickup_order=["a", "b"], total_route_minutes=51)
    assert any(issue in msg for msg in check_plan(plan, rows, places))


def test_inclusive_limits_and_fare():
    rows = [rider(1, luggage=3, women_only=True), rider(2, pickup="b"),
            rider(3), rider(4, earliest=210, latest=240)]
    group, = solve(rows, matrix(20))["groups"]
    assert group["pickup_order"] == ["a", "b"]
    assert group["depart_time"] == 215
    assert group["total_route_minutes"] == 50
    assert group["cost_per_person"] == 138


def test_shortest_order_and_rounding():
    places = matrix()
    places["travel_times"]["b"]["d"] = places["travel_times"]["d"]["b"] = 34
    group, = solve([rider(1), rider(2, pickup="b", earliest=186)], places)["groups"]
    assert group["pickup_order"] == ["b", "a"]
    assert group["depart_time"] == 205


def test_local_search_reduces_detour():
    rows = [rider(i, pickup="aaabbbba"[i]) for i in range(8)]
    groups = solve(rows, matrix())["groups"]
    assert len(groups) == 2
    assert all(len(g["pickup_order"]) == 1 for g in groups)


def minutes(value):
    hour, minute = map(int, value.split(":"))
    return hour * 60 + minute


def sample_data():
    path = Path(__file__).resolve().parents[2] / "data" / "places.json"
    rows = []
    for record in json.loads(path.read_text()):
        only = record["gender_pref"] == "women_only"
        rows.append(rider(record["id"], name=record["name"], pickup=record["pickup_gate"],
                          destination=record["destination"], women_only=only,
                          gender="F" if only else "O", luggage=record["luggage_count"],
                          earliest=minutes(record["earliest_departure"]),
                          latest=minutes(record["latest_departure"])))
    assert len(rows) == 20
    gates = {r["pickup"] for r in rows}
    stops = gates | {r["destination"] for r in rows}
    # Placeholder symmetric travel times for the supplied request-only dataset.
    places = {"travel_times": {
        a: {b: 0 if a == b else 5 if {a, b} <= gates else 35 for b in stops}
        for a in stops}}
    return rows, places


def test_sample_and_determinism():
    rows, places = sample_data()
    plan = solve(rows, places)
    assert plan == solve(rows, places) == solve(rows[::-1], places)
    assert plan["violations"] == check_plan(plan, rows, places) == []
    assert sorted(i for g in plan["groups"] for i in g["member_ids"]) == sorted(
        r["id"] for r in rows)
