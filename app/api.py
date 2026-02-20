import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.db import get_session
from app.schemas import (
    AssignRequest,
    JobCreate,
    JobResponse,
    StatusUpdateRequest,
    TimelineResponse,
)
from app import services

router = APIRouter()


def get_db():
    try:
        with get_session() as session:
            yield session
    except (OperationalError, ProgrammingError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable or migrations not run",
        ) from exc


@router.post("/jobs", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
def create_job(payload: JobCreate, session: Session = Depends(get_db)):
    job = services.create_job(session, payload)
    return job


@router.get("/jobs", response_model=list[JobResponse])
def list_jobs(
    status_filter: str | None = Query(None, alias="status"),
    session: Session = Depends(get_db),
):
    status_enum = None
    if status_filter:
        try:
            status_enum = services.JobStatus(status_filter)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid status filter")
    jobs = services.list_jobs(session, status_enum)
    return jobs


@router.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: uuid.UUID, session: Session = Depends(get_db)):
    try:
        job = services.get_job_or_404(session, job_id)
    except services.JobNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


@router.post("/jobs/{job_id}/assign", response_model=JobResponse)
def assign_job(job_id: uuid.UUID, payload: AssignRequest, session: Session = Depends(get_db)):
    try:
        job = services.assign_partner(session, job_id, payload)
    except services.JobNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    except services.InvalidTransition as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except services.DuplicateAssignment:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Job already assigned")
    return job


@router.post("/jobs/{job_id}/status", response_model=JobResponse)
def update_status(job_id: uuid.UUID, payload: StatusUpdateRequest, session: Session = Depends(get_db)):
    try:
        job = services.transition_status(session, job_id, payload)
    except services.JobNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    except services.InvalidTransition as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return job


@router.get("/jobs/{job_id}/timeline", response_model=TimelineResponse)
def get_timeline(job_id: uuid.UUID, session: Session = Depends(get_db)):
    try:
        events = services.get_timeline(session, job_id)
    except services.JobNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return {"events": events}
