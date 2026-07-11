"""Log/report parsers. Each returns a list of TestFailure objects."""

from __future__ import annotations

from pathlib import Path

from ..models import TestFailure
from .junit import parse_junit_xml
from .pytest_log import parse_pytest_log

__all__ = ["parse_pytest_log", "parse_junit_xml", "parse_file", "detect_parser"]


def detect_parser(path: str | Path) -> str:
    """Pick a parser from the file extension and a peek at the contents."""
    path = Path(path)
    if path.suffix.lower() == ".xml":
        return "junit"
    head = path.read_text(errors="replace")[:4096]
    if "<testsuite" in head:
        return "junit"
    return "pytest"


def parse_file(path: str | Path) -> tuple[str, list[TestFailure]]:
    """Parse `path` with the best-matching parser. Returns (parser_name, failures)."""
    parser = detect_parser(path)
    text = Path(path).read_text(errors="replace")
    if parser == "junit":
        return parser, parse_junit_xml(text)
    return parser, parse_pytest_log(text)
