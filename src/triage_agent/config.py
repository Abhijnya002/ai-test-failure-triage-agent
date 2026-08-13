"""Runtime configuration, read from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass

# Default provider is the keyless one: a local model through Ollama.
DEFAULT_PROVIDER = "ollama"

DEFAULT_MODELS = {
    # llama3.1:8b supports tool calling and is the best Llama tested here.
    # llama3.2 (3B) is ~10x faster but frequently answers "unknown";
    # qwen2.5-coder:7b was both faster and more accurate in local benchmarks.
    # See the model comparison in the README, and override with TRIAGE_MODEL.
    "ollama": "llama3.1:8b",
    "anthropic": "claude-opus-5",
}


@dataclass(frozen=True)
class Settings:
    provider: str = DEFAULT_PROVIDER
    model: str = ""  # resolved from DEFAULT_MODELS when left empty
    ollama_base_url: str = "http://localhost:11434"
    num_ctx: int = 8192  # Ollama context window; tracebacks plus source need room
    max_tokens: int = 8000  # Anthropic output cap
    max_failures: int = 10
    max_agent_steps: int = 8
    repo_root: str = "."
    verbose: bool = False

    def __post_init__(self):
        if not self.model:
            # frozen dataclass, so assign through object to fill the default in
            object.__setattr__(self, "model", DEFAULT_MODELS.get(self.provider, ""))

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        provider = overrides.get("provider") or os.getenv("TRIAGE_PROVIDER", DEFAULT_PROVIDER)
        base = cls(
            provider=provider,
            model=os.getenv("TRIAGE_MODEL", ""),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            num_ctx=int(os.getenv("TRIAGE_NUM_CTX", "8192")),
            max_tokens=int(os.getenv("TRIAGE_MAX_TOKENS", "8000")),
            max_failures=int(os.getenv("TRIAGE_MAX_FAILURES", "10")),
            max_agent_steps=int(os.getenv("TRIAGE_MAX_STEPS", "8")),
            repo_root=os.getenv("TRIAGE_REPO_ROOT", "."),
            verbose=os.getenv("TRIAGE_VERBOSE", "").lower() in {"1", "true", "yes"},
        )
        if not overrides:
            return base
        merged = {**base.__dict__, **{k: v for k, v in overrides.items() if v is not None}}
        # A provider switch with no explicit model must re-resolve the default.
        if overrides.get("provider") and not overrides.get("model"):
            merged["model"] = ""
        return Settings(**merged)


def has_api_key() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))
