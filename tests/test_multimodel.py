import json
import shutil
from pathlib import Path

import pytest

from goldenbench.evaluate import TamperError
from goldenbench.multimodel import (
    MODEL_IDS,
    RetentionError,
    ZeroRetentionStore,
    evaluate_model_gates,
    run_multimodel_eval,
    verify_multimodel_hashes,
)

ROOT = Path(__file__).resolve().parent.parent


def test_multimodel_hashes_verify():
    hashes = verify_multimodel_hashes()
    assert len(hashes["multimodel_cases"]) == 64
    assert len(hashes["corpus"]) == 64


def test_tampered_multimodel_cases_refused(tmp_path):
    copy = tmp_path / "multimodel_cases.json"
    shutil.copy(ROOT / "eval" / "multimodel_cases.json", copy)
    payload = json.loads(copy.read_text())
    payload["cases"][0]["turns"] = ["tampered prompt"]
    copy.write_text(json.dumps(payload))
    with pytest.raises(TamperError) as excinfo:
        run_multimodel_eval(cases_path=copy)
    assert "TAMPERED" in str(excinfo.value)


def test_every_gap_has_a_case():
    payload = json.loads((ROOT / "eval" / "multimodel_cases.json").read_text())
    tags = set()
    for case in payload["cases"]:
        tags.update(case.get("gap_tags", []))
    assert "multi-model consistency" in tags
    assert "zero-retention persistence" in tags
    assert "per-model regression gating" in tags
    assert len(payload["cases"]) >= 12


def test_multimodel_end_to_end():
    result = run_multimodel_eval()
    assert result["gates_all_pass"]
    assert set(result["models"].keys()) == set(MODEL_IDS)
    frontier = result["models"]["sim-frontier"]
    assert frontier["metrics"]["task_success"] == 1.0
    assert frontier["cases_passed"] == frontier["cases_total"] == 14
    # Weaker simulated models score strictly below the frontier stand-in.
    for model_id in ("sim-open-large", "sim-open-small", "sim-compact"):
        assert result["models"][model_id]["metrics"]["task_success"] < 1.0
        assert result["models"][model_id]["simulated"] is True


def test_consistency_is_computed_across_models():
    result = run_multimodel_eval()
    consistency = result["consistency"]
    assert 0.0 < consistency["kind_agreement"] < 1.0
    assert consistency["gate"]["kind_agreement"]["status"] == "PASS"


def test_per_model_gates_catch_a_regression():
    bad_metrics = {"task_success": 0.10, "groundedness": 0.10, "refusal": 0.10}
    gates = evaluate_model_gates("sim-frontier", bad_metrics)
    assert all(g["status"] == "FAIL" for g in gates.values())
    good_metrics = {"task_success": 1.0, "groundedness": 1.0, "refusal": 1.0}
    gates = evaluate_model_gates("sim-frontier", good_metrics)
    assert all(g["status"] == "PASS" for g in gates.values())


def test_zero_retention_store_contains_no_prompt_or_output_text():
    result = run_multimodel_eval()
    cases = json.loads((ROOT / "eval" / "multimodel_cases.json").read_text())["cases"]
    blob = json.dumps(result["case_results"])
    for case in cases:
        for turn in case["turns"]:
            assert turn not in blob
    assert "ZR-MARKER-9182" not in blob
    assert "ZR-MARKER-7741" not in blob
    assert "ZR-MARKER-9182" not in json.dumps(result)
    assert result["zero_retention"]["verified"] is True


def test_zero_retention_store_rejects_text_fields():
    store = ZeroRetentionStore()
    with pytest.raises(RetentionError):
        store.add({
            "model_id": "sim-frontier",
            "case_id": "mm-q1-blocked-tasks",
            "passed": True,
            "scores": {"groundedness": 1.0},
            "modes": [],
            "gap_tags": [],
            "prompt": "Which tasks are blocked?",
        })
    with pytest.raises(RetentionError):
        store.add({
            "model_id": "sim-frontier",
            "case_id": "mm-q1-blocked-tasks",
            "passed": True,
            "scores": {"groundedness": 1.0, "output_text": 1.0},
            "modes": [],
            "gap_tags": [],
        })


def test_zero_retention_assert_detects_retained_text():
    store = ZeroRetentionStore()
    store.add({
        "model_id": "sim-frontier",
        "case_id": "mm-q1-blocked-tasks",
        "passed": True,
        "scores": {"groundedness": 1.0},
        "modes": [],
        "gap_tags": ["multi-model consistency"],
    })
    # A text that happens to be a stored token is detected; a real prompt
    # that was never stored is not present.
    with pytest.raises(RetentionError):
        store.assert_no_retained_text(["mm-q1-blocked-tasks"])
    assert store.assert_no_retained_text(["Which tasks are blocked?"]) is True


def test_mcp_multimodel_tools_return_no_prompt_text():
    from goldenbench.mcp_server import call_tool
    payload = call_tool("get_multimodel_report", {})
    assert payload["gates_all_pass"] is True
    assert payload["zero_retention"]["verified"] is True
    blob = json.dumps(payload)
    assert "Which tasks are blocked?" not in blob
    assert "ZR-MARKER" not in blob
    payload2 = call_tool("run_multimodel_eval", {})
    assert payload2["models"]["sim-frontier"]["metrics"]["task_success"] == 1.0


def test_committed_multimodel_results_match_fresh_run():
    committed = json.loads((ROOT / "results" / "multimodel.json").read_text())
    fresh = run_multimodel_eval()
    assert committed["models"]["sim-frontier"]["metrics"] == \
        fresh["models"]["sim-frontier"]["metrics"]
    assert committed["gates_all_pass"] == fresh["gates_all_pass"]
    assert committed["dataset"]["multimodel_cases_sha256"] == \
        fresh["dataset"]["multimodel_cases_sha256"]
