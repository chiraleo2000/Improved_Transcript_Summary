"""Cross-cutting request middlewares.

- RequestIDMiddleware: ensures every request gets an ``X-Request-ID`` header
  (propagated from the client or freshly generated). The ID is attached to
  ``request.state.request_id`` for downstream handlers and logs.
- IdempotencyMiddleware: for POST requests carrying ``Idempotency-Key``,
  caches the response in Redis for 24h. Concurrent replays return the cached
  body + status.
"""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import settings

logger = logging.getLogger(__name__)

_REQUEST_ID_HEADER = "X-Request-ID"
_IDEMPOTENCY_HEADER = "Idempotency-Key"
_IDEMPOTENCY_TTL_SECONDS = 24 * 60 * 60
_IDEMPOTENCY_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        rid = request.headers.get(_REQUEST_ID_HEADER) or uuid.uuid4().hex
        request.state.request_id = rid
        response = await call_next(request)
        response.headers[_REQUEST_ID_HEADER] = rid
        return response


def _scope_cache_key(method: str, path: str, key: str) -> str:
    digest = hashlib.sha256(f"{method}:{path}:{key}".encode()).hexdigest()
    return f"idemp:{digest}"


class IdempotencyMiddleware(BaseHTTPMiddleware):
    """Cache successful mutating responses keyed by ``Idempotency-Key`` in
    Redis. Replays return the cached payload. Failed responses (>=500) are
    NOT cached so the client can retry cleanly.
    """

    def __init__(self, app, redis_url: str | None = None) -> None:
        super().__init__(app)
        self._redis_url = redis_url or settings.redis_url
        self._client = None  # lazy

    def _redis(self):
        if self._client is None:
            try:
                import redis.asyncio as aioredis  # noqa: PLC0415

                self._client = aioredis.from_url(self._redis_url)
            except Exception:  # noqa: BLE001
                self._client = False
        return self._client if self._client is not False else None

    async def _get_cached(self, redis, cache_key: str) -> Response | None:
        try:
            cached = await redis.get(cache_key)
        except Exception:  # noqa: BLE001
            return None
        if not cached:
            return None
        try:
            payload = json.loads(cached)
        except Exception:  # noqa: BLE001
            return None
        return JSONResponse(
            payload.get("body"),
            status_code=payload.get("status", 200),
            headers={"X-Idempotent-Replay": "true"},
        )

    async def _store_and_rebuild(self, redis, cache_key: str, response: Response) -> Response:
        body_bytes = b""
        async for chunk in response.body_iterator:
            body_bytes += chunk
        try:
            body_json = json.loads(body_bytes) if body_bytes else None
        except Exception:  # noqa: BLE001
            body_json = None
        if body_json is not None:
            try:
                await redis.set(
                    cache_key,
                    json.dumps({"status": response.status_code, "body": body_json}),
                    ex=_IDEMPOTENCY_TTL_SECONDS,
                )
            except Exception:  # noqa: BLE001
                logger.exception("idempotency cache write failed")
        return Response(
            content=body_bytes,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
        )

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.method not in _IDEMPOTENCY_METHODS:
            return await call_next(request)
        key = request.headers.get(_IDEMPOTENCY_HEADER)
        if not key or len(key) > 200:
            return await call_next(request)
        redis = self._redis()
        if redis is None:
            return await call_next(request)

        cache_key = _scope_cache_key(request.method, request.url.path, key)
        cached = await self._get_cached(redis, cache_key)
        if cached is not None:
            return cached

        response = await call_next(request)
        if response.status_code >= 500:
            return response
        return await self._store_and_rebuild(redis, cache_key, response)


