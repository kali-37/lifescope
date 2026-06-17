"""Tests for lifescope.credentials: parse_keys and KeyRing rotation/cooldown.

The KeyRing tests inject a controllable clock so cooldown maths is deterministic
and never depends on wall-clock or sleeps.
"""

from __future__ import annotations

import pytest

from lifescope.credentials import ApiKey, KeyRing, NoApiKeysError, parse_keys


class _FakeClock:
    """A manually-advanced monotonic clock for deterministic cooldown tests."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _ring(*values: str, cooldown: float = 60.0, clock: _FakeClock | None = None) -> KeyRing:
    keys = [ApiKey(value=v, label=f"k{i}") for i, v in enumerate(values)]
    return KeyRing(keys, cooldown_seconds=cooldown, clock=clock or _FakeClock())


# ── parse_keys: every documented format ──────────────────────────────────────
class TestParseKeys:
    def test_empty_string_returns_empty_list(self) -> None:
        assert parse_keys("") == []

    def test_whitespace_only_returns_empty_list(self) -> None:
        assert parse_keys("   \t \n ") == []

    def test_single_key_gets_auto_label(self) -> None:
        keys = parse_keys("sk-or-aaa")
        assert len(keys) == 1
        assert keys[0].value == "sk-or-aaa"
        assert keys[0].label == "key1"

    def test_plain_comma_list(self) -> None:
        keys = parse_keys("sk-a, sk-b , sk-c")
        assert [k.value for k in keys] == ["sk-a", "sk-b", "sk-c"]
        # auto labels are 1-indexed and sequential
        assert [k.label for k in keys] == ["key1", "key2", "key3"]

    def test_labelled_list(self) -> None:
        keys = parse_keys("sk-a|alpha, sk-b|beta")
        assert [(k.value, k.label) for k in keys] == [
            ("sk-a", "alpha"),
            ("sk-b", "beta"),
        ]

    def test_bracket_wrapper_is_stripped(self) -> None:
        keys = parse_keys("[sk-a|alpha, sk-b|beta]")
        assert [(k.value, k.label) for k in keys] == [
            ("sk-a", "alpha"),
            ("sk-b", "beta"),
        ]

    def test_mixed_labelled_and_bare_tokens(self) -> None:
        keys = parse_keys("sk-a|alpha, sk-b")
        assert keys[0].label == "alpha"
        # bare token's auto label reflects position in the kept list
        assert keys[1].value == "sk-b"
        assert keys[1].label == "key2"

    def test_duplicate_values_collapse_first_label_wins(self) -> None:
        keys = parse_keys("sk-a|first, sk-a|second, sk-b")
        assert len(keys) == 2
        assert keys[0].value == "sk-a"
        assert keys[0].label == "first"
        assert keys[1].value == "sk-b"

    def test_empty_and_whitespace_tokens_are_ignored(self) -> None:
        keys = parse_keys("sk-a, , ,  , sk-b,")
        assert [k.value for k in keys] == ["sk-a", "sk-b"]

    def test_empty_value_with_label_is_ignored(self) -> None:
        # "|onlylabel" has no value -> dropped
        keys = parse_keys("|onlylabel, sk-b|beta")
        assert [k.value for k in keys] == ["sk-b"]

    def test_label_whitespace_is_trimmed(self) -> None:
        keys = parse_keys("sk-a |  spaced  ")
        assert keys[0].value == "sk-a"
        assert keys[0].label == "spaced"

    def test_empty_label_after_pipe_falls_back_to_auto(self) -> None:
        keys = parse_keys("sk-a|")
        assert keys[0].label == "key1"


# ── ApiKey.masked ─────────────────────────────────────────────────────────────
class TestApiKeyMasked:
    def test_long_key_is_partially_shown(self) -> None:
        key = ApiKey(value="sk-or-v1-abcdefghijklmnopqrstuvwxyz", label="alpha")
        masked = key.masked()
        assert masked.startswith("sk-or-v1-abc")
        assert masked.endswith("(alpha)")
        assert "wxyz" in masked

    def test_short_key_is_fully_hidden(self) -> None:
        key = ApiKey(value="short", label="s")
        assert key.masked() == "… (s)"


# ── KeyRing construction ──────────────────────────────────────────────────────
class TestKeyRingConstruction:
    def test_empty_keys_raises(self) -> None:
        with pytest.raises(NoApiKeysError):
            KeyRing([])

    def test_from_env_empty_raises(self) -> None:
        with pytest.raises(NoApiKeysError):
            KeyRing.from_env("")

    def test_len_and_keys_property(self) -> None:
        ring = _ring("a", "b", "c")
        assert len(ring) == 3
        assert tuple(k.value for k in ring.keys) == ("a", "b", "c")


# ── KeyRing round-robin ───────────────────────────────────────────────────────
class TestRoundRobin:
    def test_acquire_cycles_in_order(self) -> None:
        ring = _ring("a", "b", "c")
        order = [ring.acquire().value for _ in range(6)]
        assert order == ["a", "b", "c", "a", "b", "c"]

    def test_single_key_always_returned(self) -> None:
        ring = _ring("only")
        assert [ring.acquire().value for _ in range(3)] == ["only", "only", "only"]


# ── KeyRing cooldown behaviour ────────────────────────────────────────────────
class TestCooldown:
    def test_report_failure_cools_and_skips_key(self) -> None:
        clock = _FakeClock()
        ring = _ring("a", "b", cooldown=60.0, clock=clock)

        # First acquire -> "a"; cool it.
        key_a = ring.acquire()
        assert key_a.value == "a"
        cooled = ring.report_failure(key_a, rate_limited=True)
        assert cooled == 60.0

        # Cursor advanced to "b"; "a" cooling means the next two acquires skip it.
        assert ring.acquire().value == "b"
        assert ring.acquire().value == "b"  # "a" still cooling -> "b" again

    def test_non_rate_limited_failure_does_not_cool(self) -> None:
        clock = _FakeClock()
        ring = _ring("a", "b", clock=clock)
        key = ring.acquire()
        cooled = ring.report_failure(key, rate_limited=False)
        assert cooled == 0.0
        assert ring.available_count() == 2

    def test_report_success_resets_cooldown_and_streak(self) -> None:
        clock = _FakeClock()
        ring = _ring("a", "b", clock=clock)
        key = ring.acquire()
        ring.report_failure(key, rate_limited=True)
        assert ring.available_count() == 1  # "a" cooling

        ring.report_success(key)
        assert ring.available_count() == 2  # cooldown cleared

        # Streak reset: a fresh single failure cools by the BASE amount again.
        cooled = ring.report_failure(key, rate_limited=True)
        assert cooled == 60.0

    def test_exponential_backoff_growth(self) -> None:
        ring = _ring("a", cooldown=60.0)
        key = ring.keys[0]
        # consecutive failures grow the backoff: 60, 120, 240, 480 ...
        assert ring.report_failure(key, rate_limited=True) == 60.0
        assert ring.report_failure(key, rate_limited=True) == 120.0
        assert ring.report_failure(key, rate_limited=True) == 240.0
        assert ring.report_failure(key, rate_limited=True) == 480.0

    def test_backoff_capped_at_max_cooldown(self) -> None:
        ring = KeyRing(
            [ApiKey(value="a", label="a")],
            cooldown_seconds=60.0,
            max_cooldown_seconds=300.0,
            clock=_FakeClock(),
        )
        key = ring.keys[0]
        cools = [ring.report_failure(key, rate_limited=True) for _ in range(8)]
        # 60, 120, 240, then capped at 300 thereafter
        assert cools[0] == 60.0
        assert cools[1] == 120.0
        assert cools[2] == 240.0
        assert all(c == 300.0 for c in cools[3:])

    def test_hard_cooldown_override(self) -> None:
        ring = _ring("a", "b", cooldown=60.0)
        key = ring.acquire()
        cooled = ring.report_failure(key, rate_limited=True, cooldown_seconds=3600.0)
        assert cooled == 3600.0

    def test_cooldown_override_applies_even_when_not_rate_limited(self) -> None:
        # An explicit override cools the key regardless of the rate_limited flag.
        ring = _ring("a", "b")
        key = ring.acquire()
        cooled = ring.report_failure(key, rate_limited=False, cooldown_seconds=999.0)
        assert cooled == 999.0
        assert ring.available_count() == 1


# ── all-keys-cooled selection ─────────────────────────────────────────────────
class TestAllCooled:
    def test_returns_soonest_ready_key_when_all_cooling(self) -> None:
        clock = _FakeClock()
        ring = _ring("a", "b", cooldown=60.0, clock=clock)

        # Cool "a" hard (3600s) and "b" softly (60s).
        ring.report_failure(ApiKey("a", "k0"), rate_limited=True, cooldown_seconds=3600.0)
        ring.report_failure(ApiKey("b", "k1"), rate_limited=True, cooldown_seconds=60.0)

        assert ring.available_count() == 0
        # Even though every key is cooling, acquire never blocks/raises and
        # returns the one that recovers soonest: "b".
        assert ring.acquire().value == "b"

    def test_seconds_until_ready_when_all_cooling(self) -> None:
        clock = _FakeClock()
        ring = _ring("a", "b", clock=clock)
        ring.report_failure(ApiKey("a", "k0"), rate_limited=True, cooldown_seconds=3600.0)
        ring.report_failure(ApiKey("b", "k1"), rate_limited=True, cooldown_seconds=90.0)
        # soonest recovery is "b" at +90s
        assert ring.seconds_until_ready() == pytest.approx(90.0)

    def test_seconds_until_ready_zero_when_one_available(self) -> None:
        ring = _ring("a", "b")
        assert ring.seconds_until_ready() == 0.0

    def test_cooldown_expires_after_clock_advances(self) -> None:
        clock = _FakeClock()
        ring = _ring("a", clock=clock)
        key = ring.keys[0]
        ring.report_failure(key, rate_limited=True)  # 60s
        assert ring.available_count() == 0
        clock.advance(59.0)
        assert ring.available_count() == 0
        clock.advance(1.0)  # now exactly at available_at -> ready (<=)
        assert ring.available_count() == 1
        assert ring.seconds_until_ready() == 0.0


# ── available_count ───────────────────────────────────────────────────────────
class TestAvailableCount:
    def test_starts_all_available(self) -> None:
        assert _ring("a", "b", "c").available_count() == 3

    def test_decrements_as_keys_cool(self) -> None:
        clock = _FakeClock()
        ring = _ring("a", "b", "c", clock=clock)
        ring.report_failure(ApiKey("a", "k0"), rate_limited=True)
        assert ring.available_count() == 2
        ring.report_failure(ApiKey("b", "k1"), rate_limited=True)
        assert ring.available_count() == 1


# ── stats ─────────────────────────────────────────────────────────────────────
class TestStats:
    def test_stats_track_successes_failures_and_cooling(self) -> None:
        clock = _FakeClock()
        ring = _ring("sk-or-v1-aaaaaaaaaaaaaaaa", clock=clock)
        key = ring.keys[0]
        ring.report_success(key)
        ring.report_failure(key, rate_limited=True)  # 60s cooldown
        stats = ring.stats()
        assert len(stats) == 1
        entry = stats[0]
        assert entry["successes"] == 1
        assert entry["failures"] == 1
        assert entry["cooling_down_for"] == pytest.approx(60.0)
        assert "(" in entry["key"]  # masked form includes the label
