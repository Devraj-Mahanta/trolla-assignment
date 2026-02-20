from datetime import datetime, timezone
from typing import List, Optional
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import events
from app.models import Assignment, Job, JobEvent, JobStatus
from app.schemas import JobCreate, StatusUpdateRequest, AssignRequest


class JobNotFound(Exception):
    pass


class InvalidTransition(Exception):
    pass


class DuplicateAssignment(Exception):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_job(session: Session, payload: JobCreate) -> Job:
    now = _utcnow()
    job = Job(
        transporter_id=payload.transporter_id,
        pickup_location=payload.pickup_location,
        drop_location=payload.drop_location,
        cargo_details=payload.cargo_details,
        weight=payload.weight,
        status=JobStatus.CREATED.value,
        created_at=now,
        updated_at=now,
    )
    session.add(job)
    session.flush()

    _record_event(session, job, "JOB_CREATED", None, JobStatus.CREATED.value, payload.model_dump())
    events.enqueue_event(str(job.id), "JOB_CREATED", payload.model_dump())
    return job


def get_job_or_404(session: Session, job_id: uuid.UUID) -> Job:
    job = session.get(Job, job_id)
    if not job:
        raise JobNotFound()
    return job


def assign_partner(session: Session, job_id: uuid.UUID, payload: AssignRequest) -> Job:
    job = get_job_or_404(session, job_id)

    if job.assignment:
        raise DuplicateAssignment()

    if job.status != JobStatus.CREATED.value:
        raise InvalidTransition("Job must be in CREATED status to assign a partner")

    assignment = Assignment(job_id=job.id, partner_id=payload.partner_id)
    session.add(assignment)

    _record_event(session, job, "PARTNER_ASSIGNED", job.status, JobStatus.ASSIGNED.value, payload.model_dump())
    job.status = JobStatus.ASSIGNED.value
    job.updated_at = _utcnow()

    events.enqueue_event(str(job.id), "PARTNER_ASSIGNED", payload.model_dump())
    return job


def transition_status(session: Session, job_id: uuid.UUID, payload: StatusUpdateRequest) -> Job:
    job = get_job_or_404(session, job_id)
    desired = payload.status.value

    if job.status == desired:
        return job

    if JobStatus(job.status) == JobStatus.CREATED and payload.status == JobStatus.ASSIGNED:
        raise InvalidTransition("Use POST /jobs/{id}/assign to assign a partner")

    allowed = JobStatus.allowed_transitions().get(JobStatus(job.status))
    if not allowed or allowed.value != desired:
        raise InvalidTransition(f"Invalid transition from {job.status} to {desired}")

    _record_event(session, job, "STATUS_UPDATED", job.status, desired, payload.model_dump())
    job.status = desired
    job.updated_at = _utcnow()

    events.enqueue_event(str(job.id), "STATUS_UPDATED", payload.model_dump())
    return job


def get_timeline(session: Session, job_id: uuid.UUID) -> List[JobEvent]:
    job = get_job_or_404(session, job_id)
    return job.events


def list_jobs(session: Session, status: Optional[JobStatus] = None) -> List[Job]:
    stmt = select(Job).order_by(Job.created_at.desc())
    if status:
        stmt = stmt.where(Job.status == status.value)
    return list(session.scalars(stmt).all())


def _record_event(session: Session, job: Job, event_type: str, from_status: str | None, to_status: str | None, payload: dict):
    evt = JobEvent(
        job_id=job.id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        payload=payload,
    )
    session.add(evt)
    session.flush()
