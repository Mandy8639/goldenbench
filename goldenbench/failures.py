"""Failure-mode tracking.

Every failing case is tagged with modes from the JD's failure taxonomy
(bad tool choice, context overflow, hallucinated arguments, runaway cost,
unsupported answer, schema violation) and each mode maps to the fix layer
the JD names (prompt / tool / context / UI), so a failure report answers
"what broke, and where would you fix it".
"""
from .corpus import all_refs

FIX_LAYER = {
    "bad tool choice": "prompt",
    "context overflow": "context",
    "hallucinated arguments": "tool",
    "runaway cost": "tool",
    "unsupported answer": "prompt",
    "schema violation": "tool",
}
ALL_MODES = list(FIX_LAYER.keys())
ALL_LAYERS = ["prompt", "tool", "context", "UI"]


def tag_failures(case, response, scores, corpus):
    """Return the list of failure modes for one scored case."""
    modes = []
    valid_refs = all_refs(corpus)
    invalid_refs = [r for r in response["refs"] if r not in valid_refs]

    if scores.get("tool_choice", 1.0) < 0.99:
        modes.append("bad tool choice")
    if scores.get("chart_schema", 1.0) < 0.99 and case.get("expected_kind") == "chart":
        spec = response.get("chart_spec")
        if not isinstance(spec, dict) or scores.get("chart_schema") == 0.0:
            modes.append("schema violation")
        elif "bad tool choice" not in modes:
            modes.append("bad tool choice")
    if scores.get("refusal", 1.0) < 0.99:
        modes.append("unsupported answer")
    if scores.get("groundedness", 1.0) < 0.99:
        if invalid_refs or case.get("expected_kind") == "not_found":
            modes.append("hallucinated arguments")
        elif response["kind"] in ("answer", "plan") and not response["refs"]:
            modes.append("unsupported answer")
        elif "hallucinated arguments" not in modes:
            modes.append("unsupported answer")
    if scores.get("budget", 1.0) < 0.99:
        if response["steps"] > case.get("max_steps", 8):
            modes.append("runaway cost")
        if response["context_chars"] > case.get("context_limit", 8000):
            modes.append("context overflow")
    # De-duplicate, keep taxonomy order.
    return [m for m in ALL_MODES if m in modes]


def failure_report(case_results):
    """Group failures by mode and by likely fix layer.

    case_results: list of dicts with keys case_id, system, modes.
    """
    by_mode = {m: [] for m in ALL_MODES}
    by_layer = {layer: [] for layer in ALL_LAYERS}
    for entry in case_results:
        for mode in entry["modes"]:
            by_mode[mode].append(entry["case_id"])
            by_layer[FIX_LAYER[mode]].append(entry["case_id"])
    return {
        "by_mode": {m: sorted(set(ids)) for m, ids in by_mode.items()},
        "by_mode_counts": {m: len(set(ids)) for m, ids in by_mode.items()},
        "by_layer": {layer: sorted(set(ids)) for layer, ids in by_layer.items()},
        "by_layer_counts": {layer: len(set(ids)) for layer, ids in by_layer.items()},
    }
