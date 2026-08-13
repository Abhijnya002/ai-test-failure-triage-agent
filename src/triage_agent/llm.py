"""Model backends.

`ollama` is the default: a local model, no API key, no data leaving the machine.
`anthropic` is opt-in for when you want a frontier model's reasoning and have a
key. Both return a LangChain chat model, so the agent code is identical either way.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from .config import Settings, has_api_key

log = logging.getLogger(__name__)

PROVIDERS = ("ollama", "anthropic")


def build_llm(settings: Settings):
    """Construct the chat model for the configured provider."""
    if settings.provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.model,
            base_url=settings.ollama_base_url,
            temperature=0,  # triage should be reproducible, not creative
            num_ctx=settings.num_ctx,
        )

    if settings.provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        # Sampling parameters are deliberately unset — Claude Opus 5 rejects
        # temperature/top_p/top_k, and adaptive thinking is on by default there.
        return ChatAnthropic(
            model=settings.model,
            max_tokens=settings.max_tokens,
            timeout=300,
            max_retries=2,
        )

    raise ValueError(f"unknown provider {settings.provider!r}; expected one of {PROVIDERS}")


def _ollama_models(base_url: str, timeout: float = 3.0) -> list[str] | None:
    """Names of models the local Ollama server has pulled, or None if it's unreachable."""
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/tags", timeout=timeout) as response:
            payload = json.load(response)
    except (urllib.error.URLError, OSError, json.JSONDecodeError, TimeoutError):
        return None
    return [entry.get("name", "") for entry in payload.get("models", [])]


def check_provider(settings: Settings) -> tuple[bool, str]:
    """Return (usable, reason). Called before triage so a misconfiguration is
    reported once up front instead of once per failure."""
    if settings.provider == "anthropic":
        if has_api_key():
            return True, ""
        return False, "ANTHROPIC_API_KEY is not set"

    if settings.provider == "ollama":
        available = _ollama_models(settings.ollama_base_url)
        if available is None:
            return False, (
                f"no Ollama server at {settings.ollama_base_url} "
                "(start it with `ollama serve`)"
            )
        # Ollama resolves a bare name to its :latest tag; match either form.
        wanted = {settings.model, f"{settings.model}:latest", settings.model.removesuffix(":latest")}
        if not wanted & set(available):
            return False, (
                f"model {settings.model!r} is not pulled "
                f"(run `ollama pull {settings.model}`; available: {', '.join(available) or 'none'})"
            )
        return True, ""

    return False, f"unknown provider {settings.provider!r}"
