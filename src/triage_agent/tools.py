"""Read-only investigation tools exposed to the agent.

Every tool is sandboxed to `repo_root`: a path that resolves outside it is
rejected rather than read. The agent works from untrusted log content, so
nothing here writes, deletes, or executes project code.
"""

from __future__ import annotations

import functools
import logging
import re
import subprocess
from pathlib import Path

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

MAX_CHARS = 4000
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache"}


class _Sandbox:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def resolve(self, relative: str) -> Path:
        candidate = (self.root / relative).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ValueError(f"path escapes repo root: {relative}")
        return candidate


class ReadSourceArgs(BaseModel):
    path: str = Field(description="Repo-relative file path, e.g. src/cart.py")
    line: int = Field(default=0, description="Line to centre the window on; 0 reads from the top")
    context: int = Field(default=30, description="Lines of context on each side of `line`")


class SearchArgs(BaseModel):
    pattern: str = Field(description="Regular expression to search for")
    glob: str = Field(default="**/*.py", description="Glob limiting which files are searched")
    max_hits: int = Field(default=25, description="Stop after this many matches")


class HistoryArgs(BaseModel):
    path: str = Field(description="Repo-relative file path to show recent commits for")
    limit: int = Field(default=5, description="How many commits to list")


def _safe(func):
    """Never let a tool raise into the agent loop.

    Models send malformed arguments — an empty glob, a line number as a float,
    a path with a null byte. An exception from a tool aborts the entire triage
    run, so failures come back as text the model can read and retry from.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as exc:
            log.warning("tool %s failed: %s: %s", func.__name__, type(exc).__name__, exc)
            return f"error: {type(exc).__name__}: {exc}"

    return wrapper


def _truncate(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    return text[:MAX_CHARS] + f"\n... [truncated, {len(text) - MAX_CHARS} more chars]"


def build_tools(repo_root: str | Path) -> list[StructuredTool]:
    """Build the tool list bound to one repository checkout."""
    box = _Sandbox(repo_root)

    def read_source(path: str, line: int = 0, context: int = 30) -> str:
        """Read a window of a source file, with line numbers."""
        try:
            target = box.resolve(path)
        except ValueError as exc:
            return f"error: {exc}"
        if not target.is_file():
            return f"error: no such file under repo root: {path}"

        lines = target.read_text(errors="replace").splitlines()
        if line and line > 0:
            start = max(0, line - context - 1)
            end = min(len(lines), line + context)
        else:
            start, end = 0, min(len(lines), context * 2)

        body = "\n".join(f"{i + 1:>5}  {lines[i]}" for i in range(start, end))
        return _truncate(f"{path} (lines {start + 1}-{end} of {len(lines)}):\n{body}")

    def search_repo(pattern: str, glob: str = "**/*.py", max_hits: int = 25) -> str:
        """Search the repo for a regex and return matching file:line: text rows."""
        if not pattern:
            return "error: pattern is required"
        try:
            regex = re.compile(pattern)
        except re.error as exc:
            return f"error: invalid regex: {exc}"

        # Models routinely send "" or "*" here; Path.glob("") raises, so normalise.
        glob = glob.strip() or "**/*"
        try:
            candidates = sorted(box.root.glob(glob))
        except (ValueError, OSError) as exc:
            return f"error: invalid glob {glob!r}: {exc}"

        hits: list[str] = []
        for candidate in candidates:
            if not candidate.is_file() or SKIP_DIRS & set(candidate.parts):
                continue
            try:
                content = candidate.read_text(errors="replace")
            except OSError:
                continue
            for number, text in enumerate(content.splitlines(), start=1):
                if regex.search(text):
                    rel = candidate.relative_to(box.root)
                    hits.append(f"{rel}:{number}: {text.strip()[:200]}")
                    if len(hits) >= max_hits:
                        return _truncate("\n".join(hits) + f"\n[stopped at {max_hits} hits]")
        return _truncate("\n".join(hits)) if hits else f"no matches for /{pattern}/ in {glob}"

    def recent_changes(path: str, limit: int = 5) -> str:
        """List the most recent commits touching a file (empty if not a git repo)."""
        try:
            target = box.resolve(path)
        except ValueError as exc:
            return f"error: {exc}"
        try:
            result = subprocess.run(
                ["git", "log", f"-n{limit}", "--date=short", "--format=%h %ad %an  %s", "--", str(target)],
                cwd=box.root,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"git history unavailable: {exc}"
        if result.returncode != 0:
            return f"git history unavailable: {result.stderr.strip() or 'not a git repository'}"
        return result.stdout.strip() or f"no commits recorded for {path}"

    return [
        StructuredTool.from_function(
            func=_safe(read_source),
            name="read_source",
            description=(
                "Read source around a line to see the code that failed. "
                "Use this first whenever the traceback names a file and line."
            ),
            args_schema=ReadSourceArgs,
        ),
        StructuredTool.from_function(
            func=_safe(search_repo),
            name="search_repo",
            description=(
                "Regex-search the repository. Use it to find a fixture definition, a "
                "config key, a helper the failing test calls, or other call sites of "
                "the same function."
            ),
            args_schema=SearchArgs,
        ),
        StructuredTool.from_function(
            func=_safe(recent_changes),
            name="recent_changes",
            description=(
                "List recent commits touching a file. Use it to check whether the "
                "failure lines up with a recent change."
            ),
            args_schema=HistoryArgs,
        ),
    ]
