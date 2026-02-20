**Stack:** FastAPI | PostgreSQL 15 | Redis 7 | SQLAlchemy 2.0 | RQ | Docker Compose

---

## Architecture

```
  Client
    |
  FastAPI (port 8000)
    |-- PostgreSQL (jobs, assignments, job_events)
    |-- Redis -- RQ Worker (async event processing)
```

**FastAPI**: REST API — job CRUD, assignment, status transitions, timeline, health check
**PostgreSQL**: Persistent storage — jobs, assignments, immutable audit events
**Redis + RQ Worker**: Async event processing — simulates notifications, analytics logging, ETA recalculation

### State Machine

Jobs follow a strict forward-only lifecycle. Invalid transitions are rejected (HTTP 400).

```
CREATED --> ASSIGNED --> PICKED_UP --> IN_TRANSIT --> DELIVERED --> COMPLETED
         (via /assign)  (via /status)
```

## Setup & Run

### Prerequisites

- Docker and Docker Compose v2

### 1. Configure environment

```bash
cp .env.example .env
```

### 2. Build and start

```bash
docker-compose up --build
```

### 3. Verify

```bash
curl http://localhost:8000/health
```

Expected (both DB and Redis probed):
```json
{"service": "trolla-api", "db": "ok", "redis": "ok", "status": "ok"}
```

### Endpoints
API: http://localhost:8000
Swagger Docs: http://localhost:8000/docs

---

## Testing

Run these commands after `docker-compose up --build`.

### Job Management API

```bash
# Create a job (expect 201, status=CREATED)
curl -s -X POST http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -d '{"transporter_id":"T-1","pickup_location":"KOL","drop_location":"GHY","cargo_details":"Widgets","weight":12000}'

# Export the jobid for using in the other API calls
export JOB_ID=<id-from-response>

# Get job details (expect 200)
curl -s http://localhost:8000/jobs/$JOB_ID

# Get non-existent job (expect 404)
curl -s http://localhost:8000/jobs/00000000-0000-0000-0000-000000000000

# Validation error — missing fields (expect 422)
curl -s -X POST http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -d '{"transporter_id":"T-1"}'

# Validation error — negative weight (expect 422)
curl -s -X POST http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -d '{"transporter_id":"T-1","pickup_location":"A","drop_location":"B","cargo_details":"C","weight":-5}'
```

### Partner Assignment

```bash
# Assign partner (expect 200, status=ASSIGNED)
curl -s -X POST http://localhost:8000/jobs/$JOB_ID/assign \
  -H 'Content-Type: application/json' \
  -d '{"partner_id":"P-9"}'

# Duplicate assign (expect 409)
curl -s -X POST http://localhost:8000/jobs/$JOB_ID/assign \
  -H 'Content-Type: application/json' \
  -d '{"partner_id":"P-10"}'
```

### State Machine

```bash
# Valid transitions (expect 200 for each)
curl -s -X POST http://localhost:8000/jobs/$JOB_ID/status \
  -H 'Content-Type: application/json' -d '{"status":"PICKED_UP"}'

curl -s -X POST http://localhost:8000/jobs/$JOB_ID/status \
  -H 'Content-Type: application/json' -d '{"status":"IN_TRANSIT"}'

curl -s -X POST http://localhost:8000/jobs/$JOB_ID/status \
  -H 'Content-Type: application/json' -d '{"status":"DELIVERED"}'

curl -s -X POST http://localhost:8000/jobs/$JOB_ID/status \
  -H 'Content-Type: application/json' -d '{"status":"COMPLETED"}'

# Invalid: backward transition (expect 400)
curl -s -X POST http://localhost:8000/jobs/$JOB_ID/status \
  -H 'Content-Type: application/json' -d '{"status":"ASSIGNED"}'

# Invalid: bypass /assign via /status (create a new job first)
export JOB2=$(curl -s -X POST http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -d '{"transporter_id":"T-2","pickup_location":"A","drop_location":"B","cargo_details":"C","weight":1}' | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")

curl -s -X POST http://localhost:8000/jobs/$JOB2/status \
  -H 'Content-Type: application/json' -d '{"status":"ASSIGNED"}'
# Expect 400: "Use POST /jobs/{id}/assign to assign a partner"
```

### Event Processing (Async)

Check worker logs to see events being processed:
```bash
docker-compose logs worker --tail=20
```

You should see `event.received`, `notification.send`, `analytics.log`, and `event.processed` entries for each status change.

### Timeline & Audit

```bash
curl -s http://localhost:8000/jobs/$JOB_ID/timeline | python3 -m json.tool
```

Returns all events in chronological order: JOB_CREATED, PARTNER_ASSIGNED, STATUS_UPDATED (x4).

### List & Filter

```bash
# All jobs
curl -s http://localhost:8000/jobs

# Filter by status
curl -s 'http://localhost:8000/jobs?status=COMPLETED'

# Invalid filter (expect 400)
curl -s 'http://localhost:8000/jobs?status=BOGUS'
```

### Health & Logging

```bash
# Health check probes DB + Redis (expect 200 with all "ok")
curl -s http://localhost:8000/health

# View structured JSON logs
docker-compose logs api --tail=20
```

---

## Automated Tests

Tests use in-memory SQLite — no Docker or external services needed.

```bash
# Install dependencies
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Run tests
pytest -v
```

### What's tested

**Job creation**: Valid payload (201), missing fields (422), invalid weight (422), zero weight (422)
**Job retrieval**: Existing job (200), non-existent (404)
**Assignment**: Valid assign (200→ASSIGNED), duplicate (409), already-progressed job (409)
**State machine**: Full lifecycle (CREATED→COMPLETED), skip transition (400), backward (400), bypass /assign via /status (400), idempotent same-status (200), transition past COMPLETED (400)
**Unit: transitions**: `allowed_transitions()` mapping correctness, COMPLETED has no next state
**Timeline**: 3 events in order after assign+pickup, missing job (404)
**List/filter**: List all, filter by status, invalid filter (400)
**Health**: Returns 200 with db=ok