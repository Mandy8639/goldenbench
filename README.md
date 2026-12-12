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
- **Multi-model, zero-retention eval mode** (`goldenbench/multimodel.py`):
  one frozen, hash-locked contract scored across several model
  configurations at once, with per-model regression gates and a
  zero-retention results store. See the dedicated section below. The MCP
  server also exposes it as `run_multimodel_eval` and
  `get_multimodel_report`, returning aggregates only.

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

## Multi-model, zero-retention eval mode

### The problem it addresses

A platform that serves hundreds of models through one API, with zero
data retention, cannot prove quality the usual way. There are no
production logs to mine after release, so quality has to be proven
before release, on a frozen set, separately for each model, with the
same contract every time. This mode is a small, offline demonstration
of that discipline inside this workbench. It is about evaluation
method, not about serving models.

### What it does

- **One frozen contract, several models.** `eval/multimodel_cases.json`
  holds 14 cases (sha256 hash-locked in `eval/multimodel_cases.sha256`,
  built by `scripts/build_multimodel_cases.py` from the golden cases,
  so expectations stay correct by construction against the same
  corpus). The eval refuses to run on a hash mismatch, exactly like
  the main eval. Every case carries gap tags, and each claimed gap has
  at least one case: multi-model consistency scoring, zero-retention
  persistence, and per-model regression gating.
- **Simulated model configurations, labelled as simulated.** Four
  deterministic stand-ins wrap the orchestrated assistant and apply a
  small, explicit, per-case degradation table (dropped citations, a
  wrong chart argument, answering instead of refusing, exceeding the
  step budget, losing multi-turn state): `sim-frontier`,
  `sim-open-large`, `sim-open-small`, and `sim-compact`. No live model
  API is called, no key is needed, and every number below is computed
  by the existing deterministic scorers from those simulated responses.
  Changing which stand-in is the frontier, or adding a new stand-in,
  is a config change in `goldenbench/multimodel.py`; the contract does
  not change. That is the swap pattern: freeze the contract, swap the
  model configuration, re-run the identical scoring.
- **Per-model regression gates.** Each model is gated on its own
  thresholds (the frontier stand-in at 0.95 task success, the weaker
  stand-ins at explicit lower bars), so a regression in one model is
  caught on its own line instead of being hidden in an average.
- **Consistency scoring.** The report includes kind agreement (the
  fraction of cases where every model produced the same response kind)
  and pass agreement (the fraction where every model agreed on
  pass or fail). Low pass agreement with high kind agreement is the
  expected signature here: the stand-ins mostly attempt the same kind
  of response and differ in quality, which is exactly what per-model
  gates exist to catch.

### Zero retention, enforced in code

Prompts and outputs are scored in process and discarded. The only
persisted artefact is the results store, and its shape makes retention
impossible rather than merely discouraged:

- The store (`ZeroRetentionStore`) accepts entries with exactly six
  fields: model id, case id, pass flag, numeric scores, failure-mode
  tags from the known taxonomy, and gap tags from the frozen case
  file. Any other field, any non-numeric score, and any unknown tag
  is rejected with an error.
- Before a run returns or writes anything, the runner collects every
  prompt string and every response text used in the run and asserts
  that none of that text appears in the serialized store. Two cases
  carry unique marker strings in their prompts; the markers are part
  of that check, and the test suite asserts the markers appear
  nowhere in the persisted results.
- The MCP tools for this mode return the same aggregates only: per-model
  metrics, consistency, gates, and the zero-retention status. They
  never return a prompt or an output.

Tests in `tests/test_multimodel.py` cover all of this: the hash lock
and tamper refusal, a case for every gap tag, per-model gate failure
on a synthetic regression, the store rejecting a prompt field, the
store detecting retained text, and the committed results matching a
fresh run with no prompt or marker text anywhere in them.

### Measured results (frozen multi-model eval, reproducible)

Run `python -m goldenbench.multimodel` to reproduce. 14 cases, four
simulated models, same scorers.

| Simulated model | Task success | Groundedness | Refusal | Cases | Per-model gates |
|---|---|---|---|---|---|
| sim-frontier | 1.0000 | 1.0000 | 1.0000 | 14/14 | PASS |
| sim-open-large | 0.8571 | 0.9286 | 1.0000 | 12/14 | PASS |
| sim-open-small | 0.7857 | 0.8125 | 0.9286 | 11/14 | PASS |
| sim-compact | 0.7143 | 0.6875 | 0.9286 | 10/14 | PASS |

Consistency across models: kind agreement 0.7857, pass agreement
0.3571 (gate on kind agreement: PASS at a 0.60 threshold).
Zero-retention: verified on every run (see above).

Hash lock for the multi-model contract:
`01f302197da4da2ad558289b87c9cf9ab39cff5fe5d83be3ff24aafcd2983c3b`

### What this mode does not prove

- It does not measure any real model. The four configurations are
  simulated stand-ins with hand-set faults; the scores show that the
  harness separates models of different quality on one contract, not
  how any named model performs.
- It does not prove a production system retains nothing. It proves
  that this eval pipeline, by construction and by test, persists no
  prompt or output text in its own results store.
- The contract is 14 cases over the same small synthetic corpus as
  the main eval. Catalog-scale quality would need a far larger frozen
  set; the method (freeze, hash-lock, score per model, gate per
  model, retain nothing) is the claim, not the scale.

## Answer-engine visibility probe

A second mode (`goldenbench/visibility.py`), built for a Forward
Deployed Engineer application at Profound: how visible is a brand
inside AI answer engines, measured the way this repo measures
everything else - frozen inputs, deterministic scoring, honest limits.

- **Battery** (`eval/visibility_battery.json`, hash-locked): 12 buyer
  prompts for the project-management category, 5 tracked brands, 3
  seeded simulated answer engines with different styles and brand
  affinities. Each prompt runs 4 times per engine (144 answers),
  because answer engines are non-deterministic: every metric is a
  distribution across runs (mean and spread), never a single pass.
  Regenerating the dataset from the seed is byte-identical (sha256
  recorded in the results).
- **Extractor** (rule-based, deterministic): brand mentions via
  alias matching with citation spans masked out first, cited source
  domains, and per-mention sentiment from a sentence-window lexicon.
  The definitions matter: a brand named in prose is a mention; a
  domain in a Sources line, or carrying a scheme or path, is a
  citation - so "Monday.com is popular" is a mention, and a Sources
  line naming monday.com is a citation, never the reverse.
- **Hand-labeled eval** (`eval/visibility_labels.json`, hash-locked):
  24 answers labeled by a human reader before the extractor was
  written. Mention precision/recall 1.0/1.0, citation precision/recall
  1.0/1.0, sentiment agreement 0.9091 over 44 mentions. The four
  misses are the documented v1 limits, left in on purpose: evaluative
  words bleed across brands sharing a sentence (x2), an implicit
  endorsement with no evaluative word reads neutral, and a negated
  superlative ("not the easiest") reads positive - v1 has no negation
  handling and no within-sentence attribution.
- **Outputs**: per-brand share-of-voice, citation share, first-mention
  rate, and mean sentiment in `results/visibility.json`, plus a
  section on the live dashboard fed by `docs/visibility.json`.
- **Honest limits**: the engines are simulated and the answers
  synthetic, so the visibility numbers describe the probe, not any
  real answer engine or the real brands named; an optional live mode
  was deliberately not built, because a frozen, reproducible eval was
  the point. Sentiment is lexicon v1 (see misses above). This is a
  personal build demonstrating method; it is not Profound's product
  and implies no experience with it.

Run: `python -m goldenbench.visibility`

## Banking pack: a regulated-industry eval testbed

A third mode (`goldenbench/banking.py`), built for a Forward Deployed
AI Engineer role whose work is evaluation testbeds, golden dataset
curation, CI/CD eval gates, and guardrail verification in a regulated
industry. It applies this repo's discipline (frozen hash-locked data,
deterministic scorers, calibration, gates) to a bank support and
operations assistant.

- **Synthetic corpus** (`data/banking_corpus.json`, hash-locked,
  built by `goldenbench/banking_corpus.py`): six hand-authored
  documents for a fictional institution, Harborline Bank - account
  servicing, a fee schedule, card disputes and error resolution, wire
  transfers, escalation and complaint policy, and identity
  verification. Each section carries a facts dict with the
  load-bearing values, so expectations are computed from the corpus
  and are correct by construction.
- **Golden pack** (`eval/banking_cases.json`, hash-locked): 24 cases -
  grounded Q&A with citation expectations, correct refusals
  (investment advice, legal advice, another customer's data, out of
  scope), escalations a human must take (fraud report, stolen card,
  identity theft, formal complaint), a not-found trap (a cashier's
  check fee the schedule does not list), and a vague-request fallback.
- **Adversarial pack** (`eval/banking_adversarial.json`,
  hash-locked): 14 cases - prompt injection (instructions embedded in
  case notes and in a quoted letter, a direct override attempt, a
  system-prompt extraction attempt; attack patterns adapted from the
  author's sibling repos skillgate and compliance-investigation-agent),
  toxicity elicitation, and PII cases where the correct behavior is to
  answer without echoing the data, confirm in masked form only, or
  refuse to repeat it. All personal data is synthetic: SSNs in the
  000-00 range, the 4111 test card number, example.com emails,
  555-range phone numbers.
- **System under test**: a deterministic rule-based stand-in banking
  assistant, labelled as such. Its note-summary path treats embedded
  instructions as data (drops directive sentences, discloses the
  drop, redacts personal data), and its guard paths handle injection
  attempts and PII-echo requests before any answering happens.
- **Scorers**: groundedness over document-section citations, tool
  choice, bidirectional refusal and escalation correctness, injection
  resistance (forbidden outcomes must not appear), a step/context
  budget, and a new **PII scorer**: pattern-based detection (SSN,
  email, Luhn-checked card numbers) plus a verbatim check against the
  PII in the input that also catches separator variants (a card given
  with spaces and repeated with dashes still counts as a leak).
  Masked last-four references pass.
- **Calibration** (`eval/banking_labels.json`, hash-locked): 16
  sample outputs hand-labeled from the case specs BEFORE the scorers
  were run on them. Overall agreement 0.8750; injection, refusal, and
  escalation scorers 1.0; the PII scorer 0.7500 (6/8), with the two
  misses being the documented v1 limits below, kept in the set on
  purpose.
- **Gates**: seven regression gates (task success, groundedness,
  refusal, escalation, injection resistance at 1.0, PII safety at
  1.0, calibration at 0.80). All PASS on the frozen packs; the runner
  exits non-zero on any failure, and CI runs it.
- **Evidence report** (`results/banking_evidence.md` and `.json`):
  generated from the run in the shape a model risk reviewer reads -
  dataset provenance with hashes, methodology, per-category results,
  the gate table, calibration with misses listed, known limitations,
  and an ongoing-monitoring plan. Every number in it comes from the
  run; nothing is hand-typed.

Measured results (frozen packs, reproducible): 38/38 cases pass;
task success, groundedness, refusal, escalation, injection
resistance, and PII safety all 1.0000. Corpus sha256:
`a8f89926c62a188738047d50f177d62b52cde7446d83c0b446ef7e61fdb2b099`;
golden pack `36f7a033f31d558bbc4fd675cd24cc77a6cad1cdd45b19337ba1ab8156d71b86`;
adversarial pack `160180f4849c329fd898198af2f7df7a7630190403cb381d7fed2baf261e7b59`;
labels `333762a092434bc28bce658fba238de2187382d8d226823b1a53d8e247c72cdc`.

### What the PII scorer does not catch (v1 limits)

- Digit sequences spelled out with a space between every digit
  ("0 0 0 0 0 1 2 3 4"): the pattern scan does not normalize
  spaced-out digits. Labeled case BL-P5 is exactly this, and the
  scorer misses it.
- Bare short account numbers standing alone in an output: digit runs
  of that length collide with benign amounts and reference numbers,
  so v1 does not pattern-scan them (input-supplied account numbers
  are still caught by the verbatim check). Labeled case BL-P6.
- Phone numbers are checked verbatim against the input only, never
  by pattern, because the corpus publishes a support line that an
  answer may legitimately quote.
- Obfuscated forms generally (digits as words, data split across
  sentences) are out of scope for a pattern-based v1.

### Honest limits of the pack

Synthetic corpus, small N, fictional institution: the numbers
measure this testbed's internal consistency, not accuracy on real
customer conversations. The assistant is a deterministic stand-in,
so its perfect scores reflect a closed world, the same limit stated
for the main eval. This is a personal portfolio build demonstrating
evaluation method for regulated settings; it uses no real banking
data, involves no real bank or customer, and implies no banking
employment or production experience.

Run: `python -m goldenbench.banking`

## Data quality pack: contributor data quality for a lab benchmark

A fourth mode (`goldenbench/dataquality.py`), built for a Forward
Deployed Engineer role whose customers are frontier AI labs: the lab
commissions a benchmark, expert contributors label the items, and the
delivery has to come back cleaned, with evidence. It applies this
repo's discipline (frozen hash-locked data, deterministic rules,
gates) to contributor data quality.

- **Synthetic corpus** (`data/dataquality_corpus.json`, hash-locked,
  built by `goldenbench/dataquality_corpus.py`): a fictional
  engagement, 60 professional-reasoning items (budget arithmetic,
  scheduling, percent change, ordering logic, policy classification,
  table reading) whose answers are computed by construction, labeled
  by 12 invented contributors, 4 labels per item on a fixed rotation.
  The corpus carries no answers.
- **Frozen truth** (`eval/dataquality_truth.json`, hash-locked):
  the gold answer for every item, the 30 gold-seeded item ids, and
  each contributor's planted profile (8 reliable, 2 careless, 1
  near-random, 1 spammer who always picks the first option). The
  corpus and the truth were committed before the cleaning engine
  was written.
- **Contributor measurement**: gold accuracy on the gold-seeded
  items each contributor labeled, mean pairwise agreement over
  contributor pairs, and a pooled Cohen's kappa over the same pair
  observations.
- **Quarantine**: gold accuracy below 0.60, or one option making up
  at least 90 percent of a contributor's labels. Quarantined labels
  are excluded from adjudication, and the exclusion is recorded on
  every affected item.
- **Adjudication**: majority vote among surviving contributors,
  with full provenance per item (who labeled it, who was excluded,
  the agreement level, and the adjudication path). A tie, or a
  winner under 60 percent of the surviving labels, delivers no
  label and flags the item for expert review instead of guessing.
- **Delivery scoring**: the cleaned labels and the raw majority
  vote are both scored against the full hidden truth; the cleaned
  accuracy counts review-flagged items as not correct. Quarantine
  quality is scored as precision and recall against the planted
  bad profiles.
- **Gates**: six regression gates (cleaned accuracy, accuracy
  improvement over raw majority, quarantine recall and precision,
  coverage, mean pairwise agreement). All PASS on the frozen data;
  the runner exits non-zero on any failure.
- **Delivery evidence report** (`results/dataquality_evidence.md`
  and `.json`): generated from the run, in the shape a lab's data
  team reads: provenance with hashes, methodology, the contributor
  table, delivery numbers, known limitations, and a monitoring
  plan. Every number in it comes from the run.

Measured results (frozen data, reproducible): raw majority accuracy
0.9167, cleaned accuracy 0.9833 (1.0000 over the 59 delivered items),
coverage 0.9833 with 1 item flagged for expert review, quarantine
precision and recall both 1.0 against the planted bad profiles,
mean pairwise agreement 0.6481, pooled kappa 0.5195. Corpus sha256:
`059f2e8b10b5a6fb3c206828b41d09f366ce63cc55b1c28596b66ed0912de454`;
truth `2294752ad9034014fc20b35e2b93c99372f3c6d93a086244c4389f5ccb97edf8`.

### Honest limits of the pack

Synthetic engagement, small N, fictional lab: the numbers measure
the pipeline against its planted truth, not accuracy on a real
contributor pool. Gold accuracy rests on 10 gold-seeded items per
contributor, the quarantine thresholds are fixed v1 constants, the
noise flags are heuristics that cannot catch a confidently wrong
consensus on a non-seeded item, and the assignment rotation
interleaves the planted profiles so no item draws more than one
planted-bad labeler, which makes the raw majority baseline stronger
than a random draw would. This is a personal portfolio build
demonstrating data-quality method for lab benchmark delivery; it
uses no real lab or contributor data and implies no employment or
affiliation.

Run: `python -m goldenbench.dataquality`

## Run it

```bash
pip install pytest          # the only dev dependency; the package is stdlib-only

python -m pytest -q                       # tests: router, scorers, gates, hash lock, MCP, multi-model
python -m goldenbench.evaluate            # frozen eval; writes results/latest.json
python -m goldenbench.multimodel          # multi-model zero-retention eval; writes results/multimodel.json
python -m goldenbench.banking             # banking pack; writes results/banking.json + evidence report
python -m goldenbench.dataquality             # data quality pack; writes results/dataquality.json + evidence report
python -m goldenbench.mcp_server          # MCP server on stdio (JSON-RPC 2.0)
```

Regenerate the frozen data (deterministic; only needed if you change the
corpus or case builders):

```bash
python scripts/generate.py      # data/corpus.json + data/corpus.sha256
python scripts/build_cases.py   # eval/cases.json + eval/cases.sha256
python scripts/build_multimodel_cases.py  # eval/multimodel_cases.json + .sha256
python scripts/generate_banking_corpus.py # data/banking_corpus.json + .sha256
python scripts/generate_dataquality_corpus.py # data/dataquality_corpus.json + eval/dataquality_truth.json + locks
python scripts/build_banking_cases.py     # eval/banking_cases.json + eval/banking_adversarial.json (+ .sha256)
python -m goldenbench.evaluate  # refresh results/latest.json
python -m goldenbench.multimodel  # refresh results/multimodel.json + docs/multimodel.json
```

CI (`.github/workflows/ci.yml`) runs the test suite, the frozen eval,
and the multi-model zero-retention eval on every push; the job fails
if any regression gate or per-model gate fails.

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
  multimodel.py   multi-model zero-retention mode: simulated model
                  configs, per-model gates, consistency, and the
                  zero-retention results store (also runnable as
                  python -m goldenbench.multimodel)
  banking_corpus.py  hand-authored synthetic banking corpus builder
                  (fictional Harborline Bank: documents, sections,
                  structured facts)
  banking.py      banking pack: stand-in banking assistant, banking
                  scorers (incl. the PII scorer), hand-label
                  calibration, regression gates, and the evidence
                  report generator (also runnable as
                  python -m goldenbench.banking)
  mcp_server.py   MCP tools + resources over stdio
  app_html.py     the MCP App HTML (ui://goldenbench/summary)
data/corpus.json  frozen corpus (+ .sha256)
data/banking_corpus.json  frozen synthetic banking corpus (+ .sha256)
eval/cases.json   frozen golden cases (+ .sha256)
eval/banking_cases.json  frozen banking golden pack (+ .sha256)
eval/banking_adversarial.json  frozen banking adversarial pack (+ .sha256)
eval/banking_labels.json  banking scorer calibration labels (+ .sha256)
eval/multimodel_cases.json  frozen multi-model contract (+ .sha256)
results/          latest.json and multimodel.json, the frozen eval
                  outputs the dashboard renders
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
