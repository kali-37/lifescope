"""OpenRouter vision client with key rotation and model fallback.

:class:`OpenRouterVisionClient.analyze` is the single entry point. For one frame
it walks the configured model list (primary first, then free fallbacks) and, for
each model, rotates through the :class:`~lifescope.credentials.KeyRing` so every
key gets a turn. HTTP status codes drive the ring's cooldowns:

    429 (rate limit)   -> exponential cooldown, try next key
    402 (out of quota) -> long cooldown,        try next key
    401/403 (bad key)  -> long cooldown,        try next key
    400/404 (model)    -> no key penalty,        try next model
    5xx / network      -> short cooldown,        try next key

The method never raises: if every model/key combination is exhausted it returns
an ``Analysis`` flagged with ``parse_error=True`` so the daemon records the gap
and keeps running.
"""

from __future__ import annotations

import json
import re

import requests

from lifescope.config import Settings
from lifescope.credentials import ApiKey, KeyRing
from lifescope.logging_setup import get_logger
from lifescope.models import Analysis
from lifescope.prompt import MASTER_PROMPT

log = get_logger("vision")

# A 402/401/403 means the key itself is unusable for a while — cool it hard.
_HARD_COOLDOWN_SECONDS = 3600.0
_FENCE_RE = re.compile(r"^```(?:json)?|```$", re.MULTILINE)


class OpenRouterVisionClient:
    """Sends frames to OpenRouter and returns structured :class:`Analysis`."""

    def __init__(
        self,
        settings: Settings,
        keyring: KeyRing,
        *,
        session: requests.Session | None = None,
    ) -> None:
        self._settings = settings
        self._ring = keyring
        self._http = session or requests.Session()

    # ── Public API ────────────────────────────────────────────────────────────
    def analyze(self, image_b64: str) -> Analysis:
        """Analyse a single base64 JPEG frame; always returns an Analysis."""
        last_raw: str | None = None

        for model in self._settings.vision_models:
            # Give every key a chance for this model before falling back.
            for _ in range(max(1, len(self._ring))):
                key = self._ring.acquire()
                outcome = self._attempt(model, key, image_b64)

                if outcome.ok:
                    self._ring.report_success(key)
                    parsed = _extract_json(outcome.text or "")
                    if parsed is not None:
                        return Analysis.from_api(parsed, raw=outcome.text)
                    log.warning("Model %s returned unparseable JSON; trying fallback.", model)
                    last_raw = outcome.text
                    break  # parsing is the model's fault, not the key's

                if outcome.key_penalty == "hard":
                    cooled = self._ring.report_failure(
                        key, rate_limited=True, cooldown_seconds=_HARD_COOLDOWN_SECONDS
                    )
                    log.warning(
                        "Key %s -> %s; cooling %.0fs (%s).",
                        key.masked(), outcome.reason, cooled, model,
                    )
                    continue
                if outcome.key_penalty == "soft":
                    cooled = self._ring.report_failure(key, rate_limited=True)
                    log.info(
                        "Key %s rate-limited/transient; cooling %.0fs (%s).",
                        key.masked(), cooled, model,
                    )
                    continue

                # model-level failure (400/404): not the key's fault.
                self._ring.report_failure(key, rate_limited=False)
                log.warning("Model %s unavailable (%s); trying fallback.", model, outcome.reason)
                break

        log.error("All models/keys exhausted for this frame; recording parse_error.")
        return Analysis.parse_failure(last_raw)

    # ── One HTTP attempt ──────────────────────────────────────────────────────
    def _attempt(self, model: str, key: ApiKey, image_b64: str) -> _Attempt:
        headers = {
            "Authorization": f"Bearer {key.value}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://lifescope.local",
            "X-Title": "LifeScope Productivity Tracker",
        }
        payload = {
            "model": model,
            "max_tokens": self._settings.max_tokens,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                        },
                        {"type": "text", "text": MASTER_PROMPT},
                    ],
                }
            ],
        }
        try:
            resp = self._http.post(
                self._settings.base_url,
                headers=headers,
                json=payload,
                timeout=self._settings.api_timeout_seconds,
            )
        except requests.RequestException as exc:
            return _Attempt(ok=False, key_penalty="soft", reason=f"network: {exc}")

        if resp.status_code == 200:
            try:
                text = resp.json()["choices"][0]["message"]["content"]
            except (KeyError, IndexError, ValueError) as exc:
                return _Attempt(ok=False, key_penalty=None, reason=f"bad envelope: {exc}")
            return _Attempt(ok=True, text=text)

        return _classify(resp.status_code)


# ── Attempt result + status classification ────────────────────────────────────
class _Attempt:
    __slots__ = ("ok", "text", "key_penalty", "reason")

    def __init__(
        self,
        *,
        ok: bool,
        text: str | None = None,
        key_penalty: str | None = None,
        reason: str = "",
    ) -> None:
        self.ok = ok
        self.text = text
        self.key_penalty = key_penalty  # "hard" | "soft" | None
        self.reason = reason


def _classify(status: int) -> _Attempt:
    """Map a non-200 HTTP status to a failed :class:`_Attempt` with a key penalty."""
    if status == 429:
        return _Attempt(ok=False, key_penalty="soft", reason="429 rate limited")
    if status == 402:
        return _Attempt(ok=False, key_penalty="hard", reason="402 out of credit")
    if status in (401, 403):
        return _Attempt(ok=False, key_penalty="hard", reason=f"{status} unauthorized key")
    if status in (400, 404):
        return _Attempt(ok=False, key_penalty=None, reason=f"{status} model error")
    if 500 <= status < 600:
        return _Attempt(ok=False, key_penalty="soft", reason=f"{status} server error")
    return _Attempt(ok=False, key_penalty="soft", reason=f"{status} unexpected")


def _extract_json(text: str) -> dict | None:
    """Pull a JSON object out of a model response, tolerating fences/preamble."""
    if not text:
        return None
    cleaned = _FENCE_RE.sub("", text).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    # Fall back to the first {...} block.
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError:
            return None
    return None
