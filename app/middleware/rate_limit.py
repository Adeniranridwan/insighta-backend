import time
import logging
import os
from collections import defaultdict
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

# ── Logging setup ─────────────────────────────────────────────────────────────

os.makedirs("logs", exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("logs/app.log"),
    ],
)
logger = logging.getLogger("insighta")


# ── Rate limiter (simple in-memory sliding window) ───────────────────────────

RATE_LIMIT      = int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))
RATE_WINDOW     = 60  # seconds

_request_log: dict[str, list[float]] = defaultdict(list)


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        ip  = _get_client_ip(request)
        now = time.time()

        window_start = now - RATE_WINDOW
        hits = _request_log[ip]
        _request_log[ip] = [t for t in hits if t > window_start]

        if len(_request_log[ip]) >= RATE_LIMIT:
            logger.warning(f"Rate limit exceeded | ip={ip} | path={request.url.path}")
            return JSONResponse(
                status_code=429,
                content={"status": "error", "message": "Too many requests. Please slow down."},
            )

        _request_log[ip].append(now)

        start   = time.time()
        response: Response = await call_next(request)
        elapsed = (time.time() - start) * 1000

        logger.info(
            f"{request.method} {request.url.path} | "
            f"status={response.status_code} | "
            f"ip={ip} | "
            f"duration={elapsed:.1f}ms"
        )
        return response


# ── API version header check ──────────────────────────────────────────────────

class ApiVersionMiddleware(BaseHTTPMiddleware):
    """Reject /api/* requests that don't carry X-API-Version: 1"""

    async def dispatch(self, request: Request, call_next):
        if request.url.path.startswith("/api/"):
            version = request.headers.get("X-API-Version")
            if version != "1":
                return JSONResponse(
                    status_code=400,
                    content={"status": "error", "message": "API version header required"},
                )
        return await call_next(request)
