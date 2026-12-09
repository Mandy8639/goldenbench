# goldenbench

A golden-dataset + scorer workbench for product AI features: the quality
measurement layer for an assistant like Smartsheet's Smart Assist. It
builds golden cases and deterministic scorers, sets regression gates,
and uses failure reports to decide whether a failure needs a prompt,
tool, context, or UI fix.

Live dashboard (frozen eval results, no backend):
https://mandy8639.github.io/goldenbench/

## What is in the box

- **Assistant under test** (`goldenbench/assistant.py`): a deterministic
  work-management assistant in the Smart Assist shape. An intent router
  dispatches to three sub-agents: Sheet Q&A over tabular data (answers
  cite real cells), a chart-spec builder (emits schema-validated chart
  specs), and an action planner (plans grounded in real rows). The
  orchestrator keeps multi-turn conversation state, refuses unsupported
  requests, guards against exhaustive dumps, and falls back gracefully
  when a sub-agent cannot handle a request. All logic is phrase and rule
  based; the optional LLM path (`goldenbench/llm_path.py`) is stubbed
  and OFF, and no shipped number uses it.
- **Golden dataset** (`eval/cases.json`): 31 cases over a seeded
  synthetic corpus (`data/corpus.json`, seed 20261209, three sheets:
  Project Tasks, Budget Tracker, Hiring Pipeline). Cases cover grounded
  Q&A, chart specs, action plans, unsupported requests, sub-agent
  fallbacks, multi-turn state, an unknown-entity trap, an exhaustive-dump
  trap, and a long-context trap. Both files are sha256 hash-locked
  (`eval/cases.sha256`, `data/corpus.sha256`); the eval refuses to run
  on a hash mismatch and exits non-zero with a tamper message.
  Expectations are computed from the corpus by `scripts/build_cases.py`,
  so they are correct by construction.
- **Scorers** (`goldenbench/scorers.py`): deterministic scorers for
  groundedness (expected values stated, real cells cited, no invented
  references), tool-choice correctness (response kind matches the case),
  chart-spec schema validity plus argument correctness, refusal
  correctness in both directions (refuse the unsupported, never refuse
  the supported), and a cost/step budget guard (steps and context size).
  A calibration check compares scorer pass/fail verdicts against the
  human labels authored with each case spec.
- **Failure-mode tracking** (`goldenbench/failures.py`): every failing
  case is tagged with the agent failure taxonomy (bad tool choice,
  context overflow, hallucinated arguments, runaway cost, unsupported
  answer, schema violation) and grouped by likely fix layer (prompt,
  tool, context, UI).
- **Regression gates** (`goldenbench/gates.py`): per-metric thresholds;
  the eval reports PASS/FAIL per gate and exits non-zero on any failure.
- **Baseline** (`goldenbench/baseline.py`): a naive single-shot agent
  with no routing, no grounding checks, no state, and no budget guard,
  scored on the same frozen cases with the same scorers.
- **MCP surface** (`goldenbench/mcp_server.py`): a standard-library MCP
  server (JSON-RPC 2.0 over stdio) exposing `list_golden_cases`,
  `get_case`, `run_eval`, `get_failure_report`, and
  `get_eval_dashboard`, plus an **MCP App**: a `ui://goldenbench/summary`
  HTML resource served by the server and linked from the
  `get_eval_dashboard` tool via `_meta.ui.resourceUri`, which renders a
  compact eval summary (metrics, gate status, failure modes).

## Measured results (frozen eval, reproducible)

Run `python -m goldenbench.evaluate` to reproduce. 31 cases, both
systems, same scorers.

| Metric | Orchestrated | Naive baseline |
|---|---|---|
| Task success | 1.0000 (31/31) | 0.0323 (1/31) |
| Groundedness | 1.0000 | 0.1275 |
| Tool choice | 1.0000 | 0.5161 |
| Chart schema | 1.0000 | 0.7917 |
| Refusal correctness | 1.0000 | 0.8387 |
| Budget guard | 1.0000 | 0.9355 |

Regression gates for the orchestrated system: all 7 PASS
(groundedness, tool choice, chart schema, refusal, budget, task
success, calibration). Scorer calibration agreement: 1.0000 over 62
(case, system) pairs.

Baseline failure modes (case counts): unsupported answer 21, bad tool
choice 20, context overflow 1, hallucinated arguments 1, runaway cost 1,
schema violation 0. Grouped by likely fix layer: prompt 30, tool 2,
context 1, UI 0. The baseline's one passing case is the tasks-by-owner
bar chart, the one request its guessed arguments happen to match.

Hash locks:

- cases: `55085b138cfc700afe4f963f86b780e72c08848efcc62813b7adb5c37834b7aa`
- corpus: `2f1980b9fbf5186c411103ff73c1928fc5b1cf00922980805d648b59c88e36a2`

## Run it

```bash
pip install pytest          # the only dev dependency; the package is stdlib-only

python -m pytest -q                       # 33 tests: router, scorers, gates, hash lock, MCP
python -m goldenbench.evaluate            # frozen eval; writes results/latest.json
python -m goldenbench.mcp_server          # MCP server on stdio (JSON-RPC 2.0)
```

Regenerate the frozen data (deterministic; only needed if you change the
corpus or case builders):

```bash
python scripts/generate.py      # data/corpus.json + data/corpus.sha256
python scripts/build_cases.py   # eval/cases.json + eval/cases.sha256
python -m goldenbench.evaluate  # refresh results/latest.json
```

CI (`.github/workflows/ci.yml`) runs the test suite and the frozen eval
on every push; the eval job fails if any regression gate fails.

## Architecture

```
goldenbench/
  corpus.py       seeded synthetic corpus builder + cell-reference helpers
  assistant.py    orchestrator: intent router, SheetQA, ChartBuilder,
                  ActionPlanner, refusal path, fallback path, state
  baseline.py     naive single-shot agent (comparison only)
  scorers.py      five deterministic scorers + per-case pass rule
  failures.py     failure taxonomy tagging + report by mode and fix layer
  gates.py        regression gate thresholds and evaluation
  evaluate.py     hash verification, both-system runs, results writer
  mcp_server.py   MCP tools + resources over stdio
  app_html.py     the MCP App HTML (ui://goldenbench/summary)
data/corpus.json  frozen corpus (+ .sha256)
eval/cases.json   frozen golden cases (+ .sha256)
results/          latest.json, the frozen eval output the dashboard renders
docs/             GitHub Pages dashboard (static, frozen data only)
tests/            pytest suite
```

How a case flows: the eval verifies both hash locks, loads the corpus
and cases, runs each system over every case (multi-turn cases keep
state across turns; steps sum across turns and context is measured on
the final turn, where the orchestrator's structured state summary is
compared against the baseline's stuffed raw history), scores each
response, tags failures, checks calibration, and evaluates the gates.

## Honest limitations

- **Synthetic corpus, small N.** 31 cases over 34 invented rows. The
  numbers measure this workbench's internal consistency, not production
  accuracy on real Smartsheet data.
- **Deterministic scorers, spec-authored labels.** The scorers encode
  the case specs exactly, and the calibration labels were authored with
  those specs, so 1.0000 calibration means the scorers faithfully
  implement the spec, not that the spec captures every real failure.
- **The orchestrated assistant is rule based.** Its perfect scores
  reflect a closed world: the case phrasings stay inside the router's
  phrase coverage. Open-ended language would need the (stubbed, off)
  LLM path, whose numbers are deliberately not shipped.
- **Context accounting is a model.** The orchestrator is charged for its
  structured state summary plus the current message; the baseline is
  charged for its full raw history. That asymmetry is the design claim
  being tested (state summaries beat history stuffing), stated here so
  the comparison is not mistaken for a neutral measurement.
- **The MCP server is a minimal implementation.** Standard library only,
  stdio transport, no auth, no streaming. It implements the protocol
  shape (initialize, tools, resources) and the MCP Apps resource
  pattern, not the full spec surface.

## License

MIT. See LICENSE.
