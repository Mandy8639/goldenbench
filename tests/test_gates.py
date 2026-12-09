from goldenbench.failures import failure_report, tag_failures
from goldenbench.gates import GATES, all_pass, evaluate_gates


def test_all_gates_pass_at_threshold():
    metrics = {name: threshold for name, threshold in GATES.items()}
    results = evaluate_gates(metrics)
    assert all_pass(results)


def test_gate_fails_below_threshold():
    metrics = {name: threshold for name, threshold in GATES.items()}
    metrics["groundedness"] = GATES["groundedness"] - 0.01
    results = evaluate_gates(metrics)
    assert results["groundedness"]["status"] == "FAIL"
    assert not all_pass(results)


def test_failure_report_groups_by_mode_and_layer():
    entries = [
        {"case_id": "a", "system": "baseline", "modes": ["runaway cost"]},
        {"case_id": "b", "system": "baseline",
         "modes": ["runaway cost", "bad tool choice"]},
        {"case_id": "c", "system": "baseline", "modes": ["context overflow"]},
    ]
    report = failure_report(entries)
    assert report["by_mode_counts"]["runaway cost"] == 2
    assert report["by_mode_counts"]["bad tool choice"] == 1
    assert report["by_layer_counts"]["tool"] == 2       # runaway cost -> tool
    assert report["by_layer_counts"]["prompt"] == 1     # bad tool choice -> prompt
    assert report["by_layer_counts"]["context"] == 1    # context overflow -> context
    assert report["by_layer_counts"]["UI"] == 0


def test_tag_failures_runaway_and_overflow():
    case = {"id": "x", "expected_kind": "answer", "max_steps": 4,
            "context_limit": 100, "expected_values": [], "expected_refs": []}
    resp = {"kind": "answer", "values": [], "refs": [], "chart_spec": None,
            "steps": 40, "context_chars": 5000}
    scores = {"budget": 0.0}
    modes = tag_failures(case, resp, scores, {"sheets": []})
    assert "runaway cost" in modes
    assert "context overflow" in modes
