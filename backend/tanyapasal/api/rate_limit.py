"""Rate limiter per IP (dengan hashing SHA-256 agar tidak menyimpan IP mentah)."""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import deque


class IpRateLimiter:
    """Sliding-window rate limiter sederhana per menit."""

    def __init__(self, max_requests_per_minute: int = 20) -> None:
        self._limit = max_requests_per_minute
        self._salt = secrets.token_hex(16)
        self._buckets: dict[str, deque[float]] = {}

    def _hash_ip(self, ip: str) -> str:
        return hashlib.sha256(f"{self._salt}:{ip}".encode()).hexdigest()

    def allow(self, client_ip: str, now: float | None = None) -> bool:
        """Mengembalikan True jika permintaan masih dalam kuota menit berjalan."""
        current = now if now is not None else time.monotonic()
        key = self._hash_ip(client_ip or "unknown")
        window = self._buckets.setdefault(key, deque())
        cutoff = current - 60.0
        while window and window[0] <= cutoff:
            window.popleft()
        if len(window) >= self._limit:
            return False
        window.append(current)
        return True
