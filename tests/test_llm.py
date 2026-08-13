"""Provider selection and availability checks. No model is ever called here."""

import pytest

from triage_agent.config import DEFAULT_MODELS, Settings
from triage_agent.llm import build_llm, check_provider
from triage_agent.models import Verdict


def test_default_provider_is_keyless():
    settings = Settings()
    assert settings.provider == "ollama"
    assert settings.model == DEFAULT_MODELS["ollama"]


def test_switching_provider_reresolves_the_model():
    settings = Settings.from_env(provider="anthropic")
    assert settings.model == DEFAULT_MODELS["anthropic"]


def test_explicit_model_survives_a_provider_switch():
    settings = Settings.from_env(provider="ollama", model="qwen2.5-coder:7b")
    assert settings.model == "qwen2.5-coder:7b"


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError, match="unknown provider"):
        build_llm(Settings(provider="gpt-in-a-box"))
    usable, reason = check_provider(Settings(provider="gpt-in-a-box"))
    assert not usable and "unknown provider" in reason


def test_unreachable_ollama_is_reported_not_raised():
    # Port 1 is reserved and never listening, so this exercises the failure path.
    usable, reason = check_provider(Settings(ollama_base_url="http://localhost:1"))
    assert not usable
    assert "no Ollama server" in reason


def test_anthropic_without_a_key_is_reported(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    usable, reason = check_provider(Settings(provider="anthropic"))
    assert not usable
    assert "ANTHROPIC_API_KEY" in reason


@pytest.mark.parametrize(
    ("given", "expected"),
    [(0.85, 0.85), (85, 0.85), (100, 1.0), (1, 1.0), (0, 0.0)],
)
def test_confidence_accepts_percentages(given, expected):
    # Small local models answer `85` where the schema asks for `0.85`.
    verdict = Verdict(
        test_id="t::a",
        category="unknown",
        confidence=given,
        root_cause="x",
        suggested_fix="y",
    )
    assert verdict.confidence == pytest.approx(expected)
