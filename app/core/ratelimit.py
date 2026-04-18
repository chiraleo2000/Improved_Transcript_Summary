"""SlowAPI integration with Redis storage.

Single shared ``limiter`` instance used by API routers and the app itself.
Keyed by client IP (from :class:`starlette.requests.Request`). Storage lives
in Redis so limits are consistent across gunicorn workers.
"""
from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings

limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=settings.redis_url,
    default_limits=[],
    headers_enabled=False,
)
