from . import config as c


def _issues(group, riders, times):
    if not riders:
        yield "empty cab"
        return
    if len(riders) > c.CAB_CAPACITY:
        yield "passenger capacity exceeded"
    if sum(r["luggage"] for r in riders) > c.LUGGAGE_CAPACITY:
        yield "luggage limit exceeded"
    dest = group["destination"]
    if any(r["destination"] != dest for r in riders):
        yield "destination mismatch"
        return
    start = max(r["earliest"] for r in riders)
    end = min(r["latest"] for r in riders)
    if start + c.MIN_WINDOW_OVERLAP > end:
        yield "insufficient window overlap"
    if not start <= group["depart_time"] <= end:
        yield "departure outside shared window"
    if any(r["women_only"] for r in riders) and {r["gender"] for r in riders} != {"F"}:
        yield "women-only preference violated"
    order = group["pickup_order"]
    if sorted(order) != sorted({r["pickup"] for r in riders}):
        yield "invalid pickup order"
        return
    legs = [times[a][b] for a, b in zip(order, order[1:] + [dest])]
    if sum(legs) != group["total_route_minutes"]:
        yield "incorrect route duration"
    for r in riders:
        gate = r["pickup"]
        if sum(legs[order.index(gate):]) > times[gate][dest] + c.MAX_DETOUR_MIN:
            yield f"excessive detour for {r['id']}"


def check_plan(plan, requests, places):
    """Independently audit assignments and actual cab routes against the hard rules."""
    indexed = {r["id"]: r for r in requests}
    seen = set()
    errors = []
    for group in plan["groups"]:
        riders = []
        for key in group["member_ids"]:
            if key not in indexed:
                errors.append(f"Unknown request {key}")
                continue
            if key in seen:
                errors.append(f"Duplicate assignment for {key}")
            seen.add(key)
            riders.append(indexed[key])
        for issue in _issues(group, riders, places["travel_times"]):
            errors.append(f"{group['group_id']}: {issue}")
    errors.extend(f"Missing request {key}" for key in sorted(indexed.keys() - seen))
    return errors
