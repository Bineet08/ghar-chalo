# SPEC.md — Ghar Chalo

## 1. Problem
In mid-December thousands of students leave campus at the same time. Many catch
4-5 AM trains in thick fog, travel alone to the station, and pay surge cab prices.
When a train is delayed, the informal WhatsApp-group cab plans fall apart.

## 2. Users
- Student heading home who wants a safe, cheap, shared ride to the station or airport.
- (Optional) Organizer/admin who can see all groups.

## 3. What the app does
1. A student submits a ride request: name, gender, pickup gate, destination, a time window
   they can leave in, luggage count, and whether they want a women-only group.
2. The solver groups requests into cabs (max 4 people per cab) and returns, for each group:
   members, pickup order, leave-by time, estimated cost per person.
3. If a student's train is delayed, they press "My train is delayed" and enter the minutes.
   The plan is re-solved so that AS FEW PEOPLE AS POSSIBLE change groups.
   The UI highlights exactly who moved.
4. The app shows a rule-check: "0 rule violations", computed independently of the solver.

Out of scope: payments, live maps, real-time GPS, login/accounts, real train APIs.

## 4. Data model

### Request
```
id: string                      # unique
name: string
gender: "F" | "M" | "O"
pickup: string                  # place id, e.g. "gate_a"
destination: string             # place id, e.g. "station_bsb"
earliest: int                   # minutes after midnight, earliest they can leave
latest: int                     # minutes after midnight, latest they can leave
luggage: int                    # number of bags, 0-4
women_only: bool                # if true, group must contain only gender "F"
```
Validation: earliest < latest, latest - earliest >= 10, luggage 0-4,
pickup and destination exist in the places data, women_only requires gender "F".

### Places and travel times (`/data/places.json`)
- Pickups: a few campus gates/hostel clusters (use ids like `gate_a`, `gate_b`, `gate_c`).
- Destinations: e.g. a railway station or two and the airport.
- A symmetric travel-time matrix in minutes between ALL places (pickup<->pickup,
  pickup<->destination). I will fill in real estimates; use placeholders until then.

### Plan
```
version: int
groups: [ { group_id, destination, member_ids[], pickup_order[], depart_time,
            total_route_minutes, cost_per_person } ]
violations: []                  # must be empty
moved: [ { request_id, from_group, to_group } ]   # only on re-solve
```

## 5. Solver specification (`/solver`)

### Constants (configurable in one file)
- CAB_CAPACITY = 4
- LUGGAGE_CAPACITY = 6 bags per cab
- MAX_DETOUR_MIN = 20  (extra in-cab minutes for any person vs riding alone direct)
- MIN_WINDOW_OVERLAP = 10 minutes (shared time window within a group)
- BASE_FARE = 150, PER_MIN_RATE = 8  (cab_cost = BASE_FARE + PER_MIN_RATE * total_route_minutes)
- Cost per person = cab_cost / group size, rounded up to the nearest rupee.

### Hard rules (a group is FEASIBLE only if all hold)
1. Size <= CAB_CAPACITY.
2. Total luggage <= LUGGAGE_CAPACITY.
3. All members share the same destination.
4. The intersection of all members' [earliest, latest] windows is >= MIN_WINDOW_OVERLAP long.
5. If any member has women_only, every member has gender "F".
6. For the best pickup order, every member's detour <= MAX_DETOUR_MIN, where
   detour = (their in-cab time from pickup to destination) - (direct pickup->destination time).

### Pickup order
Brute-force all permutations of pickups (max 4 stops) and pick the order with the lowest
total route time that satisfies rule 6. Deterministic tie-breaks (by id).

### Depart time
Midpoint of the shared window, rounded to the nearest 5 minutes (keep this configurable).

### Objective (lower is better, compared in this order)
1. Number of unassigned/unsolvable requests (must be 0 when possible; a request alone in a
   cab is always feasible if its own window is valid).
2. Number of cabs.
3. Total detour minutes across all people.

### Initial solve: `solve(requests, places) -> Plan`
1. Group requests by destination.
2. Greedy build: sort by `earliest`, then id. Put each request into the existing feasible
   group where adding it increases total route time the least; else open a new group.
3. Local search (fixed iteration cap, deterministic): try (a) moving one person to another
   group, (b) swapping two people between groups, (c) merging two groups. Accept a change
   only if both groups stay feasible and the objective improves. Stop when no improvement.

### Re-solve: `resolve(plan, requests, change, places) -> Plan`
- `change` is `{type: "delay", request_id, minutes}` which shifts that person's window by
  `minutes` (both earliest and latest). Also support `{type: "cancel", request_id}` and
  `{type: "add", request: {...}}`.
- Lexicographic objective: (1) minimize number of people whose group changed,
  (2) then cabs, (3) then total detour.
- Procedure:
  1. If the affected person's current group is still feasible, change nothing else.
  2. Else try removing them and inserting into an existing feasible group.
  3. Else try one swap with a single other person so both groups are feasible.
  4. Else give them a new cab.
- Everyone else must keep their group unless step 3 forces a swap.
- Return the `moved` list.

### Independent checker: `check_plan(plan, requests, places) -> list[str]`
Re-implements rules 1-6 from scratch (does not call the solver's feasibility function)
and returns human-readable violations. `solve` and `resolve` must always return a plan
for which `check_plan` is empty.

## 6. Backend API (`/backend`, API Gateway + Lambda)
- `POST /requests`          create a request (validated), returns the request
- `GET  /requests`          list all requests
- `POST /solve`             run `solve` on all requests, store as new plan version, return plan
- `POST /delay`             body `{request_id, minutes}`, run `resolve`, store, return plan with `moved`
- `GET  /plan`              latest plan
- `DELETE /requests/{id}`   cancel (runs `resolve` with a cancel change)
All responses are JSON with CORS enabled. Errors: `{ "error": "message" }` with 400/404.

### DynamoDB
- `Requests` table: partition key `id`.
- `Plans` table: partition key `event_id` (single value, e.g. "winter-2026"), sort key `version`.

### Optional (only after everything else works)
- SNS email/SMS to affected group members on re-solve.
- Bedrock endpoint that turns a free-text message like
  "5 AM train, I can leave between 3:30 and 4:15" into a draft Request for the user to confirm.
  The solver must never accept unconfirmed AI output.

## 7. Frontend (`/frontend`)
- Page 1: request form with validation and a "my requests" list.
- Page 2: plan view as cards per cab: members, pickup order, leave-by time, cost per person,
  and a green "0 rule violations" badge.
- "My train is delayed" button with a minutes input; after re-solve, people who moved are
  highlighted for a few seconds with "moved from Cab X to Cab Y".
- Mobile friendly; plain and clear beats fancy.

## 8. Sample data (`/data`)
- 20 students across 3 pickups and 3 destinations, mixed genders, a few women-only,
  a few with 3-4 bags, windows between 03:00 and 07:00.
- At least one scenario where a delay forces exactly 1-2 people to move (used in the demo).

## 9. Milestones and acceptance criteria
1. **Solver + tests.** `pytest solver -q` passes. Tests cover: capacity, luggage, shared window,
   women-only, max detour, determinism (same input twice gives identical output), and
   `check_plan` returns no violations on the sample data.
2. **Re-solve.** Delaying one student on the sample data moves at most 2 other people;
   a test asserts this. Cancel and add also work.
3. **API local.** `sam local start-api` serves all endpoints; invalid input returns 400.
4. **DynamoDB.** Requests and plans persist across calls after deploy.
5. **Frontend deployed.** Form -> solve -> plan -> delay flow works against the deployed API.
6. **Polish.** README with architecture diagram, setup, and deploy steps.
7. **Optional.** SNS notifications, Bedrock parsing.

## 10. Demo script (under 3 minutes)
1. (20s) Problem: foggy 4 AM station runs, alone, surge prices, plans fall apart.
2. (40s) Add or load the 20 students and press Solve: show cab cards, cost per person, and
   "0 rule violations".
3. (50s) Press "my train is delayed" for one student: show only 1-2 people highlighted as moved.
4. (30s) Show a women-only group and a luggage-heavy group staying valid.
5. (30s) Architecture: Amplify -> API Gateway -> Lambda (solver) -> DynamoDB, plus any optional parts.
6. (10s) Who it is for and the cost saved per student.

## 11. Definition of done
Deployed, the demo script runs end to end without edits, tests pass, README is complete,
and no secrets are committed.