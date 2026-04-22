from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request


class InMemoryRateLimiter:
    def __init__(self, max_requests: int = 60, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._store: dict[str, deque[datetime]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = datetime.now(timezone.utc)
        threshold = now - timedelta(seconds=self.window_seconds)
        q = self._store[key]
        while q and q[0] < threshold:
            q.popleft()
        if len(q) >= self.max_requests:
            raise HTTPException(status_code=429, detail="Too many requests")
        q.append(now)


rate_limiter = InMemoryRateLimiter(max_requests=120, window_seconds=60)


def get_client_key(request: Request) -> str:
    return request.headers.get("X-Api-Key", request.client.host if request.client else "unknown")

