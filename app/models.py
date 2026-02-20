import enum
import uuid
from datetime import datetime, timezone


def _utcnow():
    return datetime.now(timezone.utc)

from sqlalchemy import Column, DateTime, Float, ForeignKey, JSON, Integer, String, CHAR
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import relationship

from app.db import Base, generate_uuid

class GUID(TypeDecorator):
    impl = CHAR
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(PGUUID(as_uuid=True))
        return dialect.type_descriptor(CHAR(36))

    def process_bind_param(self, value, dialect):
        if value is None:
            return value
        if dialect.name == "postgresql":
            return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
        return str(value) if isinstance(value, uuid.UUID) else str(uuid.UUID(str(value)))

    def process_result_value(self, value, dialect):
        if value is None:
            return value
        if isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(str(value))


class JobStatus(str, enum.Enum):
    CREATED = "CREATED"
    ASSIGNED = "ASSIGNED"
    PICKED_UP = "PICKED_UP"
    IN_TRANSIT = "IN_TRANSIT"
    DELIVERED = "DELIVERED"
    COMPLETED = "COMPLETED"

    @classmethod
    def allowed_transitions(cls) -> dict:
        return {
            cls.CREATED: cls.ASSIGNED,
            cls.ASSIGNED: cls.PICKED_UP,
            cls.PICKED_UP: cls.IN_TRANSIT,
            cls.IN_TRANSIT: cls.DELIVERED,
            cls.DELIVERED: cls.COMPLETED,
        }


class Job(Base):
    __tablename__ = "jobs"

    id = Column(GUID(), primary_key=True, default=generate_uuid)
    transporter_id = Column(String, nullable=False)
    pickup_location = Column(String, nullable=False)
    drop_location = Column(String, nullable=False)
    cargo_details = Column(String, nullable=False)
    weight = Column(Float, nullable=False)
    status = Column(String(32), nullable=False, default=JobStatus.CREATED.value)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    assignment = relationship("Assignment", back_populates="job", uselist=False)
    events = relationship("JobEvent", back_populates="job", order_by="JobEvent.created_at")


class Assignment(Base):
    __tablename__ = "assignments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(GUID(), ForeignKey("jobs.id", ondelete="CASCADE"), unique=True, nullable=False)
    partner_id = Column(String, nullable=False)
    assigned_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    job = relationship("Job", back_populates="assignment")


class JobEvent(Base):
    __tablename__ = "job_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(GUID(), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    event_type = Column(String(64), nullable=False)
    from_status = Column(String(32))
    to_status = Column(String(32))
    payload = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    job = relationship("Job", back_populates="events")