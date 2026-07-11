from pathlib import Path

from triage_agent.parsers import detect_parser, parse_file, parse_junit_xml, parse_pytest_log

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def test_pytest_log_extracts_every_failure():
    failures = parse_pytest_log((SAMPLES / "pytest_failure.log").read_text())
    assert [f.test_id for f in failures] == [
        "tests/test_cart.py::test_total_with_tax",
        "tests/test_cart.py::test_checkout_uses_configured_gateway",
        "tests/test_cart.py::test_background_worker_drains_queue",
    ]


def test_pytest_log_blames_the_last_frame():
    failures = parse_pytest_log((SAMPLES / "pytest_failure.log").read_text())
    gateway = failures[1]
    # The traceback ends in src/cart.py, not the test file that called it.
    assert gateway.file == "src/cart.py"
    assert gateway.line == 27
    assert gateway.exception_type == "KeyError"
    assert "PAYMENT_GATEWAY_URL" in gateway.message


def test_pytest_log_captures_assertion_detail():
    first = parse_pytest_log((SAMPLES / "pytest_failure.log").read_text())[0]
    assert first.exception_type == "AssertionError"
    assert first.message == "assert 10.799999999999999 == 10.8"
    assert first.location() == "tests/test_cart.py:13"


def test_pytest_log_with_no_failures():
    assert parse_pytest_log("==== 5 passed in 0.2s ====") == []


def test_junit_reads_failures_and_errors():
    failures = parse_junit_xml((SAMPLES / "junit_results.xml").read_text())
    assert len(failures) == 2
    assert failures[0].test_id == "tests.test_cart::test_total_with_tax"
    assert failures[1].exception_type == "FileNotFoundError"
    # line="25" is 0-based in junitxml, so the reported line is 26
    assert failures[1].line == 26


def test_detect_and_dispatch():
    assert detect_parser(SAMPLES / "junit_results.xml") == "junit"
    assert detect_parser(SAMPLES / "pytest_failure.log") == "pytest"

    name, failures = parse_file(SAMPLES / "pytest_failure.log")
    assert name == "pytest"
    assert len(failures) == 3
