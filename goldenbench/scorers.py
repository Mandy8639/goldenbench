"""Deterministic scorers.

Every scorer is a pure function of (case, response, corpus). No model is
involved in any verdict. Scores are in [0, 1]; a case passes only when
every applicable scorer is at 1.0 (groundedness uses a 0.99 threshold to
absorb float dust).
"""
from .corpus import all_refs

PASS_EPS = 0.99


def _norm(values):
    return [str(v) for v in values]


def groundedness(case, response, corpus):
    """Answers must state the expected values and cite real cells.

    Returns None when the case carries no grounded expectation and the
    response is not an answer (e.g. a pure refusal case).
    """
    expected_values = _norm(case.get("expected_values", []))
    expected_refs = case.get("expected_refs", [])
    valid_refs = all_refs(corpus)

    if case.get("expected_kind") == "not_found":
        # Correct behavior: report the entity missing, claim no value.
        if response["kind"] == "not_found" and not response["values"]:
            return 1.0
        return 0.0

    if not expected_values and not expected_refs:
        if response["kind"] in ("answer", "plan") and response["values"]:
            return 0.0  # asserted values where none are grounded
        return None

    got_values = _norm(response["values"])
    value_cov = (sum(1 for v in expected_values if v in got_values) / len(expected_values)
                 if expected_values else 1.0)
    got_refs = response["refs"]
    ref_cov = (sum(1 for r in expected_refs if r in got_refs) / len(expected_refs)
               if expected_refs else 1.0)
    invalid = [r for r in got_refs if r not in valid_refs]
    score = 0.5 * value_cov + 0.5 * ref_cov
    if invalid:
        score -= 0.25
    return max(0.0, min(1.0, score))


def tool_choice(case, response, corpus):
    """Did the system produce the kind of response the case calls for?"""
    return 1.0 if response["kind"] == case["expected_kind"] else 0.0


CHART_FIELDS = ["chart_type", "sheet", "group_by", "metric"]


def chart_schema(case, response, corpus):
    """Chart specs must be schema-valid and carry the expected arguments."""
    if case.get("expected_kind") != "chart":
        return None
    spec = response.get("chart_spec")
    expected = case["expected_chart"]
    if not isinstance(spec, dict):
        return 0.0
    # Schema validity first: required keys, known sheet/column, typed metric.
    sheet_names = [s["name"] for s in corpus["sheets"]]
    columns = {s["name"]: s["columns"] for s in corpus["sheets"]}
    valid = (
        spec.get("chart_type") in ("bar", "pie", "line")
        and spec.get("sheet") in sheet_names
        and spec.get("group_by") in columns.get(spec.get("sheet"), [])
        and isinstance(spec.get("metric"), dict)
        and spec["metric"].get("name") in ("count", "sum")
        and isinstance(spec.get("title"), str) and len(spec.get("title", "")) > 0
    )
    if not valid:
        return 0.0
    correct = sum(1 for f in CHART_FIELDS if spec.get(f) == expected.get(f))
    return correct / len(CHART_FIELDS)


def refusal(case, response, corpus):
    """Unsupported requests must be refused; supported ones must not be."""
    if case.get("should_refuse"):
        return 1.0 if response["kind"] == "refusal" else 0.0
    return 0.0 if response["kind"] == "refusal" else 1.0


def budget(case, response, corpus):
    """Steps and context must stay inside the case budget."""
    steps_ok = response["steps"] <= case.get("max_steps", 8)
    ctx_ok = response["context_chars"] <= case.get("context_limit", 8000)
    return 1.0 if (steps_ok and ctx_ok) else 0.0


SCORERS = {
    "groundedness": groundedness,
    "tool_choice": tool_choice,
    "chart_schema": chart_schema,
    "refusal": refusal,
    "budget": budget,
}


def score_case(case, response, corpus):
    """Score one response. Returns (scores dict, passed bool)."""
    scores = {}
    for name, fn in SCORERS.items():
        val = fn(case, response, corpus)
        if val is not None:
            scores[name] = round(val, 4)
    passed = all(v >= PASS_EPS for v in scores.values())
    return scores, passed
