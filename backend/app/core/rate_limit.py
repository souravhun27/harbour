import ipaddress
import threading
import time
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from app.core.config import settings


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter with memory cleanup."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # key -> list of timestamp floats
        self._records: dict[str, list[float]] = {}
        self._last_cleanup = time.time()

    def check(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        now = time.time()
        cutoff = now - window_seconds

        with self._lock:
            # Periodic cleanup every 60 seconds
            if now - self._last_cleanup > 60:
                self._cleanup(cutoff)
                self._last_cleanup = now

            timestamps = self._records.get(key, [])
            # Filter timestamps in current window
            valid_timestamps = [ts for ts in timestamps if ts > cutoff]

            if len(valid_timestamps) >= max_requests:
                oldest_in_window = valid_timestamps[0]
                retry_after = max(1, int(oldest_in_window + window_seconds - now))
                self._records[key] = valid_timestamps
                return False, retry_after

            valid_timestamps.append(now)
            self._records[key] = valid_timestamps
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._records.clear()

    def _cleanup(self, cutoff: float) -> None:
        keys_to_delete = []
        for key, timestamps in self._records.items():
            valid = [ts for ts in timestamps if ts > cutoff]
            if not valid:
                keys_to_delete.append(key)
            else:
                self._records[key] = valid
        for key in keys_to_delete:
            del self._records[key]


_limiter = InMemoryRateLimiter()


def get_client_ip(request: Request) -> str:
    """Extract client IP, inspecting X-Forwarded-For only when behind configured trusted proxies."""
    direct_ip = request.client.host if request.client else "127.0.0.1"

    trusted_proxies = settings.trusted_proxy_hosts
    if not trusted_proxies:
        return direct_ip

    is_trusted = False
    for trusted in trusted_proxies:
        try:
            if "/" in trusted:
                if ipaddress.ip_address(direct_ip) in ipaddress.ip_network(trusted, strict=False):
                    is_trusted = True
                    break
            elif direct_ip == trusted:
                is_trusted = True
                break
        except ValueError:
            if direct_ip == trusted:
                is_trusted = True
                break

    if is_trusted:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            # First element is client IP in standard X-Forwarded-For: client, proxy1, proxy2
            client_candidate = forwarded_for.split(",")[0].strip()
            if client_candidate:
                return client_candidate

    return direct_ip


def rate_limiter(
    max_requests: int,
    window_seconds: int,
    scope: str = "default",
    *,
    always: bool = False,
) -> Callable[[Request], None]:
    """FastAPI dependency to enforce rate limits.

    ``always=True`` enforces the limit even in development, for endpoints that
    are reachable without an account (such as public QR reports).
    """

    def dependency(request: Request) -> None:
        if not always and not settings.rate_limit_enabled and not settings.is_production:
            return

        client_ip = get_client_ip(request)
        key = f"{scope}:{client_ip}"

        allowed, retry_after = _limiter.check(key, max_requests, window_seconds)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

    return dependency
