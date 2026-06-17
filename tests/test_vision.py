"""Tests for lifescope.vision: rotation, model fallback, cooldowns, _extract_json.

A MagicMock ``requests.Session`` is injected so no real HTTP happens. Each test
queues a sequence of fake responses (and/or exceptions) and asserts the client's
behaviour: which keys/models were tried, what cooldowns were applied, and that
the method never raises.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import requests

from lifescope.credentials import ApiKey, KeyRing
from lifescope.vision import OpenRouterVisionClient, _extract_json

# A valid analysis JSON body the model would return on success.
_GOOD_JSON = (
    '{"activity": "Writing code", "category": "deep_work", '
    '"dopamine_level": "low", "focus_score": 88, "app_name": "VSCode", '
    '"details": "Editing a module", "discipline_alert": false, '
    '"tags": ["python"]}'
)


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now


def _resp(status: int, *, content: str | None = None) -> MagicMock:
    """Build a fake requests.Response."""
    r = MagicMock(name=f"resp{status}")
    r.status_code = status
    if status == 200:
        r.json.return_value = {"choices": [{"message": {"content": content or _GOOD_JSON}}]}
    return r


class _StubSettings:
    """Minimal settings duck-type the vision client reads from."""

    def __init__(self, models: tuple[str, ...]) -> None:
        self.vision_models = models
        self.base_url = "https://openrouter.test/api"
        self.api_timeout_seconds = 30
        self.max_tokens = 400


def _client(
    *,
    keys: list[str],
    models: tuple[str, ...] = ("model-a", "model-b"),
    clock: _FakeClock | None = None,
    cooldown: float = 60.0,
) -> tuple[OpenRouterVisionClient, KeyRing, MagicMock]:
    ring = KeyRing(
        [ApiKey(value=v, label=f"k{i}") for i, v in enumerate(keys)],
        cooldown_seconds=cooldown,
        clock=clock or _FakeClock(),
    )
    session = MagicMock(spec=requests.Session)
    client = OpenRouterVisionClient(_StubSettings(models), ring, session=session)
    return client, ring, session


# ── rotation across rate-limited keys ─────────────────────────────────────────
class TestRotation:
    def test_rotates_past_429_keys_then_succeeds(self) -> None:
        client, ring, session = _client(keys=["ka", "kb", "kc"])
        # First key 429s, second key 429s, third succeeds.
        session.post.side_effect = [_resp(429), _resp(429), _resp(200)]

        analysis = client.analyze("imgdata")

        assert analysis.parse_error is False
        assert analysis.activity == "Writing code"
        assert session.post.call_count == 3
        # The two 429'd keys are now cooling; only the successful one is available.
        assert ring.available_count() == 1

    def test_success_clears_cooldown_for_winning_key(self) -> None:
        clock = _FakeClock()
        client, ring, session = _client(keys=["ka", "kb"], clock=clock)
        session.post.side_effect = [_resp(429), _resp(200)]
        client.analyze("img")
        # "kb" succeeded -> available. "ka" cooling. exactly one available.
        assert ring.available_count() == 1


# ── 402 hard cooldown ─────────────────────────────────────────────────────────
class TestHardCooldown:
    def test_402_applies_long_hard_cooldown(self) -> None:
        clock = _FakeClock()
        # cooldown base is small so we can prove the hard cooldown is the long one.
        client, ring, session = _client(keys=["ka", "kb"], clock=clock, cooldown=60.0)
        session.post.side_effect = [_resp(402), _resp(200)]

        analysis = client.analyze("img")
        assert analysis.parse_error is False

        # The 402'd key "ka" got the 1-hour hard cooldown, not the 60s soft one.
        stats = {s["label"]: s for s in ring.stats()}
        assert stats["k0"]["cooling_down_for"] == pytest.approx(3600.0)

    def test_401_and_403_also_hard_cool(self) -> None:
        for status in (401, 403):
            clock = _FakeClock()
            client, ring, session = _client(keys=["ka", "kb"], clock=clock)
            session.post.side_effect = [_resp(status), _resp(200)]
            client.analyze("img")
            stats = {s["label"]: s for s in ring.stats()}
            assert stats["k0"]["cooling_down_for"] == pytest.approx(3600.0), status


# ── 404 model fallback ────────────────────────────────────────────────────────
class TestModelFallback:
    def test_404_falls_back_to_next_model_without_cooling_key(self) -> None:
        clock = _FakeClock()
        client, ring, session = _client(
            keys=["ka"], models=("model-a", "model-b"), clock=clock
        )
        # model-a returns 404 (model error) -> break to next model; model-b ok.
        session.post.side_effect = [_resp(404), _resp(200)]

        analysis = client.analyze("img")

        assert analysis.parse_error is False
        # Two requests: one per model.
        assert session.post.call_count == 2
        # The model error is NOT the key's fault -> key not cooled.
        assert ring.available_count() == 1
        # second call used the fallback model
        models_used = [call.kwargs["json"]["model"] for call in session.post.call_args_list]
        assert models_used == ["model-a", "model-b"]

    def test_400_also_triggers_model_fallback(self) -> None:
        client, ring, session = _client(keys=["ka"], models=("model-a", "model-b"))
        session.post.side_effect = [_resp(400), _resp(200)]
        analysis = client.analyze("img")
        assert analysis.parse_error is False
        assert session.post.call_count == 2
        assert ring.available_count() == 1


# ── total exhaustion -> parse_failure, never raises ───────────────────────────
class TestExhaustion:
    def test_all_models_and_keys_fail_returns_parse_failure(self) -> None:
        client, ring, session = _client(
            keys=["ka", "kb"], models=("model-a", "model-b")
        )
        # Every attempt 429s. 2 models * 2 keys = 4 attempts.
        session.post.side_effect = [_resp(429)] * 4

        analysis = client.analyze("img")

        assert analysis.parse_error is True
        assert analysis.activity == "unparseable response"
        assert session.post.call_count == 4

    def test_network_exception_never_raises(self) -> None:
        client, ring, session = _client(keys=["ka"], models=("model-a",))
        session.post.side_effect = requests.ConnectionError("boom")
        analysis = client.analyze("img")  # must not raise
        assert analysis.parse_error is True

    def test_unparseable_success_body_falls_through_to_parse_failure(self) -> None:
        # 200 OK but the content is not JSON -> model's fault, try next model;
        # with a single model this ends in parse_failure.
        client, ring, session = _client(keys=["ka"], models=("model-a",))
        session.post.side_effect = [_resp(200, content="totally not json")]
        analysis = client.analyze("img")
        assert analysis.parse_error is True
        # raw response is preserved for debugging.
        assert analysis.raw_response == "totally not json"

    def test_bad_envelope_is_model_fault_not_key(self) -> None:
        # 200 but missing choices -> bad envelope (key_penalty=None) -> next model.
        client, ring, session = _client(keys=["ka"], models=("model-a", "model-b"))
        bad = MagicMock()
        bad.status_code = 200
        bad.json.return_value = {"unexpected": "shape"}
        session.post.side_effect = [bad, _resp(200)]
        analysis = client.analyze("img")
        assert analysis.parse_error is False
        assert ring.available_count() == 1  # key not penalised


# ── 5xx soft cooldown ─────────────────────────────────────────────────────────
class TestServerError:
    def test_500_soft_cools_and_rotates(self) -> None:
        clock = _FakeClock()
        client, ring, session = _client(keys=["ka", "kb"], clock=clock, cooldown=60.0)
        session.post.side_effect = [_resp(500), _resp(200)]
        analysis = client.analyze("img")
        assert analysis.parse_error is False
        # soft cooldown == base (60s), not the hard 3600s.
        stats = {s["label"]: s for s in ring.stats()}
        assert stats["k0"]["cooling_down_for"] == pytest.approx(60.0)


# ── _extract_json ─────────────────────────────────────────────────────────────
class TestExtractJson:
    def test_plain_json(self) -> None:
        assert _extract_json('{"a": 1}') == {"a": 1}

    def test_fenced_json_block(self) -> None:
        text = '```json\n{"a": 1, "b": 2}\n```'
        assert _extract_json(text) == {"a": 1, "b": 2}

    def test_bare_fence_without_lang(self) -> None:
        text = '```\n{"a": 1}\n```'
        assert _extract_json(text) == {"a": 1}

    def test_preamble_then_json(self) -> None:
        text = 'Here is your analysis:\n{"a": 1, "b": [2, 3]}'
        assert _extract_json(text) == {"a": 1, "b": [2, 3]}

    def test_json_with_trailing_prose(self) -> None:
        text = '{"a": 1} \n\nHope that helps!'
        assert _extract_json(text) == {"a": 1}

    def test_nested_object_uses_outermost_braces(self) -> None:
        text = 'noise {"a": {"b": 1}} more noise'
        assert _extract_json(text) == {"a": {"b": 1}}

    def test_empty_string_returns_none(self) -> None:
        assert _extract_json("") is None

    def test_pure_garbage_returns_none(self) -> None:
        assert _extract_json("absolutely no json here") is None

    def test_malformed_braces_return_none(self) -> None:
        assert _extract_json("{not: valid, json") is None

    def test_only_opening_brace_returns_none(self) -> None:
        assert _extract_json("prefix { incomplete") is None


# ── integration: the parsed payload is coerced via Analysis.from_api ──────────
class TestParsedAnalysisCoercion:
    def test_success_coerces_payload_fields(self) -> None:
        client, ring, session = _client(keys=["ka"], models=("model-a",))
        # focus over 100 and bad category must be coerced by from_api.
        body = '{"category": "bogus", "focus_score": 250, "dopamine_level": "x"}'
        session.post.side_effect = [_resp(200, content=body)]
        analysis = client.analyze("img")
        assert analysis.parse_error is False
        assert analysis.focus_score == 100
        assert analysis.category.value == "break"
        assert analysis.dopamine_level.value == "medium"
