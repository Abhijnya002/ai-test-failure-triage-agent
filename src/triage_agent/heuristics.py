"""Rule-based fallback triage.

Used when no API key is configured (so the pipeline is demoable and testable
without network access) and when a model call fails mid-run. The rules are
deliberately shallow — they classify by exception shape only, and never claim
high confidence.
"""

from __future__ import annotations

import re

from .models import Category, TestFailure, Verdict

# (pattern, category, root cause, suggested fix)
RULES: list[tuple[str, Category, str, str]] = [
    (
        # \w* so TimeoutError / ReadTimeoutError also match, not just the bare stem.
        r"\b(?:Timeout|TimedOut|ReadTimeout|asyncio\.Timeout)\w*",
        Category.FLAKY_TIMING,
        "The test exceeded a wait or deadline rather than asserting a wrong value.",
        "Check whether the wait is fixed-duration; replace sleeps with polling on a condition.",
    ),
    (
        r"\b(?:ConnectionError|ConnectionRefused\w*|ECONNREFUSED)\b|Name or service not known",
        Category.INFRASTRUCTURE,
        "A dependency the test talks to was unreachable.",
        "Confirm the service or container the test depends on is running in CI.",
    ),
    (
        r"\b(?:ModuleNotFoundError|ImportError)\b|No module named",
        Category.DEPENDENCY,
        "A module the test imports is missing or shadowed in this environment.",
        "Compare the installed dependency set against the lockfile for this job.",
    ),
    (
        r"\b(?:KeyError|EnvironmentError)\b.*(?:ENV|_KEY|_URL|_TOKEN|environ)",
        Category.ENVIRONMENT_CONFIG,
        "A required configuration value was absent from the environment.",
        "Set the missing variable in the CI job or provide a test default.",
    ),
    (
        r"\bFileNotFoundError\b|No such file or directory",
        Category.DATA_FIXTURE,
        "A fixture file or path the test expects does not exist at runtime.",
        "Check the fixture path is relative to the test file and committed to the repo.",
    ),
    (
        r"\bAssertionError\b",
        Category.PRODUCT_BUG,
        "An assertion compared an actual value against an expected one and they differed.",
        "Read the asserted expression and decide whether the code or the expectation is wrong.",
    ),
]


def heuristic_verdict(failure: TestFailure) -> Verdict:
    """Classify a failure from its exception text alone."""
    blob = f"{failure.exception_type or ''} {failure.message} {failure.traceback[:2000]}"

    for pattern, category, cause, fix in RULES:
        if re.search(pattern, blob, re.IGNORECASE | re.DOTALL):
            return Verdict(
                test_id=failure.test_id,
                category=category,
                confidence=0.35,
                root_cause=cause,
                evidence=[
                    f"matched failure signature /{pattern}/",
                    f"reported at {failure.location()}",
                ],
                suggested_fix=fix,
                owner_hint=failure.file,
            )

    return Verdict(
        test_id=failure.test_id,
        category=Category.UNKNOWN,
        confidence=0.1,
        root_cause="No rule matched this failure signature and no model analysis was available.",
        evidence=[f"reported at {failure.location()}"],
        suggested_fix="Re-run with ANTHROPIC_API_KEY set so the agent can read the source.",
        owner_hint=failure.file,
    )
