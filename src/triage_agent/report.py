"""Render a TriageReport as Markdown or JSON."""

from __future__ import annotations

from .models import TriageReport

_ICONS = {
    "product_bug": "🐛",
    "test_bug": "🧪",
    "flaky_timing": "🎲",
    "environment_config": "⚙️",
    "dependency": "📦",
    "data_fixture": "🗂️",
    "infrastructure": "🏗️",
    "unknown": "❓",
}


def to_json(report: TriageReport) -> str:
    return report.model_dump_json(indent=2)


def to_markdown(report: TriageReport) -> str:
    lines = [
        "# Test Failure Triage",
        "",
        f"- **Source:** `{report.source}` (parsed as {report.parser})",
        f"- **Failures found:** {report.failures_found}"
        + (
            f" (triaged {len(report.verdicts)})"
            if len(report.verdicts) != report.failures_found
            else ""
        ),
        f"- **Model:** {report.model}",
        f"- **Elapsed:** {report.elapsed_seconds}s",
        "",
    ]

    if not report.verdicts:
        lines += ["No failures to triage. ✅", ""]
        return "\n".join(lines)

    counts: dict[str, int] = {}
    for verdict in report.verdicts:
        counts[verdict.category.value] = counts.get(verdict.category.value, 0) + 1
    summary = ", ".join(
        f"{_ICONS.get(name, '•')} {name} ×{count}" for name, count in sorted(counts.items())
    )
    lines += [f"**Categories:** {summary}", "", "---", ""]

    for verdict in report.verdicts:
        icon = _ICONS.get(verdict.category.value, "•")
        lines += [
            f"## {icon} `{verdict.test_id}`",
            "",
            f"**Category:** {verdict.category.value}  ",
            f"**Confidence:** {verdict.confidence:.0%}"
            + (f"  \n**Likely owner:** `{verdict.owner_hint}`" if verdict.owner_hint else ""),
            "",
            f"**Root cause.** {verdict.root_cause}",
            "",
        ]
        if verdict.evidence:
            lines.append("**Evidence**")
            lines += [f"- {item}" for item in verdict.evidence]
            lines.append("")
        lines += [f"**Suggested fix.** {verdict.suggested_fix}", "", "---", ""]

    return "\n".join(lines)
