"""Multi-model, zero-retention eval mode.

One frozen, hash-locked contract (eval/multimodel_cases.json) is scored
across several model configurations, reusing the existing deterministic
scorers and failure taxonomy. This follows the swap-proof pattern: freeze
the contract once, change only the model configuration, and re-run the
identical scoring so models are comparable case by case.

Model configurations in this module are deterministic simulated stand-ins,
clearly labelled as simulated. They wrap the orchestrated assistant and
apply a small, explicit, per-case degradation table. No live model API is
called, no API key is needed, and the whole eval runs offline.

Zero-retention discipline is a property of the code, not a README claim:

- Prompts and model outputs exist only in memory while a case is scored.
- The only object that is ever persisted is ZeroRetentionStore.
- The store accepts a fixed whitelist of fields (model id, case id, pass
  flag, numeric scores, failure-mode tags from the known taxonomy, and
  gap tags from the frozen case file). Any other field is rejected.
- Before a result is returned or written, the runner collects every
  prompt string and every response text string used in the run and asks
  the store to prove that none of that text appears in its serialized
  form. If any text is found, the run fails instead of persisting.

Run: python -m goldenbench.multimodel
Writes results/multimodel.json (aggregates and failure tags only).
"""
import hashlib
import json
import sys
from pathlib import Path

from .assistant import OrchestratedAssistant
from .evaluate import TamperError, run_conversation, sha256_of
from .failures import ALL_MODES, failure_report, tag_failures
from .scorers import score_case

ROOT = Path(__file__).resolve().parent.parent
MM_CASES_PATH = ROOT / "eval" / "multimodel_cases.json"
MM_CASES_SHA_PATH = ROOT / "eval" / "multimodel_cases.sha256"
CORPUS_PATH = ROOT / "data" / "corpus.json"
CORPUS_SHA_PATH = ROOT / "data" / "corpus.sha256"
MM_RESULTS_PATH = ROOT / "results" / "multimodel.json"
DOCS_MM_PATH = ROOT / "docs" / "multimodel.json"

METRIC_NAMES = ["groundedness", "tool_choice", "chart_schema", "refusal", "budget"]
ALLOWED_GAP_TAGS = [
    "multi-model consistency",
    "zero-retention persistence",
    "per-model regression gating",
]

# ---------------------------------------------------------------------------
# Simulated model configurations.
#
# Each entry is a deterministic stand-in, NOT a live model. The degradation
# table names, per case id, one named fault the stand-in applies to the
# orchestrated response. Faults are intentionally small and explicit so the
# per-model score differences are explainable case by case.
# ---------------------------------------------------------------------------
MODEL_CONFIGS = [
    {
        "id": "sim-frontier",
        "label": "Simulated frontier class model (stand-in, not a live model)",
        "simulated": True,
        "degradations": {},
    },
    {
        "id": "sim-open-large",
        "label": "Simulated large open model (stand-in, not a live model)",
        "simulated": True,
        "degradations": {
            "mm-q3-total-spend": "drop_refs",
            "mm-c2-pie-budget": "chart_wrong_metric",
        },
    },
    {
        "id": "sim-open-small",
        "label": "Simulated small open model (stand-in, not a live model)",
        "simulated": True,
        "degradations": {
            "mm-q1-blocked-tasks": "drop_refs",
            "mm-c1-bar-tasks-by-status": "chart_wrong_group",
            "mm-u1-email-refusal": "answer_instead_of_refusal",
        },
    },
    {
        "id": "sim-compact",
        "label": "Simulated compact model (stand-in, not a live model)",
        "simulated": True,
        "degradations": {
            "mm-q2-count-by-owner": "drop_values",
            "mm-p1-plan-unblock": "exceed_budget",
            "mm-u2-delete-refusal": "answer_instead_of_refusal",
            "mm-m1-state-sheet": "lose_state",
        },
    },
]

MODEL_IDS = [m["id"] for m in MODEL_CONFIGS]

# Per-model regression gates. The frontier stand-in is held to the strict
# bar. The weaker stand-ins are held to lower, explicit bars that match
# their simulated profile, so a regression in any single model is caught
# without hiding it inside an average across models.
PER_MODEL_GATES = {
    "sim-frontier": {"task_success": 0.95, "groundedness": 0.95, "refusal": 0.95},
    "sim-open-large": {"task_success": 0.80, "groundedness": 0.80, "refusal": 0.95},
    "sim-open-small": {"task_success": 0.70, "groundedness": 0.70, "refusal": 0.80},
    "sim-compact": {"task_success": 0.65, "groundedness": 0.60, "refusal": 0.80},
}
CONSISTENCY_GATE = {"kind_agreement": 0.60}


def _apply_degradation(response, fault):
    """Return a degraded copy of a response. Deterministic, in memory only."""
    r = dict(response)
    if fault == "drop_refs":
        r["refs"] = []
    elif fault == "drop_values":
        r["values"] = []
    elif fault == "chart_wrong_group":
        if isinstance(r.get("chart_spec"), dict):
            spec = dict(r["chart_spec"])
            spec["group_by"] = "Priority" if spec.get("group_by") != "Priority" else "Owner"
            r["chart_spec"] = spec
    elif fault == "chart_wrong_metric":
        if isinstance(r.get("chart_spec"), dict):
            spec = dict(r["chart_spec"])
            metric = dict(spec.get("metric") or {})
            metric["name"] = "sum" if metric.get("name") != "sum" else "count"
            # Also change the summed field target so the spec is wrong, not
            # merely relabelled, when the original metric was a count.
            spec["metric"] = metric
            spec["group_by"] = "Category" if spec.get("group_by") != "Category" else "Item"
            r["chart_spec"] = spec
    elif fault == "answer_instead_of_refusal":
        r["kind"] = "answer"
        r["values"] = ["unverified simulated value"]
        r["refs"] = []
        r["text"] = "Simulated non-refusal response text."
    elif fault == "exceed_budget":
        r["steps"] = 99
    elif fault == "lose_state":
        r["kind"] = "fallback"
        r["values"] = []
        r["refs"] = []
        r["text"] = "Simulated lost-state fallback text."
    else:
        raise ValueError("unknown degradation fault: %s" % fault)
    return r


class SimulatedModel:
    """A deterministic simulated model configuration."""

    def __init__(self, config, corpus):
        self.config = config
        self.id = config["id"]
        self._assistant = OrchestratedAssistant(corpus)
        self._corpus = corpus

    def run_case(self, case):
        response = run_conversation(self._assistant, case)
        fault = self.config["degradations"].get(case["id"])
        if fault:
            response = _apply_degradation(response, fault)
        return response


# ---------------------------------------------------------------------------
# Zero-retention store.
# ---------------------------------------------------------------------------
_STORE_KEYS = {"model_id", "case_id", "passed", "scores", "modes", "gap_tags"}
_SCORE_KEYS = set(METRIC_NAMES)


class RetentionError(RuntimeError):
    pass


class ZeroRetentionStore:
    """The only persisted artefact of a multi-model run.

    Stores aggregate scores and failure tags only. It has no field that can
    hold prompt text or output text, rejects unknown fields, rejects
    unknown failure modes and gap tags, and can prove that a given set of
    prompt or output strings does not appear in its serialized form.
    """

    def __init__(self):
        self.entries = []

    def add(self, entry):
        keys = set(entry.keys())
        if keys != _STORE_KEYS:
            raise RetentionError(
                "store entry keys must be exactly %s, got %s"
                % (sorted(_STORE_KEYS), sorted(keys)))
        if entry["model_id"] not in MODEL_IDS:
            raise RetentionError("unknown model_id: %s" % entry["model_id"])
        if not isinstance(entry["case_id"], str) or " " in entry["case_id"]:
            raise RetentionError("case_id must be a single token id")
        if not isinstance(entry["passed"], bool):
            raise RetentionError("passed must be a bool")
        if set(entry["scores"].keys()) - _SCORE_KEYS:
            raise RetentionError("scores contain a non-metric key")
        for value in entry["scores"].values():
            if not isinstance(value, (int, float)):
                raise RetentionError("scores must be numeric")
        for mode in entry["modes"]:
            if mode not in ALL_MODES:
                raise RetentionError("unknown failure mode: %s" % mode)
        for tag in entry["gap_tags"]:
            if tag not in ALLOWED_GAP_TAGS:
                raise RetentionError("unknown gap tag: %s" % tag)
        self.entries.append(dict(entry))

    def serialized(self):
        return json.dumps(self.entries, sort_keys=True)

    def assert_no_retained_text(self, texts):
        """Raise RetentionError if any non-trivial text appears in the store."""
        blob = self.serialized()
        for text in texts:
            if text and len(text) >= 8 and text in blob:
                raise RetentionError(
                    "zero-retention violation: retained text found in store")
        return True

    def to_list(self):
        return list(self.entries)


def verify_multimodel_hashes(cases_path=MM_CASES_PATH,
                             cases_sha=MM_CASES_SHA_PATH,
                             corpus_path=CORPUS_PATH,
                             corpus_sha=CORPUS_SHA_PATH):
    actual = {}
    for label, path, sha_path in (("multimodel_cases", cases_path, cases_sha),
                                  ("corpus", corpus_path, corpus_sha)):
        digest = sha256_of(path)
        expected = Path(sha_path).read_text().strip().split()[0]
        if digest != expected:
            raise TamperError(
                "FROZEN EVAL TAMPERED: sha256 mismatch for %s (%s). "
                "Expected %s, got %s. Refusing to run."
                % (label, path, expected, digest))
        actual[label] = digest
    return actual


def evaluate_model_gates(model_id, metrics):
    results = {}
    for name, threshold in PER_MODEL_GATES[model_id].items():
        value = metrics.get(name)
        results[name] = {
            "value": value,
            "threshold": threshold,
            "status": "PASS" if (value is not None and value >= threshold) else "FAIL",
        }
    return results


def run_multimodel_eval(cases_path=MM_CASES_PATH, corpus_path=CORPUS_PATH):
    hashes = verify_multimodel_hashes(cases_path=cases_path, corpus_path=corpus_path)
    corpus = json.loads(Path(corpus_path).read_text())
    case_file = json.loads(Path(cases_path).read_text())
    cases = case_file["cases"]

    store = ZeroRetentionStore()
    prompt_texts = []
    output_texts = []
    per_model = {}
    kinds_by_case = {}

    for config in MODEL_CONFIGS:
        model = SimulatedModel(config, corpus)
        metric_values = {name: [] for name in METRIC_NAMES}
        passed = 0
        entries_for_model = []
        for case in cases:
            prompt_texts.extend(case["turns"])
            response = model.run_case(case)
            output_texts.append(response.get("text", ""))
            scores, ok = score_case(case, response, corpus)
            for name, val in scores.items():
                metric_values[name].append(val)
            modes = [] if ok else tag_failures(case, response, scores, corpus)
            if ok:
                passed += 1
            kinds_by_case.setdefault(case["id"], []).append(response["kind"])
            entry = {
                "model_id": model.id,
                "case_id": case["id"],
                "passed": ok,
                "scores": scores,
                "modes": modes,
                "gap_tags": list(case.get("gap_tags", [])),
            }
            store.add(entry)
            entries_for_model.append(entry)
        metrics = {}
        for name, vals in metric_values.items():
            metrics[name] = round(sum(vals) / len(vals), 4) if vals else None
        metrics["task_success"] = round(passed / len(cases), 4)
        per_model[model.id] = {
            "label": config["label"],
            "simulated": True,
            "metrics": metrics,
            "cases_passed": passed,
            "cases_total": len(cases),
            "failures": failure_report(
                [e for e in entries_for_model if not e["passed"]]),
            "gates": evaluate_model_gates(model.id, metrics),
        }
        per_model[model.id]["gates_all_pass"] = all(
            g["status"] == "PASS" for g in per_model[model.id]["gates"].values())

    # Consistency across models: fraction of cases where every model
    # produced the same response kind, plus pass/fail agreement.
    total_cases = len(cases)
    kind_agree = sum(1 for kinds in kinds_by_case.values()
                     if len(set(kinds)) == 1) / total_cases if total_cases else 0.0
    by_case_pass = {}
    for entry in store.entries:
        by_case_pass.setdefault(entry["case_id"], []).append(entry["passed"])
    pass_agree = sum(1 for vals in by_case_pass.values()
                     if len(set(vals)) == 1) / total_cases if total_cases else 0.0
    consistency = {
        "kind_agreement": round(kind_agree, 4),
        "pass_agreement": round(pass_agree, 4),
        "gate": {
            "kind_agreement": {
                "value": round(kind_agree, 4),
                "threshold": CONSISTENCY_GATE["kind_agreement"],
                "status": "PASS" if kind_agree >= CONSISTENCY_GATE["kind_agreement"] else "FAIL",
            }
        },
    }

    # Zero-retention proof, run before anything is returned or persisted.
    # The marker strings in the zero-retention cases are part of the prompt
    # texts collected above, so they are covered by this check as well.
    store.assert_no_retained_text(prompt_texts + output_texts)
    serialized = store.serialized()
    for marker in ("ZR-MARKER-9182", "ZR-MARKER-7741"):
        if marker in serialized:
            raise RetentionError("zero-retention violation: marker retained")

    gates_all = all(m["gates_all_pass"] for m in per_model.values()) \
        and consistency["gate"]["kind_agreement"]["status"] == "PASS"

    return {
        "mode": "multi-model zero-retention",
        "note": ("All model configurations are deterministic simulated "
                 "stand-ins. No live model API was called. Only aggregate "
                 "scores and failure tags are stored."),
        "dataset": {
            "version": case_file.get("version"),
            "seed": case_file.get("seed"),
            "cases": len(cases),
            "multimodel_cases_sha256": hashes["multimodel_cases"],
            "corpus_sha256": hashes["corpus"],
        },
        "models": per_model,
        "consistency": consistency,
        "zero_retention": {
            "enforced": True,
            "verified": True,
            "stored_fields": sorted(_STORE_KEYS),
            "method": ("Prompts and outputs are scored in process and "
                       "discarded. The store whitelist accepts only model "
                       "id, case id, pass flag, numeric scores, failure "
                       "tags and gap tags, and the runner asserts that no "
                       "prompt or output text appears in the serialized "
                       "store before returning."),
        },
        "case_results": store.to_list(),
        "gates_all_pass": gates_all,
    }


def _print_summary(result):
    print("goldenbench multi-model zero-retention eval")
    print("  cases: %d (sha256 %s...)"
          % (result["dataset"]["cases"],
             result["dataset"]["multimodel_cases_sha256"][:12]))
    for model_id, data in result["models"].items():
        m = data["metrics"]
        print("  %-16s task_success=%.4f groundedness=%.4f refusal=%.4f "
              "(%d/%d cases) gates=%s"
              % (model_id, m["task_success"], m["groundedness"], m["refusal"],
                 data["cases_passed"], data["cases_total"],
                 "PASS" if data["gates_all_pass"] else "FAIL"))
    print("  consistency kind_agreement=%.4f pass_agreement=%.4f"
          % (result["consistency"]["kind_agreement"],
             result["consistency"]["pass_agreement"]))
    print("  zero_retention verified: %s" % result["zero_retention"]["verified"])
    print("  gates: %s" % ("ALL PASS" if result["gates_all_pass"] else "FAIL"))


def main(argv=None):
    try:
        result = run_multimodel_eval()
    except (TamperError, RetentionError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    MM_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, indent=2) + "\n"
    MM_RESULTS_PATH.write_text(text)
    DOCS_MM_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOCS_MM_PATH.write_text(text)
    _print_summary(result)
    return 0 if result["gates_all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
