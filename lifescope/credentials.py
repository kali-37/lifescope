"""API-key rotation for OpenRouter requests.

LifeScope is designed to be fed several *free-tier* OpenRouter keys. Each key has
its own quota and rate limit, so rotating across a ring of keys both multiplies
the usable free quota and lets the daemon ride through a single key getting rate
limited (HTTP 429) or running out of credit (HTTP 402).

The public surface is small and deliberately decoupled from HTTP:

    ring = KeyRing.from_env(settings.openrouter_keys_raw, cooldown_seconds=60)
    key = ring.acquire()                 # round-robin, skips cooling-down keys
    ...                                  # make the request with key.value
    ring.report_success(key)             # or:
    ring.report_failure(key, rate_limited=True)   # cools the key down

`acquire()` never raises once the ring is non-empty: if every key is cooling
down it returns the one that will recover soonest (and `seconds_until_ready()`
tells the caller how long that is), so the daemon degrades gracefully instead of
crashing.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

__all__ = ["ApiKey", "KeyRing", "NoApiKeysError", "parse_keys"]


class NoApiKeysError(RuntimeError):
    """Raised when no usable OpenRouter API keys are configured."""


@dataclass(frozen=True, slots=True)
class ApiKey:
    """A single OpenRouter key plus a human-friendly label for logs."""

    value: str
    label: str

    def masked(self) -> str:
        """A redacted form safe to print: ``sk-or-v1-abcd…wxyz (label)``."""
        v = self.value
        shown = f"{v[:12]}…{v[-4:]}" if len(v) > 20 else "…"
        return f"{shown} ({self.label})"


def parse_keys(raw: str) -> list[ApiKey]:
    """Parse the ``OPENROUTER_KEYS`` env value into a list of :class:`ApiKey`.

    Accepts, in order of preference:

    * Labelled list:  ``[sk-or-...|label_a, sk-or-...|label_b]``
    * Plain list:     ``sk-or-...,sk-or-...``
    * Single key:     ``sk-or-...``

    Surrounding brackets and whitespace are tolerated. Duplicate key values are
    collapsed (first label wins). Empty tokens are ignored.
    """
    if not raw:
        return []

    text = raw.strip()
    # Tolerate an optional surrounding [...] wrapper.
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]

    keys: list[ApiKey] = []
    seen: set[str] = set()
    for _i, token in enumerate(text.split(",")):
        token = token.strip()
        if not token:
            continue
        # "key|label" -> (key, label); a bare key gets an auto label.
        value, sep, label = token.partition("|")
        value = value.strip()
        label = label.strip() if sep else ""
        if not value:
            continue
        if value in seen:
            continue
        seen.add(value)
        keys.append(ApiKey(value=value, label=label or f"key{len(keys) + 1}"))
    return keys


@dataclass(slots=True)
class _KeyState:
    """Mutable per-key rotation bookkeeping (held inside the ring's lock)."""

    available_at: float = 0.0  # monotonic time the key may next be used
    consecutive_failures: int = 0
    successes: int = 0
    failures: int = 0


class KeyRing:
    """Thread-safe, cooldown-aware round-robin over a set of API keys."""

    def __init__(
        self,
        keys: list[ApiKey],
        *,
        cooldown_seconds: float = 60.0,
        max_cooldown_seconds: float = 3600.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not keys:
            raise NoApiKeysError(
                "No OpenRouter API keys configured. Set OPENROUTER_KEYS in your .env "
                "(see .env.example)."
            )
        self._keys: list[ApiKey] = list(keys)
        self._cooldown_base = float(cooldown_seconds)
        self._max_cooldown = float(max_cooldown_seconds)
        self._clock = clock
        self._lock = threading.Lock()
        self._cursor = 0
        self._state: dict[str, _KeyState] = defaultdict(_KeyState)

    # ── Construction ──────────────────────────────────────────────────────────
    @classmethod
    def from_env(
        cls,
        raw: str,
        *,
        cooldown_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> KeyRing:
        """Build a ring from the raw ``OPENROUTER_KEYS`` string."""
        return cls(parse_keys(raw), cooldown_seconds=cooldown_seconds, clock=clock)

    # ── Introspection ─────────────────────────────────────────────────────────
    def __len__(self) -> int:
        return len(self._keys)

    @property
    def keys(self) -> tuple[ApiKey, ...]:
        return tuple(self._keys)

    def available_count(self) -> int:
        """How many keys are usable right now (not cooling down)."""
        with self._lock:
            now = self._clock()
            return sum(1 for k in self._keys if self._state[k.value].available_at <= now)

    def seconds_until_ready(self) -> float:
        """Seconds until at least one key becomes usable (0 if one already is)."""
        with self._lock:
            now = self._clock()
            waits = [self._state[k.value].available_at - now for k in self._keys]
            ready = [w for w in waits if w <= 0]
            if ready:
                return 0.0
            return max(0.0, min(waits))

    # ── Rotation ──────────────────────────────────────────────────────────────
    def acquire(self) -> ApiKey:
        """Return the next key to use.

        Scans round-robin from the current cursor for a key that is not cooling
        down. If every key is cooling down, returns the one that recovers soonest
        (callers may consult :meth:`seconds_until_ready`). The cursor always
        advances so consecutive calls spread load across the ring.
        """
        with self._lock:
            now = self._clock()
            n = len(self._keys)
            chosen: int | None = None
            soonest_idx = self._cursor
            soonest_at = float("inf")

            for offset in range(n):
                idx = (self._cursor + offset) % n
                avail = self._state[self._keys[idx].value].available_at
                if avail <= now:
                    chosen = idx
                    break
                if avail < soonest_at:
                    soonest_at = avail
                    soonest_idx = idx

            if chosen is None:
                chosen = soonest_idx

            self._cursor = (chosen + 1) % n
            return self._keys[chosen]

    # ── Feedback ──────────────────────────────────────────────────────────────
    def report_success(self, key: ApiKey) -> None:
        """Mark a successful call: clears any cooldown / failure streak."""
        with self._lock:
            st = self._state[key.value]
            st.successes += 1
            st.consecutive_failures = 0
            st.available_at = 0.0

    def report_failure(
        self,
        key: ApiKey,
        *,
        rate_limited: bool = True,
        cooldown_seconds: float | None = None,
    ) -> float:
        """Mark a failed call and cool the key down.

        ``rate_limited=True`` (429/402/5xx) applies an exponential backoff based
        on the key's consecutive-failure streak. A non-rate-limited failure (e.g.
        a bad-request) does **not** cool the key down — that error is not the
        key's fault. ``cooldown_seconds`` overrides the computed backoff (used for
        hard quota exhaustion). Returns the cooldown applied, in seconds.
        """
        with self._lock:
            st = self._state[key.value]
            st.failures += 1
            st.consecutive_failures += 1
            if not rate_limited and cooldown_seconds is None:
                return 0.0
            if cooldown_seconds is None:
                backoff = self._cooldown_base * (2 ** (st.consecutive_failures - 1))
                cooldown_seconds = min(backoff, self._max_cooldown)
            st.available_at = self._clock() + cooldown_seconds
            return cooldown_seconds

    # ── Stats (for logging / overview) ────────────────────────────────────────
    def stats(self) -> list[dict[str, object]]:
        """A snapshot of per-key usage, safe to log (keys are masked)."""
        with self._lock:
            now = self._clock()
            out: list[dict[str, object]] = []
            for k in self._keys:
                st = self._state[k.value]
                cooling = max(0.0, st.available_at - now)
                out.append(
                    {
                        "key": k.masked(),
                        "label": k.label,
                        "successes": st.successes,
                        "failures": st.failures,
                        "cooling_down_for": round(cooling, 1),
                    }
                )
            return out
