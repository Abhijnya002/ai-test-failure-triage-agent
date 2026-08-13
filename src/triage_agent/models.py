"""Data models shared between the parsers, the agent, and the reporter."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class Category(str, Enum):
    """Buckets a triaged failure can land in."""

    PRODUCT_BUG = "product_bug"
    TEST_BUG = "test_bug"
    FLAKY_TIMING = "flaky_timing"
    ENVIRONMENT_CONFIG = "environment_config"
    DEPENDENCY = "dependency"
    DATA_FIXTURE = "data_fixture"
    INFRASTRUCTURE = "infrastructure"
    UNKNOWN = "unknown"


class TestFailure(BaseModel):
    """One failing test, as extracted from a log or report file."""

    __test__ = False  # it's a model, not a pytest test class

    test_id: str = Field(description="Fully qualified test name, e.g. tests/test_cart.py::test_total")
    file: Optional[str] = Field(default=None, description="Source file the failure points at")
    line: Optional[int] = Field(default=None, description="Line number inside `file`")
    exception_type: Optional[str] = Field(default=None, description="e.g. AssertionError, TimeoutError")
    message: str = Field(default="", description="Short failure message")
    traceback: str = Field(default="", description="Raw traceback / stderr chunk for this test")

    def location(self) -> str:
        if self.file and self.line:
            return f"{self.file}:{self.line}"
        return self.file or "unknown"


class Verdict(BaseModel):
    """The agent's structured conclusion for a single failure."""

    test_id: str
    category: Category = Field(description="Best-fit category for the root cause")
    confidence: float = Field(
        ge=0.0, le=1.0, description="Confidence in the root cause, as a decimal between 0 and 1"
    )
    root_cause: str = Field(description="One or two sentences naming the actual cause")
    evidence: list[str] = Field(
        default_factory=list,
        description="Concrete observations backing the root cause (file:line, log lines, tool output)",
    )
    suggested_fix: str = Field(description="The next concrete action an engineer should take")
    owner_hint: Optional[str] = Field(
        default=None, description="Module or area that likely owns the fix, if inferable"
    )

    @field_validator("confidence", mode="before")
    @classmethod
    def _normalize_confidence(cls, value):
        """Accept a percentage where a fraction was asked for.

        Smaller local models frequently answer `85` or `100` instead of `0.85`.
        Rescaling beats rejecting an otherwise-correct verdict on a unit slip.
        """
        if isinstance(value, (int, float)) and value > 1:
            return min(float(value) / 100.0, 1.0)
        return value


class TriageReport(BaseModel):
    """Everything produced by one run."""

    source: str
    parser: str
    failures_found: int
    verdicts: list[Verdict] = Field(default_factory=list)
    model: str = ""
    elapsed_seconds: float = 0.0
