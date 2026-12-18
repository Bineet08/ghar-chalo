# AGENTS.md — Ghar Chalo

Standing instructions for the coding agent. Read this and SPEC.md before every task.

## Project in one line
Ghar Chalo groups campus students heading home for winter break into shared cabs
to the station or airport, and re-plans with minimal changes when a train is delayed.

## How to work
- Do ONE small step at a time. Only do the step I name; do not touch anything else.
- Before coding a step, restate the acceptance criteria from SPEC.md in 2-3 lines.
- After coding, run the tests/commands for that step and show me the output.
- End every step with: (1) what changed, (2) how I can verify it, (3) anything risky.
- If something is ambiguous, ask ONE short question instead of guessing.
- If a test fails, fix the cause. Never delete or weaken a test to make it pass.
- Make small commits with clear messages after each working step.
- Point out bugs or risks you notice, even outside the current task, but do not fix
  them unless I ask.

## Architecture rules
- The solver lives in `/solver` and is PURE Python: no AWS imports, no network,
  no file I/O, no randomness without a fixed seed. Same input must give the same output.
- AWS wiring (Lambda handlers, DynamoDB, SNS) lives in `/backend` and only calls the solver.
- Frontend lives in `/frontend` and only talks to the backend through the HTTP API.
- Infrastructure is defined in `template.yaml` (AWS SAM). No clicking-around-only setup:
  anything needed to deploy must be reproducible from the repo.

## Tech choices (do not add others without asking)
- Python 3.12 for solver and Lambda. Standard library only for the solver.
  Test with `pytest`. Backend may use `boto3` (already in Lambda).
- Frontend: plain HTML + CSS + vanilla JS (no build step), or React via Vite only if I say so.
- AWS: Lambda, API Gateway, DynamoDB, Amplify (hosting), SNS (optional), Bedrock (optional).
- Do not add heavy libraries (numpy, pandas, OR-Tools) unless I approve.

## Repo layout
```
/solver        pure solver + tests (tests in /solver/tests)
/backend       Lambda handlers
/frontend      web app
/data          sample data JSON (students, places, travel times)
template.yaml  SAM template
AGENTS.md  SPEC.md  README.md
```

## Commands (keep this section updated as they are created)
- Run solver tests: `pytest solver -q`
- Local API: `sam build && sam local start-api`
- Deploy: `sam build && sam deploy --guided` (first time only)

## Safety and quality
- Never hardcode or commit secrets, AWS keys, or `.env` files. Use environment variables.
- Use least-privilege IAM in the SAM template. No `*` actions or `*` resources.
- Validate all API input (types, ranges, required fields) and return clear 4xx errors.
- Never trust the client for anything the solver depends on; re-validate server-side.
- Keep functions short and named clearly. Add a docstring to every public solver function.
- Keep the README current: what it is, architecture, how to run, how to deploy.