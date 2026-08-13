"""End-to-end coverage of the pipeline in offline mode (no API calls)."""

from pathlib import Path

from triage_agent.agent import TriageAgent
from triage_agent.cli import main
from triage_agent.config import Settings
from triage_agent.models import Category, TestFailure
from triage_agent.parsers import parse_file
from triage_agent.report import to_json, to_markdown

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
LOG = SAMPLES / "pytest_failure.log"


def test_offline_triage_produces_one_verdict_per_failure():
    parser, failures = parse_file(LOG)
    agent = TriageAgent(settings=Settings(repo_root=str(SAMPLES / "demo_repo")), offline=True)
    report = agent.triage(failures, source=str(LOG), parser=parser)

    assert report.failures_found == 3
    assert len(report.verdicts) == 3
    assert [v.test_id for v in report.verdicts] == [f.test_id for f in failures]
    assert report.model.startswith("heuristics (")


def test_max_failures_caps_the_batch():
    _, failures = parse_file(LOG)
    agent = TriageAgent(settings=Settings(max_failures=1), offline=True)
    report = agent.triage(failures, source=str(LOG), parser="pytest")

    assert report.failures_found == 3
    assert len(report.verdicts) == 1


def test_heuristics_classify_common_signatures():
    agent = TriageAgent(offline=True)

    timeout = agent.triage_one(
        TestFailure(test_id="t::a", exception_type="TimeoutError", message="read timed out")
    )
    assert timeout.category is Category.FLAKY_TIMING

    missing_dep = agent.triage_one(
        TestFailure(test_id="t::b", exception_type="ModuleNotFoundError", message="No module named 'httpx'")
    )
    assert missing_dep.category is Category.DEPENDENCY

    unknown = agent.triage_one(TestFailure(test_id="t::c", message="something inexplicable"))
    assert unknown.category is Category.UNKNOWN
    assert unknown.confidence < 0.2


def test_markdown_and_json_render():
    _, failures = parse_file(LOG)
    report = TriageAgent(offline=True).triage(failures, source=str(LOG), parser="pytest")

    md = to_markdown(report)
    assert md.startswith("# Test Failure Triage")
    for verdict in report.verdicts:
        assert verdict.test_id in md
        assert verdict.suggested_fix in md

    assert '"category"' in to_json(report)


def test_cli_writes_a_report(tmp_path, capsys):
    out = tmp_path / "triage.json"
    code = main([str(LOG), "--offline", "--format", "json", "-o", str(out)])
    assert code == 0
    assert '"failures_found": 3' in out.read_text()


def test_cli_gate_exits_two_on_blocking_category(tmp_path):
    out = tmp_path / "triage.md"
    # The sample log contains assertion failures, which heuristics call product bugs.
    code = main([str(LOG), "--offline", "--fail-on-bug", "-o", str(out)])
    assert code == 2


def test_cli_rejects_missing_log():
    assert main(["/definitely/not/here.log", "--offline"]) == 1
