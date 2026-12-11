"""Bounded-memory, concurrency-safe per-client and global auth rate limiter."""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque
from typing import Callable

from fastapi import HTTPException, Request


class AuthRateLimiter:
    """Sliding-window rate limiter protecting scrypt/JWT verification from CPU DoS."""

    def __init__(
        self,
        *,
        per_client_limit: int = 60,
        global_limit: int = 300,
        window_seconds: float = 60.0,
        max_clients: int = 4096,
        trust_forwarded_headers: bool = False,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if per_client_limit < 1 or global_limit < 1 or window_seconds <= 0 or max_clients < 1:
            raise ValueError("Invalid rate limiter configuration")
        self.per_client_limit = per_client_limit
        self.global_limit = global_limit
        self.window_seconds = float(window_seconds)
        self.max_clients = max_clients
        self.trust_forwarded_headers = trust_forwarded_headers
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._clients: OrderedDict[str, deque[float]] = OrderedDict()
        self._global: deque[float] = deque()

    def client_key(self, request: Request) -> str:
        """Identify client from socket address only unless forwarded headers explicitly trusted."""
        if self.trust_forwarded_headers:
            xff = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            if xff:
                return xff
        return request.client.host if request.client and request.client.host else "unknown"

    def _prune_deque(self, dq: deque[float], cutoff: float) -> None:
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def check(self, key: str) -> tuple[bool, int]:
        """Record an auth attempt and return (allowed, retry_after_seconds)."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            self._prune_deque(self._global, cutoff)
            if len(self._global) >= self.global_limit:
                retry = max(1, math.ceil((self._global[0] + self.window_seconds) - now))
                return False, retry

            dq = self._clients.get(key)
            if dq is not None:
                self._prune_deque(dq, cutoff)
                if not dq:
                    del self._clients[key]
                    dq = None
                else:
                    self._clients.move_to_end(key)

            if dq is not None and len(dq) >= self.per_client_limit:
                retry = max(1, math.ceil((dq[0] + self.window_seconds) - now))
                return False, retry

            if dq is None:
                # Bound memory by pruning oldest client buckets before inserting a new key.
                while len(self._clients) >= self.max_clients:
                    self._clients.popitem(last=False)
                dq = deque()
                self._clients[key] = dq

            dq.append(now)
            self._global.append(now)
            return True, 0

    def enforce(self, request: Request) -> None:
        allowed, retry_after = self.check(self.client_key(request))
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many authentication attempts",
                headers={"Retry-After": str(retry_after)},
            )

    def reset(self) -> None:
        with self._lock:
            self._clients.clear()
            self._global.clear()

    def tracked_client_count(self) -> int:
        with self._lock:
            return len(self._clients)
