"""Runtime configuration, read from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass

# Claude Opus 5. Override with TRIAGE_MODEL if you want a cheaper tier
# (e.g. claude-sonnet-5 or claude-haiku-4-5) for high-volume CI runs.
DEFAULT_MODEL = "claude-opus-5"


@dataclass(frozen=True)
class Settings:
    model: str = DEFAULT_MODEL
    max_tokens: int = 8000
    max_failures: int = 10
    max_agent_steps: int = 8
    repo_root: str = "."
    verbose: bool = False

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        base = cls(
            model=os.getenv("TRIAGE_MODEL", DEFAULT_MODEL),
            max_tokens=int(os.getenv("TRIAGE_MAX_TOKENS", "8000")),
            max_failures=int(os.getenv("TRIAGE_MAX_FAILURES", "10")),
            max_agent_steps=int(os.getenv("TRIAGE_MAX_STEPS", "8")),
            repo_root=os.getenv("TRIAGE_REPO_ROOT", "."),
            verbose=os.getenv("TRIAGE_VERBOSE", "").lower() in {"1", "true", "yes"},
        )
        return base if not overrides else Settings(**{**base.__dict__, **overrides})


def has_api_key() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))
