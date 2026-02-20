import time
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from sqlalchemy import text
from redis import Redis

from app.api import router
from app.config import get_settings
from app.db import get_engine

settings = get_settings()

structlog.configure(processors=[
    structlog.processors.add_log_level,
    structlog.processors.TimeStamper(fmt="iso"),
    structlog.processors.JSONRenderer(),
])
logger = structlog.get_logger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", env=settings.app_env)
    yield
    logger.info("shutdown")

app = FastAPI(title="Trolla Freight API", version="1.0", lifespan=lifespan)

@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    duration_ms = round((time.time() - start) * 1000, 2)
    logger.info(
        "request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration_ms=duration_ms,
    )
    return response

@app.get("/health")
async def health():
    checks = {"service": "trolla-api"}

    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception:
        checks["db"] = "unavailable"

    try:
        r = Redis.from_url(settings.redis_url, socket_connect_timeout=2)
        r.ping()
        checks["redis"] = "ok"
        r.close()
    except Exception:
        checks["redis"] = "unavailable"

    all_ok = checks["db"] == "ok" and checks["redis"] == "ok"
    checks["status"] = "ok" if all_ok else "degraded"

    from fastapi.responses import JSONResponse
    status_code = 200 if all_ok else 503
    return JSONResponse(content=checks, status_code=status_code)

app.include_router(router)