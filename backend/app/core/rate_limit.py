"""Shared Redis-backed sliding-window rate limiter with safe local in-memory fallback."""

from __future__ import annotations

from collections import defaultdict
import logging
import threading
import time
from typing import Dict, List, Optional
import uuid

from fastapi import HTTPException, Request, status
import redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_local_lock = threading.Lock()
_local_buckets: Dict[str, List[float]] = defaultdict(list)
_redis_clients: Dict[str, redis.Redis] = {}


def get_client_ip(request: Request) -> str:
    """Extract client IP safely, honoring trusted proxy forwarding headers."""
    forwarded_for = request.headers.get("x-forwarded-for", "").strip()
    if forwarded_for:
        first_ip = forwarded_for.split(",", 1)[0].strip()
        if first_ip:
            return first_ip
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _get_redis_client(redis_url: str) -> Optional[redis.Redis]:
    url = redis_url.strip()
    if not url:
        return None
    client = _redis_clients.get(url)
    if client is None:
        client = redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        _redis_clients[url] = client
    return client


def _enforce_in_memory(bucket_key: str, max_requests: int, window_seconds: int) -> None:
    now = time.monotonic()
    cutoff = now - window_seconds
    with _local_lock:
        recent = [ts for ts in _local_buckets[bucket_key] if ts > cutoff]
        if len(recent) >= max_requests:
            _local_buckets[bucket_key] = recent
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please try again shortly.",
                headers={"Retry-After": str(window_seconds)},
            )
        recent.append(now)
        _local_buckets[bucket_key] = recent


def _enforce_redis(
    client: redis.Redis,
    bucket_key: str,
    max_requests: int,
    window_seconds: int,
) -> None:
    now_ms = int(time.time() * 1000)
    cutoff_ms = now_ms - (window_seconds * 1000)
    member = f"{now_ms}:{uuid.uuid4().hex[:8]}"
    redis_key = f"rl:{bucket_key}"

    pipe = client.pipeline()
    pipe.zremrangebyscore(redis_key, 0, cutoff_ms)
    pipe.zcard(redis_key)
    _, current_count = pipe.execute()

    if int(current_count) >= max_requests:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again shortly.",
            headers={"Retry-After": str(window_seconds)},
        )

    add_pipe = client.pipeline()
    add_pipe.zadd(redis_key, {member: now_ms})
    add_pipe.expire(redis_key, window_seconds + 5)
    add_pipe.execute()


def enforce_rate_limit(
    scope: str,
    identifier: str,
    *,
    max_requests: int,
    window_seconds: int = 60,
) -> None:
    """Enforce sliding-window rate limit using Redis when configured.

    In production mode, Redis unavailability fails closed (HTTP 503) rather than
    silently weakening multi-worker protection. In non-production environments,
    missing or unreachable Redis falls back to local in-memory rate limiting.
    """
    bucket_key = f"{scope}:{identifier}"
    settings = get_settings()
    redis_url = settings.REDIS_URL.strip()
    is_prod = settings.APP_ENV.lower() == "production"

    if redis_url:
        try:
            client = _get_redis_client(redis_url)
            if client is not None:
                _enforce_redis(client, bucket_key, max_requests, window_seconds)
                return
        except HTTPException:
            raise
        except Exception as exc:
            if is_prod:
                logger.error(
                    "[ALERT][SECURITY] Shared Redis rate limiter unavailable in production (%s).",
                    type(exc).__name__,
                )
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Rate limiting service temporarily unavailable. Please try again later.",
                ) from exc
            logger.warning(
                "Redis rate limiter unavailable (%s); falling back to in-memory limiter.",
                type(exc).__name__,
            )
    elif is_prod:
        logger.error(
            "[ALERT][SECURITY] REDIS_URL is not configured in production; failing closed for %s.",
            scope,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Rate limiting service is not configured.",
        )

    _enforce_in_memory(bucket_key, max_requests, window_seconds)


def reset_local_rate_limits(scope: Optional[str] = None) -> None:
    """Clear in-memory rate-limit buckets globally or for one scope (used by tests)."""
    with _local_lock:
        if scope is None:
            _local_buckets.clear()
            return
        prefix = f"{scope}:"
        for key in [k for k in _local_buckets if k.startswith(prefix)]:
            del _local_buckets[key]


class ScopedRateLimitShim:
    """Backwards-compatible test handle whose .clear() resets one limiter scope."""

    def __init__(self, scope: str) -> None:
        self.scope = scope

    def clear(self) -> None:
        reset_local_rate_limits(self.scope)
