import time
import structlog
from rq import Worker
from redis import Redis

from app.config import get_settings

settings = get_settings()

structlog.configure(processors=[
    structlog.processors.add_log_level,
    structlog.processors.TimeStamper(fmt="iso"),
    structlog.processors.JSONRenderer(),
])
logger = structlog.get_logger(__name__)

HANDLERS = {
    "JOB_CREATED": lambda jid, p: logger.info("notification.send", job_id=jid, to="transporter", msg=f"Job {jid} created"),
    "PARTNER_ASSIGNED": lambda jid, p: logger.info("notification.send", job_id=jid, to=p.get("partner_id"), msg=f"Assigned to job {jid}"),
    "STATUS_UPDATED": lambda jid, p: logger.info("analytics.log", job_id=jid, new_status=p.get("status"), msg="ETA recalculated"),
}


def handle_event(job_id: str, event_type: str, payload: dict):
    logger.info("event.received", job_id=job_id, event_type=event_type)

    handler = HANDLERS.get(event_type)
    if handler:
        handler(job_id, payload)
    else:
        logger.warning("event.unhandled", job_id=job_id, event_type=event_type)

    time.sleep(0.05)
    logger.info("event.processed", job_id=job_id, event_type=event_type)
    return True


def main():
    redis_conn = Redis.from_url(settings.redis_url)
    worker = Worker(["events"], connection=redis_conn)
    logger.info("worker.starting", queue="events")
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
