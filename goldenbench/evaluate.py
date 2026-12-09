"""Frozen eval runner.

Verifies the sha256 locks on the golden cases and the corpus before
running anything; on mismatch it refuses (exit 2, clear tamper message).
Runs the orchestrated assistant and the naive baseline over the same
frozen cases, scores both with the deterministic scorers, tags failures
with the failure taxonomy, checks scorer calibration against the human
labels in the case file, evaluates the regression gates, and writes
results/latest.json.
"""
import hashlib
import json
import sys
from pathlib import Path

from .assistant import OrchestratedAssistant
from .baseline import NaiveAssistant
from .failures import failure_report, tag_failures
from .gates import all_pass, evaluate_gates
from .scorers import score_case

ROOT = Path(__file__).resolve().parent.parent
CASES_PATH = ROOT / "eval" / "cases.json"
CASES_SHA_PATH = ROOT / "eval" / "cases.sha256"
CORPUS_PATH = ROOT / "data" / "corpus.json"
CORPUS_SHA_PATH = ROOT / "data" / "corpus.sha256"
RESULTS_PATH = ROOT / "results" / "latest.json"

METRIC_NAMES = ["groundedness", "tool_choice", "chart_schema", "refusal", "budget"]


class TamperError(RuntimeError):
    pass


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read_expected_sha(sha_path):
    text = Path(sha_path).read_text().strip()
    return text.split()[0] if text else ""


def verify_hashes(cases_path=CASES_PATH, cases_sha=CASES_SHA_PATH,
                  corpus_path=CORPUS_PATH, corpus_sha=CORPUS_SHA_PATH):
    """Return dict of actual hashes, or raise TamperError on mismatch."""
    actual = {}
    for label, path, sha_path in (("cases", cases_path, cases_sha),
                                  ("corpus", corpus_path, corpus_sha)):
        digest = sha256_of(path)
        expected = _read_expected_sha(sha_path)
        if digest != expected:
            raise TamperError(
                "FROZEN EVAL TAMPERED: sha256 mismatch for %s (%s). "
                "Expected %s, got %s. Refusing to run."
                % (label, path, expected, digest))
        actual[label] = digest
    return actual


def run_conversation(assistant, case):
    """Run a case (one or more turns); steps sum, context is final-turn."""
    state = assistant.new_state()
    response = None
    total_steps = 0
    for turn in case["turns"]:
        response, state = assistant.handle(turn, state)
        total_steps += response["steps"]
    response = dict(response)
    response["steps"] = total_steps
    return response


def run_eval(cases_path=CASES_PATH, corpus_path=CORPUS_PATH):
    hashes = verify_hashes(cases_path=cases_path, corpus_path=corpus_path)
    corpus = json.loads(Path(corpus_path).read_text())
    case_file = json.loads(Path(cases_path).read_text())
    cases = case_file["cases"]

    systems = {
        "orchestrated": OrchestratedAssistant(corpus),
        "baseline": NaiveAssistant(corpus),
    }
    per_system = {}
    calibration_total = 0
    calibration_agree = 0

    for sys_name, assistant in systems.items():
        metric_values = {name: [] for name in METRIC_NAMES}
        case_entries = []
        passed = 0
        for case in cases:
            response = run_conversation(assistant, case)
            scores, ok = score_case(case, response, corpus)
            for name, val in scores.items():
                metric_values[name].append(val)
            modes = [] if ok else tag_failures(case, response, scores, corpus)
            if ok:
                passed += 1
            human = case["human"][sys_name]
            calibration_total += 1
            if ("pass" if ok else "fail") == human:
                calibration_agree += 1
            case_entries.append({
                "case_id": case["id"],
                "system": sys_name,
                "passed": ok,
                "scores": scores,
                "modes": modes,
                "human_label": human,
            })
        metrics = {}
        for name, vals in metric_values.items():
            metrics[name] = round(sum(vals) / len(vals), 4) if vals else None
        metrics["task_success"] = round(passed / len(cases), 4)
        per_system[sys_name] = {
            "metrics": metrics,
            "cases_passed": passed,
            "cases_total": len(cases),
            "failures": failure_report([e for e in case_entries if not e["passed"]]),
            "case_results": case_entries,
        }

    calibration = round(calibration_agree / calibration_total, 4) if calibration_total else 0.0
    orch_metrics = dict(per_system["orchestrated"]["metrics"])
    orch_metrics["calibration"] = calibration
    gate_results = evaluate_gates(orch_metrics)

    return {
        "dataset": {
            "version": case_file.get("version"),
            "seed": case_file.get("seed"),
            "cases": len(cases),
            "cases_sha256": hashes["cases"],
            "corpus_sha256": hashes["corpus"],
        },
        "systems": per_system,
        "calibration": {
            "agreement": calibration,
            "pairs": calibration_total,
            "agreed": calibration_agree,
            "note": "Scorer pass/fail vs the human labels authored with each case spec.",
        },
        "gates": gate_results,
        "gates_all_pass": all_pass(gate_results),
    }


def _print_summary(result):
    print("goldenbench frozen eval")
    print("  cases: %d (sha256 %s...)" % (result["dataset"]["cases"],
                                          result["dataset"]["cases_sha256"][:12]))
    for name in ("orchestrated", "baseline"):
        m = result["systems"][name]["metrics"]
        print("  %-12s task_success=%.4f groundedness=%.4f tool_choice=%.4f "
              "chart_schema=%.4f refusal=%.4f budget=%.4f (%d/%d cases)"
              % (name, m["task_success"], m["groundedness"], m["tool_choice"],
                 m["chart_schema"], m["refusal"], m["budget"],
                 result["systems"][name]["cases_passed"],
                 result["systems"][name]["cases_total"]))
    print("  calibration agreement: %.4f over %d (case, system) pairs"
          % (result["calibration"]["agreement"], result["calibration"]["pairs"]))
    for gate, g in result["gates"].items():
        print("  gate %-14s %s (value %.4f, threshold %.2f)"
              % (gate, g["status"], g["value"], g["threshold"]))
    print("  gates: %s" % ("ALL PASS" if result["gates_all_pass"] else "FAIL"))


def main(argv=None):
    try:
        result = run_eval()
    except TamperError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(result, indent=2) + "\n")
    _print_summary(result)
    return 0 if result["gates_all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
