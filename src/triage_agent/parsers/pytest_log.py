"""Parser for plain-text pytest console output."""

from __future__ import annotations

import re

from ..models import TestFailure

# "=========================== FAILURES ==========================="
_SECTION = re.compile(r"^=+\s*(FAILURES|ERRORS)\s*=+$", re.MULTILINE)
# "________________________ test_total_with_tax ________________________"
_BLOCK_HEADER = re.compile(r"^_{2,}\s*(?P<name>[^\s_].*?)\s*_{2,}$", re.MULTILINE)
# "tests/test_cart.py:23: AssertionError"
_LOCATION = re.compile(r"^(?P<file>[\w./\\-]+\.\w+):(?P<line>\d+):\s*(?P<exc>[A-Za-z_.]+)?\s*$", re.MULTILINE)
# "E       assert 10.79 == 10.8"
_ERROR_LINE = re.compile(r"^E\s+(?P<msg>.*\S)\s*$", re.MULTILINE)
# "FAILED tests/test_cart.py::test_total_with_tax - assert ..."
_SUMMARY = re.compile(
    r"^(?:FAILED|ERROR)\s+(?P<path>[\w./\\-]+\.\w+)::(?P<name>[\w\[\]\-.:]+)", re.MULTILINE
)


def _summary_index(text: str) -> dict[str, str]:
    """Map bare test names to their fully qualified ids using the short summary."""
    index: dict[str, str] = {}
    for match in _SUMMARY.finditer(text):
        name = match.group("name")
        index[name] = f"{match.group('path')}::{name}"
        # Parametrized tests appear as name[param]; also key the base name.
        index.setdefault(name.split("[", 1)[0], f"{match.group('path')}::{name}")
    return index


def _split_blocks(text: str) -> list[tuple[str, str]]:
    """Return (test_name, block_text) pairs from the FAILURES/ERRORS sections."""
    sections = []
    matches = list(_SECTION.finditer(text))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sections.append(text[match.end() : end])

    blocks: list[tuple[str, str]] = []
    for section in sections:
        headers = list(_BLOCK_HEADER.finditer(section))
        for i, header in enumerate(headers):
            end = headers[i + 1].start() if i + 1 < len(headers) else len(section)
            body = section[header.end() : end]
            # Stop at the short-summary banner if it fell inside the last block.
            body = re.split(r"^=+\s*short test summary info", body, flags=re.MULTILINE)[0]
            blocks.append((header.group("name").strip(), body.strip("\n")))
    return blocks


def parse_pytest_log(text: str) -> list[TestFailure]:
    """Extract one TestFailure per failing test from pytest console output."""
    summary = _summary_index(text)
    failures: list[TestFailure] = []

    for name, body in _split_blocks(text):
        # The *last* location line in a block is the frame pytest blames.
        locations = list(_LOCATION.finditer(body))
        file = line = exc = None
        if locations:
            last = locations[-1]
            file = last.group("file")
            line = int(last.group("line"))
            exc = last.group("exc")

        error_lines = [m.group("msg") for m in _ERROR_LINE.finditer(body)]
        message = error_lines[0] if error_lines else ""
        if not exc and message:
            head = message.split(":", 1)[0].strip()
            if re.fullmatch(r"[A-Za-z_][\w.]*(Error|Exception|Warning)", head):
                exc = head

        # Prefer the qualified id from the summary; fall back to file::name.
        test_id = summary.get(name)
        if not test_id:
            test_id = f"{file}::{name}" if file else name

        failures.append(
            TestFailure(
                test_id=test_id,
                file=file,
                line=line,
                exception_type=exc,
                message=message,
                traceback=body,
            )
        )

    return failures
