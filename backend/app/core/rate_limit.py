from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings

_WINDOW_SECONDS = 60

# In-process sliding-window limiter. Production deployments should front the API
# with Redis-backed limiting (documented) since state is per worker.
_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()

_EXEMPT_PREFIXES = ("/docs", "/redoc", "/openapi.json", "/health")


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if any(path.startswith(prefix) for prefix in _EXEMPT_PREFIXES):
            return await call_next(request)

        identity = request.client.host if request.client else "unknown"
        auth_header = request.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            identity = auth_header[-24:]

        now = time.monotonic()
        limit = max(settings.app_rate_limit_per_minute, 1)
        with _lock:
            bucket = _hits[identity]
            while bucket and now - bucket[0] > _WINDOW_SECONDS:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = int(_WINDOW_SECONDS - (now - bucket[0])) + 1
                return JSONResponse(
                    status_code=429,
                    content={"error": {"code": "rate_limited", "message": "Too many requests"}},
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

        return await call_next(request)


def reset_rate_limiter() -> None:
    with _lock:
        _hits.clear()
