"""Token Bucket Rate Limiter and Exponential Backoff with Jitter for polite VLE crawling."""

from __future__ import annotations

import asyncio
import random
import threading
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class AuthLockoutProtectionError(RuntimeError):
    """Nem ra khi gap 401/403 lien tiep de tranh he thong VLE khoa tai khoan sinh vien."""


class TokenBucketRateLimiter:
    """Bo gioi han toc do Token Bucket (mac dinh <= 2 req/s, burst 4) cho moi phien quet."""

    def __init__(
        self,
        rate_per_second: float = 2.0,
        burst: int = 4,
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if rate_per_second <= 0:
            raise ValueError("rate_per_second phai lon hon 0.")
        if burst < 1:
            raise ValueError("burst phai >= 1.")
        self.rate = float(rate_per_second)
        self.capacity = float(burst)
        self._tokens = float(burst)
        self._clock = clock or time.monotonic
        self._last_refill = self._clock()
        self._sync_lock = threading.Lock()
        self._async_lock = asyncio.Lock()

    def _refill_locked(self) -> None:
        now = self._clock()
        elapsed = max(0.0, now - self._last_refill)
        if elapsed > 0:
            self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
            self._last_refill = now

    def _consume_or_wait_time(self, tokens: float = 1.0) -> float:
        self._refill_locked()
        if self._tokens >= tokens:
            self._tokens -= tokens
            return 0.0
        deficit = tokens - self._tokens
        return deficit / self.rate

    def acquire_sync(self, tokens: float = 1.0) -> float:
        """Cho dong bo den khi du token; tra ve tong thoi gian da cho (giay)."""
        total_waited = 0.0
        while True:
            with self._sync_lock:
                wait_for = self._consume_or_wait_time(tokens)
            if wait_for <= 0:
                return total_waited
            time.sleep(wait_for)
            total_waited += wait_for

    async def acquire_async(self, tokens: float = 1.0) -> float:
        """Cho bat dong bo den khi du token; tra ve tong thoi gian da cho (giay)."""
        total_waited = 0.0
        while True:
            async with self._async_lock:
                wait_for = self._consume_or_wait_time(tokens)
            if wait_for <= 0:
                return total_waited
            await asyncio.sleep(wait_for)
            total_waited += wait_for


def compute_backoff_delay(
    attempt: int,
    *,
    base_seconds: float = 1.0,
    max_seconds: float = 30.0,
    jitter_max: float = 0.5,
    rng: random.Random | None = None,
) -> float:
    """t_wait(k) = min(t_max, t_0 * 2^k) + Uniform(0, jitter_max)."""
    if attempt < 0:
        raise ValueError("attempt phai >= 0.")
    exp_delay = min(max_seconds, base_seconds * (2**attempt))
    rand_fn = rng.uniform if rng is not None else random.uniform
    jitter = rand_fn(0.0, max(0.0, jitter_max)) if jitter_max > 0 else 0.0
    return exp_delay + jitter


async def execute_with_backoff(
    action: Callable[[], Awaitable[T]],
    *,
    is_retryable_status: Callable[[T], bool],
    is_auth_error_status: Callable[[T], bool] | None = None,
    max_retries: int = 3,
    base_seconds: float = 1.0,
    max_seconds: float = 30.0,
    jitter_max: float = 0.5,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Thuc thi request bat dong bo voi Exponential Backoff + Jitter va bao ve 401/403."""
    last_result: T | None = None
    for attempt in range(max_retries + 1):
        result = await action()
        last_result = result
        if is_auth_error_status and is_auth_error_status(result):
            raise AuthLockoutProtectionError(
                "Dung quet ngay lap tuc vi VLE tra ve loi xac thuc 401/403."
            )
        if not is_retryable_status(result) or attempt == max_retries:
            return result
        delay = compute_backoff_delay(
            attempt,
            base_seconds=base_seconds,
            max_seconds=max_seconds,
            jitter_max=jitter_max,
        )
        await sleep_fn(delay)
    assert last_result is not None
    return last_result
