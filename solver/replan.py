from .checker import check_plan
from .planner import _evaluate, _validate


def _apply(index, change, times):
    kind = change["type"]
    if kind == "add":
        row = change["request"]
        key = row["id"]
        if key in index:
            raise ValueError("Duplicate request id")
    elif kind in ("delay", "cancel"):
        key = change["request_id"]
        if key not in index:
            raise ValueError("Unknown request id")
        if kind == "cancel":
            del index[key]
            return key
        minutes = change["minutes"]
        if type(minutes) is not int or minutes < 0:
            raise ValueError("Invalid delay")
        row = index[key].copy()
        for field in ("earliest", "latest"):
            row[field] += minutes
    else:
        raise ValueError("Unknown change type")
    _validate(row, times)
    index[key] = row
    return key


def _place(cabs, key, source, evaluate):
    if source is not None:
        if evaluate(cabs[source]):
            return
        cabs[source].remove(key)

    # Compare detour changes, since the original target cabs can differ.
    targets = {g: evaluate(ids)["detour"] for g, ids in cabs.items() if g != source}
    options = []
    for g, old in targets.items():
        if result := evaluate(cabs[g] + [key]):
            options.append((result["detour"] - old, g))
    if options:
        _, target = min(options)
        cabs[target].append(key)
        return

    if source is not None:
        for g, old in targets.items():
            for other in cabs[g]:
                left = evaluate(cabs[source] + [other])
                right = evaluate([i for i in cabs[g] if i != other] + [key])
                if left and right:
                    options.append((left["detour"] + right["detour"] - old, g, other))
        if options:
            _, target, other = min(options)
            cabs[source].append(other)
            cabs[target].remove(other)
            cabs[target].append(key)
            return

    number = len(cabs) + 1
    while f"cab-{number}" in cabs:
        number += 1
    cabs[f"cab-{number}"] = [key]


def resolve(plan, requests, change, places):
    """Apply one change to pre-change requests without mutating inputs.

    Only continuing riders who switch cabs appear in moved.
    """
    times = places["travel_times"]
    index = {r["id"]: r for r in requests}
    cabs = {g["group_id"]: g["member_ids"].copy() for g in plan["groups"]}
    before = {i: g for g, ids in cabs.items() for i in ids}
    key = _apply(index, change, times)

    def evaluate(ids):
        return _evaluate(sorted(ids), index, times)

    if change["type"] == "cancel":
        cabs[before[key]].remove(key)
    else:
        _place(cabs, key, before.get(key), evaluate)

    groups = []
    moved = []
    for g, ids in cabs.items():
        if not ids:
            continue
        group = evaluate(ids)
        del group["detour"]
        groups.append(dict(group, group_id=g))
        for i in group["member_ids"]:
            if i in before and before[i] != g:
                moved.append(dict(request_id=i, from_group=before[i], to_group=g))
    result = dict(version=plan["version"] + 1, groups=groups, moved=moved, violations=[])
    if errors := check_plan(result, list(index.values()), places):
        raise RuntimeError(errors)
    return result
