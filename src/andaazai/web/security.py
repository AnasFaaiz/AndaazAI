"""Optional access gate and per-client rate limit for the public web app."""

import hashlib
import hmac
import threading
import time
from collections import defaultdict, deque

COOKIE_NAME = "andaazai_auth"
COOKIE_MAX_AGE = 30 * 24 * 3600


def auth_cookie_value(token: str) -> str:
    """Derived value stored in the cookie, so the raw token never sits in the browser."""
    return hmac.new(token.encode("utf-8"), b"andaazai-session", hashlib.sha256).hexdigest()


def token_matches(supplied: str, token: str) -> bool:
    return hmac.compare_digest(supplied.encode("utf-8"), token.encode("utf-8"))


def cookie_matches(cookie_header: str | None, token: str) -> bool:
    if not cookie_header:
        return False
    expected = auth_cookie_value(token)
    for part in cookie_header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE_NAME and hmac.compare_digest(value, expected):
            return True
    return False


def bearer_matches(auth_header: str | None, token: str) -> bool:
    prefix = "Bearer "
    return (
        bool(auth_header)
        and auth_header.startswith(prefix)
        and token_matches(auth_header[len(prefix) :].strip(), token)
    )


class RateLimiter:
    """Sliding window: at most `limit` accepted jobs per client per `window_sec` (0 = off)."""

    def __init__(self, limit: int, window_sec: float = 3600.0) -> None:
        self.limit = limit
        self.window_sec = window_sec
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, client: str, now: float) -> deque[float]:
        hits = self._hits[client]
        while hits and now - hits[0] >= self.window_sec:
            hits.popleft()
        return hits

    def retry_after(self, client: str) -> int:
        """Seconds until `client` may start another job (0 = allowed now)."""
        if self.limit <= 0:
            return 0
        now = time.monotonic()
        with self._lock:
            hits = self._prune(client, now)
            if len(hits) < self.limit:
                return 0
            return max(1, int(self.window_sec - (now - hits[0])) + 1)

    def record(self, client: str) -> None:
        if self.limit <= 0:
            return
        with self._lock:
            self._prune(client, time.monotonic()).append(time.monotonic())
