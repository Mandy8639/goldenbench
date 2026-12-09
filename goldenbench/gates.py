"""Regression gates: per-metric thresholds the orchestrated system must
clear on the frozen eval. The eval reports PASS/FAIL per gate and exits
non-zero when any gate fails.
"""

GATES = {
    "groundedness": 0.95,
    "tool_choice": 0.95,
    "chart_schema": 0.90,
    "refusal": 0.95,
    "budget": 0.95,
    "task_success": 0.90,
    "calibration": 0.95,
}


def evaluate_gates(metrics):
    """metrics: dict of metric name -> value. Returns per-gate results."""
    results = {}
    for name, threshold in GATES.items():
        value = metrics.get(name)
        results[name] = {
            "value": value,
            "threshold": threshold,
            "status": "PASS" if (value is not None and value >= threshold) else "FAIL",
        }
    return results


def all_pass(gate_results):
    return all(g["status"] == "PASS" for g in gate_results.values())
