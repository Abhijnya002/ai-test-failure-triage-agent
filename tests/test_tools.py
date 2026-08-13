from pathlib import Path

import pytest

from triage_agent.tools import build_tools

REPO = Path(__file__).resolve().parents[1] / "samples" / "demo_repo"


@pytest.fixture
def tools():
    return {tool.name: tool for tool in build_tools(REPO)}


def test_read_source_windows_around_a_line(tools):
    out = tools["read_source"].invoke({"path": "src/cart.py", "line": 27, "context": 3})
    assert "PAYMENT_GATEWAY_URL" in out
    assert "lines 24-" in out


def test_read_source_refuses_paths_outside_the_repo(tools):
    out = tools["read_source"].invoke({"path": "../../etc/passwd"})
    assert out.startswith("error: path escapes repo root")


def test_read_source_reports_missing_files(tools):
    out = tools["read_source"].invoke({"path": "src/nope.py"})
    assert "no such file" in out


def test_search_repo_finds_matches(tools):
    out = tools["search_repo"].invoke({"pattern": r"TAX_RATE", "glob": "**/*.py"})
    assert "src/cart.py:" in out


def test_search_repo_reports_no_matches(tools):
    out = tools["search_repo"].invoke({"pattern": "zzz_not_here", "glob": "**/*.py"})
    assert out.startswith("no matches")


def test_search_repo_rejects_bad_regex(tools):
    assert tools["search_repo"].invoke({"pattern": "([unclosed"}).startswith("error: invalid regex")


def test_search_repo_normalizes_an_empty_glob(tools):
    # Path.glob("") raises ValueError; models send this, so it must not escape.
    out = tools["search_repo"].invoke({"pattern": "TAX_RATE", "glob": ""})
    assert "src/cart.py:" in out


def test_search_repo_requires_a_pattern(tools):
    assert tools["search_repo"].invoke({"pattern": ""}) == "error: pattern is required"


def test_tools_return_errors_instead_of_raising(tools):
    # An absolute glob raises NotImplementedError inside pathlib. It must come
    # back as text: an exception escaping a tool aborts the whole triage run.
    out = tools["search_repo"].invoke({"pattern": "x", "glob": "/etc/*"})
    assert out.startswith("error:")


def test_safe_wrapper_converts_exceptions_to_text():
    from triage_agent.tools import _safe

    def boom(x: int) -> str:
        raise RuntimeError("kaboom")

    assert _safe(boom)(1) == "error: RuntimeError: kaboom"
