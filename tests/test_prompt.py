"""Guardrails for the master vision prompt.

The prompt is the single lever steering how the model classifies a screen, so a
few intents are pinned here: they were added in response to real misjudgements
(AI assistants scored as "mixed", and a fabricated "comparing" narrative across
two unrelated windows). These assertions are deliberately loose — they check the
guidance is present, not its exact wording — so the prompt can still be tuned.
"""

from __future__ import annotations

from lifescope.prompt import MASTER_PROMPT


def test_prompt_requests_strict_json() -> None:
    assert "valid JSON" in MASTER_PROMPT
    assert '"focus_score"' in MASTER_PROMPT


def test_prompt_forbids_fabricated_comparisons() -> None:
    # Two windows open at once must not be reported as "comparing" them.
    lowered = MASTER_PROMPT.lower()
    assert "primary activity" in lowered
    assert "comparing" in lowered  # mentioned as a thing NOT to invent
    assert "foreground" in lowered


def test_prompt_treats_ai_assistants_as_productive() -> None:
    for tool in ("ChatGPT", "Claude", "Copilot"):
        assert tool in MASTER_PROMPT
    assert "AI ASSISTANTS ARE PRODUCTIVE TOOLS" in MASTER_PROMPT


def test_prompt_flags_adult_sites_as_distraction() -> None:
    lowered = MASTER_PROMPT.lower()
    assert "adult/porn sites" in lowered
