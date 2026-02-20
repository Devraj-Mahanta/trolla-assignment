import structlog
from rq import Queue
from redis import Redis

from app.config import get_settings

logger = structlog.get_logger(__name__)

_redis_conn = None
_queue = None


def _get_queue() -> Queue:
    global _redis_conn, _queue
    if _queue is None:
        settings = get_settings()
        _redis_conn = Redis.from_url(settings.redis_url)
        _queue = Queue("events", connection=_redis_conn)
    return _queue


def enqueue_event(job_id: str, event_type: str, payload: dict | None = None):
    logger.info("enqueue_event", job_id=job_id, event_type=event_type, payload=payload)
    try:
        _get_queue().enqueue("worker.handle_event", job_id, event_type, payload or {})
    except Exception as exc:
        logger.warning("enqueue_event_failed", error=str(exc))
