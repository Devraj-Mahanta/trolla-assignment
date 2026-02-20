import os
import uuid

import pytest
from fastapi.testclient import TestClient

# Configure test env before importing app modules
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["REDIS_URL"] = "redis://localhost:6379/0"

from app.main import app
from app.db import Base, get_engine


@pytest.fixture(autouse=True)
def _reset_db():
    """Drop and recreate all tables between tests for full isolation."""
    engine = get_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def client():
    return TestClient(app)


JOB_PAYLOAD = {
    "transporter_id": "T-1",
    "pickup_location": "KOL",
    "drop_location": "GHY",
    "cargo_details": "Widgets",
    "weight": 10.0,
}


def _create_job(client):
    return client.post("/jobs", json=JOB_PAYLOAD).json()


# Job Creation

def test_create_job(client):
    resp = client.post("/jobs", json=JOB_PAYLOAD)
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "CREATED"
    assert data["transporter_id"] == "T-1"
    assert "id" in data
    assert "created_at" in data
    assert "updated_at" in data


def test_create_job_missing_fields(client):
    resp = client.post("/jobs", json={"transporter_id": "T-1"})
    assert resp.status_code == 422


def test_create_job_invalid_weight(client):
    resp = client.post("/jobs", json={**JOB_PAYLOAD, "weight": -5})
    assert resp.status_code == 422


def test_create_job_zero_weight(client):
    resp = client.post("/jobs", json={**JOB_PAYLOAD, "weight": 0})
    assert resp.status_code == 422


# Get Job

def test_get_job(client):
    job = _create_job(client)
    resp = client.get(f"/jobs/{job['id']}")
    assert resp.status_code == 200
    assert resp.json()["id"] == job["id"]


def test_get_job_not_found(client):
    resp = client.get(f"/jobs/{uuid.uuid4()}")
    assert resp.status_code == 404


# Partner Assignment

def test_assign_partner(client):
    job = _create_job(client)
    resp = client.post(f"/jobs/{job['id']}/assign", json={"partner_id": "P-9"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "ASSIGNED"


def test_duplicate_assignment_returns_409(client):
    job = _create_job(client)
    client.post(f"/jobs/{job['id']}/assign", json={"partner_id": "P-9"})
    resp = client.post(f"/jobs/{job['id']}/assign", json={"partner_id": "P-10"})
    assert resp.status_code == 409


def test_assign_already_progressed_job_returns_409(client):
    job = _create_job(client)
    client.post(f"/jobs/{job['id']}/assign", json={"partner_id": "P-9"})
    client.post(f"/jobs/{job['id']}/status", json={"status": "PICKED_UP"})
    resp = client.post(f"/jobs/{job['id']}/assign", json={"partner_id": "P-10"})
    assert resp.status_code == 409


# State Machine — Full Lifecycle

def test_full_status_lifecycle(client):
    job = _create_job(client)
    job_id = job["id"]

    assign_resp = client.post(f"/jobs/{job_id}/assign", json={"partner_id": "P-9"})
    assert assign_resp.status_code == 200
    assert assign_resp.json()["status"] == "ASSIGNED"

    for expected in ["PICKED_UP", "IN_TRANSIT", "DELIVERED", "COMPLETED"]:
        resp = client.post(f"/jobs/{job_id}/status", json={"status": expected})
        assert resp.status_code == 200
        assert resp.json()["status"] == expected


def test_skip_transition_rejected(client):
    job = _create_job(client)
    resp = client.post(f"/jobs/{job['id']}/status", json={"status": "PICKED_UP"})
    assert resp.status_code == 400


def test_backward_transition_rejected(client):
    job = _create_job(client)
    job_id = job["id"]
    client.post(f"/jobs/{job_id}/assign", json={"partner_id": "P-1"})
    client.post(f"/jobs/{job_id}/status", json={"status": "PICKED_UP"})
    resp = client.post(f"/jobs/{job_id}/status", json={"status": "ASSIGNED"})
    assert resp.status_code == 400


def test_assign_via_status_endpoint_blocked(client):
    job = _create_job(client)
    resp = client.post(f"/jobs/{job['id']}/status", json={"status": "ASSIGNED"})
    assert resp.status_code == 400
    assert "assign" in resp.json()["detail"].lower()


def test_idempotent_status_update(client):
    job = _create_job(client)
    job_id = job["id"]
    client.post(f"/jobs/{job_id}/assign", json={"partner_id": "P-1"})
    client.post(f"/jobs/{job_id}/status", json={"status": "PICKED_UP"})
    resp = client.post(f"/jobs/{job_id}/status", json={"status": "PICKED_UP"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "PICKED_UP"


def test_transition_completed_job_rejected(client):
    job = _create_job(client)
    job_id = job["id"]
    client.post(f"/jobs/{job_id}/assign", json={"partner_id": "P-1"})
    for s in ["PICKED_UP", "IN_TRANSIT", "DELIVERED", "COMPLETED"]:
        client.post(f"/jobs/{job_id}/status", json={"status": s})
    resp = client.post(f"/jobs/{job_id}/status", json={"status": "CREATED"})
    assert resp.status_code == 400


# State Machine — Unit-Level (direct service calls)

def test_allowed_transitions_mapping():
    from app.models import JobStatus
    t = JobStatus.allowed_transitions()
    assert t[JobStatus.CREATED] == JobStatus.ASSIGNED
    assert t[JobStatus.ASSIGNED] == JobStatus.PICKED_UP
    assert t[JobStatus.PICKED_UP] == JobStatus.IN_TRANSIT
    assert t[JobStatus.IN_TRANSIT] == JobStatus.DELIVERED
    assert t[JobStatus.DELIVERED] == JobStatus.COMPLETED
    assert JobStatus.COMPLETED not in t


# Timeline / Audit

def test_timeline_events_in_order(client):
    job = _create_job(client)
    job_id = job["id"]
    client.post(f"/jobs/{job_id}/assign", json={"partner_id": "PX"})
    client.post(f"/jobs/{job_id}/status", json={"status": "PICKED_UP"})

    timeline = client.get(f"/jobs/{job_id}/timeline")
    assert timeline.status_code == 200
    events = timeline.json()["events"]
    assert len(events) == 3
    assert events[0]["event_type"] == "JOB_CREATED"
    assert events[1]["event_type"] == "PARTNER_ASSIGNED"
    assert events[2]["event_type"] == "STATUS_UPDATED"
    assert events[2]["from_status"] == "ASSIGNED"
    assert events[2]["to_status"] == "PICKED_UP"


def test_timeline_not_found(client):
    resp = client.get(f"/jobs/{uuid.uuid4()}/timeline")
    assert resp.status_code == 404


# List / Filter Jobs

def test_list_jobs(client):
    id1 = _create_job(client)["id"]
    id2 = _create_job(client)["id"]
    resp = client.get("/jobs")
    assert resp.status_code == 200
    ids = [j["id"] for j in resp.json()]
    assert id1 in ids and id2 in ids


def test_list_jobs_filter_by_status(client):
    job = _create_job(client)
    client.post(f"/jobs/{job['id']}/assign", json={"partner_id": "PX"})

    assigned = client.get("/jobs", params={"status": "ASSIGNED"})
    assert any(j["id"] == job["id"] for j in assigned.json())

    created = client.get("/jobs", params={"status": "CREATED"})
    assert not any(j["id"] == job["id"] for j in created.json())


def test_list_jobs_invalid_status_returns_400(client):
    resp = client.get("/jobs", params={"status": "BOGUS"})
    assert resp.status_code == 400


# Health Check

def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["service"] == "trolla-api"
    assert data["db"] == "ok"
