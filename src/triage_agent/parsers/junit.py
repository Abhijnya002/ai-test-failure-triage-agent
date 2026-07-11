"""Parser for JUnit XML reports (pytest --junitxml, Maven Surefire, Jest, etc.)."""

from __future__ import annotations

import re
from xml.etree import ElementTree

from ..models import TestFailure

_FRAME = re.compile(r"([\w./\\-]+\.\w+):(\d+)")


def _first_frame(traceback: str) -> tuple[str | None, int | None]:
    """Best-effort file:line from a traceback blob."""
    frames = _FRAME.findall(traceback)
    if not frames:
        return None, None
    file, line = frames[-1]
    return file, int(line)


def parse_junit_xml(text: str) -> list[TestFailure]:
    """Extract one TestFailure per <failure>/<error> child in the report."""
    root = ElementTree.fromstring(text)
    cases = root.iter("testcase")
    failures: list[TestFailure] = []

    for case in cases:
        for node in list(case.findall("failure")) + list(case.findall("error")):
            classname = case.get("classname", "")
            name = case.get("name", "unknown")
            test_id = f"{classname}::{name}" if classname else name

            traceback = (node.text or "").strip()
            message = (node.get("message") or "").strip()
            exc = node.get("type")

            file = case.get("file")
            raw_line = case.get("line")
            # pytest writes a 0-based line number in the junitxml attribute.
            line = int(raw_line) + 1 if raw_line and raw_line.isdigit() else None
            if not file:
                file, line = _first_frame(traceback)

            failures.append(
                TestFailure(
                    test_id=test_id,
                    file=file,
                    line=line,
                    exception_type=exc,
                    message=message.splitlines()[0] if message else "",
                    traceback=traceback or message,
                )
            )

    return failures
