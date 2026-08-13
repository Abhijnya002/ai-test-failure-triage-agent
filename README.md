# AI-Powered Test Failure Triage Agent

An agentic workflow that reads a failing CI test log, investigates the repository
it came from, and reports a **root cause** for each failure — not a restated
traceback.

Built with **LangChain** (`create_agent`), running on a **local Llama model
through Ollama** by default — no API key, no per-run cost, no code leaving the
machine — with **Claude** available as an opt-in backend. Containerized with
**Docker** so it drops into a pipeline as one step.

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
- [Providers and models](#providers-and-models)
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
│ TriageAgent   (LangChain create_agent → llama3.1 / Claude)│
│                                                          │
│  stage 1  investigate:  model ⇄ tools                    │
│            ├─ read_source(path, line)     the blamed code│
│            ├─ search_repo(pattern, glob)  fixture/config │
│            └─ recent_changes(path)        git history    │
│                                                          │
│  stage 2  structure:  analysis → Verdict (typed)         │
└──────────┬───────────────────────────────────────────────┘
           ▼
┌──────────────────────┐        ┌──────────────────────────┐
│ report.py            │        │ heuristics.py            │
│  Markdown → humans   │        │  rule-based fallback when │
│  JSON → dashboards   │        │  the model is unavailable │
└──────────────────────┘        └──────────────────────────┘
```

One failure is one agent run. The source at the blamed `file:line` is read
*before* the agent starts and handed to it in the prompt — the parser already
knows where to look, so spending a tool call to rediscover it wastes a turn. From
there the agent typically spends two to four tool calls: read what the failing
code depends on, search for the fixture or config, sometimes check git history,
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

Verbatim from a local run on `llama3.1:8b` — no API key involved:

```markdown
## ⚙️ `tests/test_cart.py::test_checkout_uses_configured_gateway`

**Category:** environment_config
**Confidence:** 90%

**Root cause.** The issue is likely due to a missing environment variable
PAYMENT_GATEWAY_URL.

**Evidence**
- The failing test calls `payment_endpoint()` which returns `os.environ["PAYMENT_GATEWAY_URL"]`.
- There are no occurrences of `os.environ["PAYMENT_GATEWAY_URL"]` outside of the `payment_endpoint()` function.
- The source code does not provide any information about how to set this environment variable.

**Suggested fix.** Check if the environment variable PAYMENT_GATEWAY_URL is set
in the test or configuration files, and add it accordingly.
```

Note the verdict blames `src/cart.py` — the frame that raised — rather than
`tests/test_cart.py:17`, the frame pytest prints first. The second evidence line
is the result of the agent deciding on its own to run `search_repo`.

Output quality tracks model size closely; see [Providers and
models](#providers-and-models) for a measured comparison. `--offline` produces a
real but shallow report from the rule-based classifier, labelled in the header so
it is never mistaken for model analysis.

## Install

Requires Python 3.11+ and [Ollama](https://ollama.com/download) for the default
keyless setup.

```bash
git clone https://github.com/Abhijnya002/ai-test-failure-triage-agent.git
cd ai-test-failure-triage-agent

python -m venv .venv && source .venv/bin/activate
pip install -e .

# The local model the agent defaults to (~4.9 GB, one time)
ollama pull llama3.1:8b
```

That's the whole setup — no account, no API key, no per-run cost. Ollama serves
on `localhost:11434`; the agent checks it is reachable and that the model is
pulled before it starts, and tells you exactly what to run if either is missing.

To use Claude instead, install the extra and set a key:

```bash
pip install -e ".[anthropic]"
export ANTHROPIC_API_KEY=sk-ant-...          # or put it in .env, which is gitignored
triage build.log --provider anthropic
```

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

# A different local model
triage build.log --repo . --model qwen2.5-coder:7b

# Claude instead of the local model (needs a key)
triage build.log --repo . --provider anthropic

# Cap the batch on a badly broken build
triage build.log --repo . --max-failures 5

# See the agent's tool calls as it works
triage build.log --repo . --verbose

# No model at all — rule-based heuristics only
triage samples/pytest_failure.log --offline
```

| Flag | Default | Purpose |
| --- | --- | --- |
| `-r, --repo` | `.` | Repository root the agent may read. Tools are sandboxed to it. |
| `-f, --format` | `md` | `md` for humans, `json` for machines |
| `-o, --out` | stdout | Write the report to a file |
| `-p, --provider` | `ollama` | `ollama` (local, keyless) or `anthropic` |
| `-m, --model` | provider default | `llama3.1:8b` for ollama, `claude-opus-5` for anthropic |
| `-n, --max-failures` | `10` | Cap failures triaged per run |
| `--offline` | off | Skip the model; heuristics only |
| `--fail-on-bug` | off | Exit `2` on a `product_bug` / `test_bug` / `data_fixture` verdict |
| `-v, --verbose` | off | Log tool calls and agent steps |

Exit codes: `0` success · `1` bad input (missing log file) · `2` blocking verdict
with `--fail-on-bug`.

## Providers and models

The provider is a single switch; everything downstream — tools, prompts, parsing,
reports — is identical either way.

| Provider | Key needed | Cost | Where the code goes |
| --- | --- | --- | --- |
| `ollama` (default) | no | free | nowhere; the model runs on your machine |
| `anthropic` | yes | per token | Anthropic's API |

Measured on the bundled 3-failure sample (Apple Silicon laptop, cold model load
included). "Useful" means the verdict named the actual planted bug rather than
`unknown`:

| Model | Size | Time (3 failures) | Useful verdicts |
| --- | --- | --- | --- |
| `llama3.2` | 3B | 38s | 1 / 3 |
| `llama3.1:8b` (default) | 8B | 430s | 1 / 3 |
| `qwen2.5-coder:7b` | 7B | 94s | 3 / 3 |
| `claude-opus-5` | — | not benchmarked here | — |

Two honest conclusions from that table. First, `qwen2.5-coder:7b` beat both Llama
builds on this task in both speed and accuracy — code-specialised training shows
up clearly on code reasoning, and it is a one-flag switch:

```bash
ollama pull qwen2.5-coder:7b
triage build.log --model qwen2.5-coder:7b      # or set TRIAGE_MODEL
```

Second, a small local model is a genuinely weaker triager than a frontier model —
it reads the right code and still lands on a vague cause more often. The
structural work (parsing, tool sandboxing, evidence gathering, typed verdicts,
CI gating) is provider-independent, so the same pipeline gets better by pointing
at a bigger model, without touching the code.

## Configuration

Every setting has a CLI flag or an environment variable; flags win. See
[`.env.example`](.env.example).

| Variable | Default | Purpose |
| --- | --- | --- |
| `TRIAGE_PROVIDER` | `ollama` | `ollama` or `anthropic` |
| `TRIAGE_MODEL` | provider default | Model id |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Where the Ollama server lives |
| `TRIAGE_NUM_CTX` | `8192` | Ollama context window; tracebacks plus source need room |
| `ANTHROPIC_API_KEY` | — | Only read when the provider is `anthropic` |
| `TRIAGE_MAX_TOKENS` | `8000` | Anthropic output cap |
| `TRIAGE_MAX_FAILURES` | `10` | Failures triaged per run |
| `TRIAGE_MAX_STEPS` | `8` | Tool calls allowed per failure |
| `TRIAGE_REPO_ROOT` | `.` | Repository the agent may read |
| `TRIAGE_VERBOSE` | `false` | Verbose agent logging |

## Docker

Compose brings up an Ollama service alongside the agent, so the container stack
is self-contained and still keyless:

```bash
# One-time: pull the model into the named volume
docker compose run --rm ollama-pull

# Triage the bundled sample
docker compose run --rm triage

# Triage your own project
REPO_PATH=../my-project docker compose run --rm triage /logs/pytest.log --repo /workspace
```

Standalone, against an Ollama already running on the host:

```bash
docker build -t triage-agent:0.1.0 .

docker run --rm \
  -e OLLAMA_BASE_URL=http://host.docker.internal:11434 \
  -v "$PWD/../my-project:/workspace:ro" \
  -v "$PWD/logs:/logs" \
  triage-agent:0.1.0 /logs/pytest.log --repo /workspace --format json -o /logs/triage.json
```

Details worth knowing about the image:

- The analysed repository mounts at `/workspace` **read-only**. The agent has no
  write path into your code even if something goes wrong.
- Models live in a named volume, so a rebuild doesn't re-download several GB.
- `git` is installed so `recent_changes` can read commit history, and
  `/workspace` is marked a safe directory so git doesn't refuse it over a uid
  mismatch between host and container.
- Dependencies install before the source is copied, so editing code doesn't
  invalidate the dependency layer.
- Nothing secret is baked into a layer; the Anthropic key, if used at all, is
  passed by environment.

## CI integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs the suite, and on
failure triages the JUnit report into the job summary — so the diagnosis is
sitting in the GitHub UI before anyone opens the log.

CI is the one place the local-model default doesn't fit: a GitHub runner has no
GPU and no model cache, so pulling several GB per run to drive a CPU-bound 8B
model is not worth it. The workflow therefore uses Claude when an
`ANTHROPIC_API_KEY` secret is configured, and skips the triage step when it
isn't — the test job itself never depends on a model:

```yaml
- name: Run tests
  id: tests
  run: pytest -q --junitxml=junit.xml | tee pytest.log
  continue-on-error: true

- name: Triage failures
  if: steps.tests.outcome == 'failure' && env.ANTHROPIC_API_KEY != ''
  env:
    ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
  run: |
    triage junit.xml --provider anthropic --repo . --max-failures 5 -o triage.md
    cat triage.md >> "$GITHUB_STEP_SUMMARY"
```

A self-hosted runner with a warm Ollama needs no secret at all — drop
`--provider anthropic` and the `if` guard.

`fetch-depth: 0` on the checkout matters — without full history the
`recent_changes` tool has nothing to read.

## Design decisions

**Structured output, not free text.** Every run yields typed fields rather than a
paragraph. That's what makes `--fail-on-bug`, the JSON output, and any downstream
aggregation possible; parsing prose would be a second failure mode.

**Investigation and structuring are two separate model calls.** The obvious
design — one agent with `response_format=Verdict` — works on Claude and fails on
small local models: asked to run a tool loop *and* emit a schema-shaped answer, an
8B model does the tools and then replies in prose, dropping the schema entirely.
Splitting the schema extraction into its own call, with no competing tools, makes
it reliable. Frontier models handle either shape, so both providers share one
code path.

**The blamed source is pre-loaded, not discovered.** The parser already knows the
`file:line`, so the agent's prompt includes that source window before it runs.
Small models otherwise skip the lookup and answer from the traceback alone; this
one change took llama3.2 from 0/3 to 1/3 useful verdicts on the sample. The tools
remain available for everything the model decides to look at next.

**Tools never raise.** A model sending `glob=""` used to crash the whole run,
because `Path.glob("")` raises and the exception propagated out of the agent
loop. Every tool is wrapped so a bad argument comes back as `error: ...` text the
model can read and retry from. Malformed tool arguments are normal model
behaviour, not an exceptional case.

**Percentages are accepted where fractions are asked for.** Local models
routinely answer `confidence: 85` for a field documented as 0–1. The schema
rescales instead of rejecting: discarding an otherwise-correct verdict over a
unit slip is the worse outcome.

**Tools are read-only and sandboxed.** Each tool resolves the requested path and
rejects anything that escapes `--repo`; nothing writes, deletes, or executes
project code. Output is truncated so one enormous file can't fill the context
window.

**Log content is treated as untrusted data.** A test log can contain arbitrary
strings — including text shaped like instructions to the model. The system prompt
says so explicitly, and the log arrives as data to analyse, never as
instructions to follow.

**Cost and runtime are bounded on both axes.** `--max-failures` caps failures per
run; `TRIAGE_MAX_STEPS` caps tool calls per failure, enforced as the agent
graph's recursion limit. A build with 200 failures degrades to a partial report
instead of an unbounded bill — or, locally, an unbounded wait.

**It degrades instead of crashing.** An Ollama server that isn't running, a model
that isn't pulled, a missing key, a rate limit, or a blown step budget all fall
back to the rule-based classifier, and the report header names the reason
(`heuristics (no Ollama server at http://localhost:11434 ...)`). A triage tool
that hard-fails on a red build is worse than one that gives a shallow answer.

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

34 tests, all offline — no model, no API key, no network:

| File | Covers |
| --- | --- |
| `tests/test_parsers.py` | Both parsers, last-frame blame, 0-based JUnit line offset, empty logs, auto-detection |
| `tests/test_tools.py` | Each tool's happy path, path-escape rejection, missing files, invalid regex and glob, exceptions surfacing as text |
| `tests/test_llm.py` | Provider selection, model resolution across a provider switch, unreachable-backend reporting, percentage confidence |
| `tests/test_triage_offline.py` | Full pipeline offline, `--max-failures` capping, heuristic classification, both renderers, CLI exit codes |

The model-backed path is covered by asserting that an exception from the agent
degrades to a heuristic verdict with the reason recorded; the model calls
themselves are exercised by running the CLI against a real local model, not in
the suite.

`samples/demo_repo/` is a small project with deliberate bugs — a float-rounding
total, an unguarded `os.environ[...]`, a fixed `sleep` — that produce
`samples/pytest_failure.log` and `samples/junit_results.xml`. The whole pipeline
is therefore demoable from a clean clone with no setup.

## Project layout

```
src/triage_agent/
  cli.py             argparse entry point (installed as `triage`)
  agent.py           LangChain agent: prompts, tool loop, structured Verdict
  llm.py             provider factory (ollama / anthropic) and availability checks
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

On the default local provider the money cost is zero and the cost is time
instead: roughly 30s–2.5min per failure on a laptop CPU depending on model size
(see the [table above](#providers-and-models)), with the first call of a session
paying model-load time on top. Failures are triaged sequentially, so a 10-failure
build is a coffee break. That's acceptable for a post-build step and clearly not
for an interactive one.

On Anthropic, a failure is a handful of model turns plus the source read — cents
per failure on Opus, less on Sonnet or Haiku — and a few seconds rather than
minutes.

Either way the levers are the same: lower `--max-failures`, since verdicts on a
badly broken build repeat anyway, and pick the model to match. Parallelising
across failures is the obvious next optimisation — they're fully independent —
though on a local model you'd be contending for the same CPU.

## Limitations

- **Two log formats.** pytest console output and JUnit XML. Other frameworks need
  a parser module (see [Extending it](#extending-it)).
- **Static analysis only.** The agent reads the log and the source; it never
  re-runs a test. It infers flakiness from shape — a fixed `sleep`, an ordering
  assumption, a timeout — rather than proving it by repetition.
- **Local model quality is the ceiling.** On the bundled sample, an 8B model
  produced a useful verdict for 1 of 3 failures where a code-specialised 7B got
  3 of 3. It reads the right code and still generalises the cause. Point it at a
  bigger model when the verdicts matter.
- **Confidence is self-reported.** It's the model's own estimate, not a
  calibrated probability, and small models are badly calibrated — 90–100% on
  vague answers is common. Treat it as a hint, not a measurement.
- **No cross-run memory.** Each run is independent, so it can't tell you a test
  has been flaking for a week. Wiring in the previous run's report is the natural
  fix.
- **Sequential.** One failure at a time; see above.

## License

MIT — see [LICENSE](LICENSE).
