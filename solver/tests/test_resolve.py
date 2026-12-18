from copy import deepcopy

import pytest

from solver import check_plan, resolve, solve
from .test_solver import matrix, rider, sample_data


def assignments(plan):
    return {i: g["group_id"] for g in plan["groups"] for i in g["member_ids"]}


def delay(rows, places, key, minutes):
    plan = solve(rows, places)
    original = deepcopy((plan, rows))
    change = dict(type="delay", request_id=key, minutes=minutes)
    result = resolve(plan, rows, change, places)
    assert original == (plan, rows)
    assert result == resolve(plan, rows, change, places)
    updated = deepcopy(rows)
    row = next(r for r in updated if r["id"] == key)
    row["earliest"] += minutes
    row["latest"] += minutes
    assert check_plan(result, updated, places) == result["violations"] == []
    before, after = assignments(plan), assignments(result)
    changed = {i for i in before if before[i] != after[i]}
    assert sorted(result["moved"], key=lambda m: m["request_id"]) == [
        dict(request_id=i, from_group=before[i], to_group=after[i]) for i in sorted(changed)]
    return result, changed


def test_sample_delay():
    result, changed = delay(*sample_data(), "s01", 120)
    assert "s01" in changed
    assert len(changed - {"s01"}) <= 2
    assert result["version"] == 2


def test_stay_and_update_midpoint():
    result, changed = delay([rider(1), rider(2)], matrix(), "1", 10)
    assert not changed
    assert result["groups"][0]["depart_time"] == 205


def test_new_cab():
    result, changed = delay([rider(1), rider(2)], matrix(), "1", 60)
    assert changed == {"1"}
    assert len(result["groups"]) == 2


@pytest.mark.parametrize("full", [False, True])
def test_insert_or_swap(full):
    rows = [rider(i) for i in range(4)]
    rows.append(rider(4, earliest=190, latest=300))
    rows.extend(rider(i, earliest=250, latest=300) for i in range(5, 8 if full else 7))
    result, changed = delay(rows, matrix(), "0", 70)
    assert changed == ({"0", "4"} if full else {"0"})
    assert len(result["groups"]) == 2
    assert assignments(result)["0"] == assignments(result)["5"]


def test_cancel_and_add():
    rows = [rider(1), rider(2), rider(3, destination="e")]
    places = matrix()
    plan = solve(rows, places)
    remaining = resolve(plan, rows, dict(type="cancel", request_id="3"), places)
    assert check_plan(remaining, rows[:2], places) == []
    assert len(remaining["groups"]) == 1
    solo = resolve(remaining, rows[:2], dict(type="cancel", request_id="2"), places)
    assert solo["groups"][0]["cost_per_person"] == 390
    restored = resolve(solo, rows[:1], dict(type="add", request=rows[1]), places)
    assert restored["groups"] == remaining["groups"]
    assert restored["version"] == 4
    assert restored["moved"] == remaining["moved"] == solo["moved"] == []
    again = resolve(restored, rows[:2], dict(type="add", request=rows[2]), places)
    assert check_plan(again, rows, places) == []
    assert assignments(again) == assignments(plan)


@pytest.mark.parametrize("change", [
    dict(type="delay", request_id="1", minutes=-1),
    dict(type="cancel", request_id="missing"),
    dict(type="add", request=rider(1)),
    dict(type="add", request=rider(2, luggage=5)),
])
def test_invalid_change(change):
    rows = [rider(1)]
    with pytest.raises(ValueError):
        resolve(solve(rows, matrix()), rows, change, matrix())
