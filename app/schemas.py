import uuid
from datetime import datetime
from typing import Optional, List

from pydantic import BaseModel, ConfigDict, Field

from app.models import JobStatus


class JobCreate(BaseModel):
    transporter_id: str
    pickup_location: str
    drop_location: str
    cargo_details: str
    weight: float = Field(gt=0)


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transporter_id: str
    pickup_location: str
    drop_location: str
    cargo_details: str
    weight: float
    status: JobStatus
    created_at: datetime
    updated_at: datetime


class AssignRequest(BaseModel):
    partner_id: str


class StatusUpdateRequest(BaseModel):
    status: JobStatus


class JobEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_type: str
    from_status: Optional[JobStatus] = None
    to_status: Optional[JobStatus] = None
    payload: Optional[dict] = None
    created_at: datetime


class TimelineResponse(BaseModel):
    events: List[JobEventResponse]
