from functools import lru_cache
from itertools import combinations, permutations
from math import ceil

from . import config as c
from .checker import check_plan


def _validate(r, times):
    start, end, bags = r["earliest"], r["latest"], r["luggage"]
    if (any(type(x) is not int for x in (start, end, bags))
            or not 0 <= start < end < 1440 or end - start < c.MIN_WINDOW_OVERLAP
            or not 0 <= bags <= 4):
        raise ValueError("Invalid departure window or luggage")
    if (r["gender"] not in ("F", "M", "O") or type(r["women_only"]) is not bool
            or (r["women_only"] and r["gender"] != "F")):
        raise ValueError("Invalid gender or women-only preference")
    if r["pickup"] not in times or r["destination"] not in times:
        raise ValueError("Unknown pickup or destination")


def _route(order, riders, dest, times):
    remaining = {}
    minutes = 0
    stop = dest
    for gate in reversed(order):
        minutes += times[gate][stop]
        remaining[gate] = minutes
        stop = gate
    detours = [remaining[r["pickup"]] - times[r["pickup"]][dest] for r in riders]
    if max(detours) <= c.MAX_DETOUR_MIN:
        return minutes, order, sum(detours)


def _evaluate(ids, requests, times):
    riders = [requests[i] for i in ids]
    if len(ids) > c.CAB_CAPACITY or sum(r["luggage"] for r in riders) > c.LUGGAGE_CAPACITY:
        return None
    if len({r["destination"] for r in riders}) != 1:
        return None
    if any(r["women_only"] for r in riders) and any(r["gender"] != "F" for r in riders):
        return None
    start = max(r["earliest"] for r in riders)
    end = min(r["latest"] for r in riders)
    if end - start < c.MIN_WINDOW_OVERLAP:
        return None
    dest = riders[0]["destination"]
    gates = sorted({r["pickup"] for r in riders})
    routes = (_route(p, riders, dest, times) for p in permutations(gates))
    best = min(filter(None, routes), default=None)
    if best is None:
        return None
    minutes, order, detour = best
    step = c.DEPART_INTERVAL
    return dict(member_ids=list(ids), destination=dest, pickup_order=list(order),
                depart_time=((start + end + step) // (2 * step)) * step,
                total_route_minutes=minutes, detour=detour,
                cost_per_person=ceil((c.BASE_FARE + c.PER_MIN_RATE * minutes) / len(ids)))


def _greedy(riders, evaluate):
    groups = []
    for r in sorted(riders, key=lambda r: (r["earliest"], r["id"])):
        single = (r["id"],)
        options = []
        for i, group in enumerate(groups):
            candidate = tuple(sorted(group + single))
            if result := evaluate(candidate):
                extra = result["total_route_minutes"] - evaluate(group)["total_route_minutes"]
                options.append((extra, i, candidate))
        if options:
            _, i, groups_new = min(options)
            groups[i] = groups_new
        else:
            groups.append(single)
    return groups


def _alternatives(a, b):
    yield a + b, ()
    for x in a:
        rest = tuple(i for i in a if i != x)
        yield rest, b + (x,)
        for y in b:
            yield rest + (y,), tuple(i for i in b if i != y) + (x,)
    for y in b:
        yield a + (y,), tuple(i for i in b if i != y)


def _improvement(groups, evaluate):
    # Only these two cabs change. Every candidate preserves all assignments.
    for i, j in combinations(range(len(groups)), 2):
        a, b = groups[i], groups[j]
        before = (2, evaluate(a)["detour"] + evaluate(b)["detour"])
        for pair in _alternatives(a, b):
            new = [tuple(sorted(g)) for g in pair if g]
            results = [evaluate(g) for g in new]
            if all(results) and (len(new), sum(r["detour"] for r in results)) < before:
                return [g for k, g in enumerate(groups) if k not in (i, j)] + new


def solve(requests, places):
    """Build a deterministic initial plan using places['travel_times'][origin][target]."""
    times = places["travel_times"]
    indexed = {}
    buckets = {}
    for r in requests:
        _validate(r, times)
        if r["id"] in indexed:
            raise ValueError("Duplicate request id")
        indexed[r["id"]] = r
        buckets.setdefault(r["destination"], []).append(r)

    @lru_cache(maxsize=8192)
    def evaluate(ids):
        return _evaluate(ids, indexed, times)

    groups = []
    for dest in sorted(buckets):
        batch = _greedy(buckets[dest], evaluate)
        for _ in range(c.SEARCH_LIMIT):
            improved = _improvement(batch, evaluate)
            if not improved:
                break
            batch = improved
        for ids in batch:
            group = evaluate(ids).copy()
            del group["detour"]
            groups.append(dict(group, group_id=f"cab-{len(groups) + 1}"))
    plan = dict(version=1, groups=groups, violations=[])
    if errors := check_plan(plan, list(indexed.values()), places):
        raise RuntimeError(errors)
    return plan
