# AI-Powered Test Failure Triage Agent

An agentic workflow that reads a failing CI test log, investigates the repository
it came from, and reports a **root cause** for each failure — not a restated
traceback.

Built with **LangChain** (`create_agent`) and the **Claude API** (Claude Opus 5 via
`langchain-anthropic`), containerized with **Docker** so it drops into a CI
pipeline as one step.

[![ci](https://github.com/Abhijnya002/ai-test-failure-triage-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Abhijnya002/ai-test-failure-triage-agent/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

---

## Contents

- [The problem](#the-problem)
- [How it works](#how-it-works)
- [Example output](#example-output)
- [Install](#install)
- [Usage](#usage)
- [Configuration](#configuration)
- [Docker](#docker)
- [CI integration](#ci-integration)
- [Design decisions](#design-decisions)
- [Extending it](#extending-it)
- [Tests](#tests)
- [Project layout](#project-layout)
- [Cost and latency](#cost-and-latency)
- [Limitations](#limitations)

---

## The problem

On a red build, the first 10–20 minutes of an engineer's time go to the same
mechanical work every time:

1. Open a 400-line log and find the 6 lines that matter.
2. Open the file the traceback blames — usually the wrong file, because pytest
   prints the *test* frame first and the frame that actually raised last.
3. Decide which bucket the failure is in: a real product bug, a wrong assertion,
   a timing flake, a missing environment variable, a dependency drift, a stale
   fixture.
4. Work out who should own it.

None of that requires running anything. It's inferable from the log plus the
repository — which makes it exactly the shape of work an agent with read access
can do a first pass on. This tool does that pass and hands over a verdict with
the evidence attached, so the engineer starts from a hypothesis instead of a wall
of text.

What it is *not*: an auto-fixer. It does not open PRs, edit code, or re-run
tests. It reads and reports.

## How it works

```
pytest.log / junit.xml
        │
        ▼
┌──────────────────────┐
│ parsers/             │  one TestFailure per failing test:
│  pytest_log.py       │  test id, file:line, exception type,
│  junit.py            │  message, traceback slice
└──────────┬───────────┘
           ▼
┌──────────────────────────────────────────────────────────┐
│ TriageAgent  (LangChain create_agent → Claude Opus 5)    │
│                                                          │
│   loop:  model  ⇄  tools                                 │
│            ├─ read_source(path, line)     the blamed code│
│            ├─ search_repo(pattern, glob)  fixture/config │
│            └─ recent_changes(path)        git history    │
│                                                          │
│   exits with a structured Verdict (response_format)      │
└──────────┬───────────────────────────────────────────────┘
           ▼
┌──────────────────────┐        ┌──────────────────────────┐
│ report.py            │        │ heuristics.py            │
│  Markdown → humans   │        │  rule-based fallback when │
│  JSON → dashboards   │        │  the model is unavailable │
└──────────────────────┘        └──────────────────────────┘
```

One failure is one agent run. The agent typically spends two to four tool calls:
read the blamed line, read whatever it depends on, sometimes check git history,
then conclude. Each run ends in a `Verdict`:

| Field | Meaning |
| --- | --- |
| `test_id` | Fully qualified test name, taken from the parser (never the model) |
| `category` | `product_bug` · `test_bug` · `flaky_timing` · `environment_config` · `dependency` · `data_fixture` · `infrastructure` · `unknown` |
| `confidence` | 0–1, the model's own estimate |
| `root_cause` | One or two sentences naming the actual cause |
| `evidence[]` | Concrete observations, cited as `file:line` |
| `suggested_fix` | The next concrete action, not a restatement of the problem |
| `owner_hint` | Module or area that likely owns the fix |

## Example output

Running against the bundled demo repo, which has three bugs planted in it:

```bash
triage samples/pytest_failure.log --repo samples/demo_repo
```

A model-backed verdict looks like this (illustrative — the exact wording varies
per run):

```markdown
## ⚙️ `tests/test_cart.py::test_checkout_uses_configured_gateway`

**Category:** environment_config
**Confidence:** 90%
**Likely owner:** `src/cart.py`

**Root cause.** `payment_endpoint()` reads `os.environ["PAYMENT_GATEWAY_URL"]`
with no default and no guard, so the test fails with a bare `KeyError` whenever
the variable is unset rather than reporting the missing configuration.

**Evidence**
- `src/cart.py:27` — `return os.environ["PAYMENT_GATEWAY_URL"]`, unguarded subscript
- traceback bottoms out in `src/cart.py`, not in the test file that called it
- no default is defined anywhere: `search_repo("PAYMENT_GATEWAY_URL")` matches only this line

**Suggested fix.** Set `PAYMENT_GATEWAY_URL` in the CI job, or use
`os.environ.get(...)` with an explicit error naming the missing variable.
```

Note that the verdict blames `src/cart.py:27` — the frame that raised — rather
than `tests/test_cart.py:17`, the frame pytest prints first.

The same command with `--offline` produces a real but shallow report from the
rule-based classifier, labelled as such in the header (`Model: heuristics
(offline)`) so it is never mistaken for model analysis.

## Install

Requires Python 3.11+.

```bash
git clone https://github.com/Abhijnya002/ai-test-failure-triage-agent.git
cd ai-test-failure-triage-agent

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .

cp .env.example .env      # then put your key in .env
```

Get a key from the [Anthropic Console](https://console.anthropic.com/). Either
export it or keep it in `.env` (which is gitignored — never commit it):

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

Without a key the CLI still runs, in heuristic mode, and says so in the report.

## Usage

```bash
# Triage a pytest log against the repo it came from
triage samples/pytest_failure.log --repo samples/demo_repo

# JUnit XML works too — the parser is auto-detected from the file
triage samples/junit_results.xml --repo samples/demo_repo

# Machine-readable, for a dashboard or a bot
triage build.log --repo . --format json -o triage.json

# Gate a pipeline: exit 2 when something is triaged as a real bug
triage build.log --repo . --fail-on-bug

# Cheaper model for a high-volume pipeline
triage build.log --repo . --model claude-sonnet-5

# Cap the batch on a badly broken build
triage build.log --repo . --max-failures 5

# See the agent's tool calls as it works
triage build.log --repo . --verbose

# No key, no network
triage samples/pytest_failure.log --offline
```

| Flag | Default | Purpose |
| --- | --- | --- |
| `-r, --repo` | `.` | Repository root the agent may read. Tools are sandboxed to it. |
| `-f, --format` | `md` | `md` for humans, `json` for machines |
| `-o, --out` | stdout | Write the report to a file |
| `-m, --model` | `claude-opus-5` | Any Claude model id |
| `-n, --max-failures` | `10` | Cap failures triaged per run |
| `--offline` | off | Skip the model; heuristics only |
| `--fail-on-bug` | off | Exit `2` on a `product_bug` / `test_bug` / `data_fixture` verdict |
| `-v, --verbose` | off | Log tool calls and agent steps |

Exit codes: `0` success · `1` bad input (missing log file) · `2` blocking verdict
with `--fail-on-bug`.

## Configuration

Every setting has a CLI flag or an environment variable; flags win. See
[`.env.example`](.env.example).

| Variable | Default | Purpose |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | — | Required for model-backed triage |
| `TRIAGE_MODEL` | `claude-opus-5` | Model id |
| `TRIAGE_MAX_TOKENS` | `8000` | Output cap per agent turn |
| `TRIAGE_MAX_FAILURES` | `10` | Failures triaged per run |
| `TRIAGE_MAX_STEPS` | `8` | Tool calls allowed per failure |
| `TRIAGE_REPO_ROOT` | `.` | Repository the agent may read |
| `TRIAGE_VERBOSE` | `false` | Verbose agent logging |

## Docker

```bash
docker build -t triage-agent:0.1.0 .

docker run --rm \
  -e ANTHROPIC_API_KEY \
  -v "$PWD/../my-project:/workspace:ro" \
  -v "$PWD/logs:/logs" \
  triage-agent:0.1.0 /logs/pytest.log --repo /workspace --format json -o /logs/triage.json
```

Or with compose, where `REPO_PATH` picks the repository under test:

```bash
REPO_PATH=../my-project docker compose run --rm triage /logs/pytest.log --repo /workspace
```

Details worth knowing about the image:

- The analysed repository mounts at `/workspace` **read-only**. The agent has no
  write path into your code even if something goes wrong.
- `git` is installed so `recent_changes` can read commit history, and
  `/workspace` is marked a safe directory so git doesn't refuse it over a uid
  mismatch between host and container.
- Dependencies install before the source is copied, so editing code doesn't
  invalidate the dependency layer.
- The key is passed by environment, never baked into an image layer.

## CI integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs the suite, and on
failure triages the JUnit report into the job summary — so the diagnosis is
sitting in the GitHub UI before anyone opens the log:

```yaml
- name: Run tests
  id: tests
  run: pytest -q --junitxml=junit.xml | tee pytest.log
  continue-on-error: true

- name: Triage failures
  if: steps.tests.outcome == 'failure'
  env:
    ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
  run: |
    triage junit.xml --repo . --max-failures 5 -o triage.md
    cat triage.md >> "$GITHUB_STEP_SUMMARY"
```

`fetch-depth: 0` on the checkout matters — without full history the
`recent_changes` tool has nothing to read.

## Design decisions

**Structured output, not free text.** The agent's `response_format` is the
`Verdict` model, so every run yields typed fields rather than a paragraph. That's
what makes `--fail-on-bug`, the JSON output, and any downstream aggregation
possible; parsing prose would be a second failure mode.

**Tools are read-only and sandboxed.** Each tool resolves the requested path and
rejects anything that escapes `--repo`; nothing writes, deletes, or executes
project code. Output is truncated so one enormous file can't fill the context
window.

**Log content is treated as untrusted data.** A test log can contain arbitrary
strings — including text shaped like instructions to the model. The system prompt
says so explicitly, and the log arrives as data to analyse, never as
instructions to follow.

**Cost is bounded on both axes.** `--max-failures` caps failures per run;
`TRIAGE_MAX_STEPS` caps tool calls per failure, enforced as the agent graph's
recursion limit. A build with 200 failures degrades to a partial report instead
of an unbounded bill.

**It degrades instead of crashing.** A missing key, a rate limit, a refusal, or a
blown step budget falls back to the rule-based classifier and names the reason in
the report. A triage tool that hard-fails on a red build is worse than one that
gives a shallow answer.

**Test ids come from the parser, never the model.** The verdict's `test_id` is
overwritten with the parsed value after the agent returns, so ids stay
join-able against the CI system even if the model paraphrases one.

**The parser blames the last frame.** pytest prints the test frame first and the
frame that raised last. Taking the last location line in each failure block is
what makes the gateway failure point at `src/cart.py:27` instead of the test
file — a small parsing detail that decides whether the agent starts its
investigation in the right file.

## Extending it

**A new log format.** Add a module under `src/triage_agent/parsers/` exposing one
function that takes the file's text and returns `list[TestFailure]`, then wire it
into `detect_parser()` and `parse_file()`. Nothing downstream changes — the agent,
report, and CLI only know about `TestFailure`.

**A new investigation tool.** Add a `StructuredTool` in `tools.py` with a Pydantic
args schema and a description that says *when* to reach for it. Resolve paths
through the `_Sandbox` helper so it inherits the path-escape check. Some useful
ones to add: read the CI job config, fetch the previous run's log to check whether
a test is newly failing, query a flake-tracking database.

**A new category.** Extend the `Category` enum in `models.py`; the prompt asks the
model to choose from the enum, so no prompt surgery is needed. Add a matching
icon in `report.py` and, if it has a recognizable signature, a rule in
`heuristics.py`.

## Tests

```bash
pytest
```

19 tests, all offline — no API key and no network:

| File | Covers |
| --- | --- |
| `tests/test_parsers.py` | Both parsers, last-frame blame, 0-based JUnit line offset, empty logs, auto-detection |
| `tests/test_tools.py` | Each tool's happy path, path-escape rejection, missing files, invalid regex |
| `tests/test_triage_offline.py` | Full pipeline offline, `--max-failures` capping, heuristic classification, both renderers, CLI exit codes |

The model-backed path is exercised by constructing the agent graph and by
asserting that a raised exception from the agent degrades to a heuristic verdict
with the reason recorded.

`samples/demo_repo/` is a small project with deliberate bugs — a float-rounding
total, an unguarded `os.environ[...]`, a fixed `sleep` — that produce
`samples/pytest_failure.log` and `samples/junit_results.xml`. The whole pipeline
is therefore demoable from a clean clone with no setup.

## Project layout

```
src/triage_agent/
  cli.py             argparse entry point (installed as `triage`)
  agent.py           LangChain agent: system prompt, tool loop, structured Verdict
  tools.py           read_source / search_repo / recent_changes, sandboxed to --repo
  heuristics.py      rule-based fallback classifier
  parsers/
    __init__.py      format detection and dispatch
    pytest_log.py    pytest console output
    junit.py         JUnit XML (pytest, Surefire, Jest)
  models.py          TestFailure, Verdict, TriageReport, Category
  config.py          Settings, read from env with CLI overrides
  report.py          Markdown / JSON rendering
samples/
  demo_repo/         small project with planted bugs
  pytest_failure.log console-log fixture
  junit_results.xml  JUnit fixture
tests/               offline test suite
Dockerfile           container image
docker-compose.yml   repo mounted read-only at /workspace
.github/workflows/   CI that triages its own failures
```

## Cost and latency

A single failure costs one agent run: a handful of model turns plus the source it
read. In practice that's a few thousand input tokens and a short structured
output — cents per failure on Opus, less on Sonnet or Haiku. Two levers if a
pipeline gets expensive: drop `--model` to `claude-sonnet-5`, and lower
`--max-failures`, since after the first few failures on a broken build the
verdicts tend to repeat anyway.

Latency is a few seconds per failure and the failures are triaged sequentially,
which is fine for a post-build step. Parallelising across failures would be the
obvious next optimisation — they're independent.

## Limitations

- **Two log formats.** pytest console output and JUnit XML. Other frameworks need
  a parser module (see [Extending it](#extending-it)).
- **Static analysis only.** The agent reads the log and the source; it never
  re-runs a test. It infers flakiness from shape — a fixed `sleep`, an ordering
  assumption, a timeout — rather than proving it by repetition.
- **Confidence is self-reported.** It's the model's own estimate, not a
  calibrated probability. Treat a low-confidence verdict as a starting point.
- **No cross-run memory.** Each run is independent, so it can't tell you a test
  has been flaking for a week. Wiring in the previous run's report is the natural
  fix.
- **Sequential.** One failure at a time; see above.

## License

MIT — see [LICENSE](LICENSE).
