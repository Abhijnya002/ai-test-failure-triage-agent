"""Command-line entry point: `triage <log> [options]`."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .agent import TriageAgent
from .config import Settings
from .llm import PROVIDERS
from .models import Category
from .parsers import parse_file
from .report import to_json, to_markdown

BLOCKING = {Category.PRODUCT_BUG, Category.TEST_BUG, Category.DATA_FIXTURE}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="triage",
        description=(
            "Parse a failing test log and suggest root causes for each failure. "
            "Runs on a local Ollama model by default — no API key needed."
        ),
    )
    parser.add_argument("log", help="pytest console log or JUnit XML report")
    parser.add_argument(
        "-r", "--repo", default=None, help="Repository root the agent may read (default: cwd)"
    )
    parser.add_argument(
        "-f", "--format", choices=["md", "json"], default="md", help="Output format (default: md)"
    )
    parser.add_argument("-o", "--out", default=None, help="Write the report here instead of stdout")
    parser.add_argument(
        "-p",
        "--provider",
        choices=PROVIDERS,
        default=None,
        help="Model backend: ollama (local, keyless, default) or anthropic",
    )
    parser.add_argument(
        "-m", "--model", default=None, help="Override the model id for the chosen provider"
    )
    parser.add_argument(
        "-n", "--max-failures", type=int, default=None, help="Triage at most N failures"
    )
    parser.add_argument(
        "--offline", action="store_true", help="Skip the model; use rule-based heuristics only"
    )
    parser.add_argument(
        "--fail-on-bug",
        action="store_true",
        help="Exit 2 if any failure is triaged as a product/test/fixture bug (for CI gating)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Log agent tool calls")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stderr,
    )

    log_path = Path(args.log)
    if not log_path.is_file():
        print(f"error: no such file: {log_path}", file=sys.stderr)
        return 1

    overrides: dict[str, object] = {"verbose": args.verbose}
    if args.provider:
        overrides["provider"] = args.provider
    if args.repo:
        overrides["repo_root"] = args.repo
    if args.model:
        overrides["model"] = args.model
    if args.max_failures:
        overrides["max_failures"] = args.max_failures
    settings = Settings.from_env(**overrides)

    parser_name, failures = parse_file(log_path)
    logging.info("parsed %d failure(s) from %s using the %s parser", len(failures), log_path, parser_name)

    agent = TriageAgent(settings=settings, offline=args.offline)
    report = agent.triage(failures, source=str(log_path), parser=parser_name)

    rendered = to_json(report) if args.format == "json" else to_markdown(report)
    if args.out:
        Path(args.out).write_text(rendered)
        logging.info("wrote report to %s", args.out)
    else:
        print(rendered)

    if args.fail_on_bug and any(v.category in BLOCKING for v in report.verdicts):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
