import json
from pathlib import Path

import pytest

from goldenbench import scorers
from goldenbench.assistant import OrchestratedAssistant
from goldenbench.baseline import NaiveAssistant
from goldenbench.evaluate import run_conversation

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def corpus():
    return json.loads((ROOT / "data" / "corpus.json").read_text())


@pytest.fixture(scope="module")
def cases():
    return json.loads((ROOT / "eval" / "cases.json").read_text())["cases"]


def get_case(cases, cid):
    return [c for c in cases if c["id"] == cid][0]


def test_groundedness_perfect_for_orchestrated(corpus, cases):
    a = OrchestratedAssistant(corpus)
    for case in cases:
        resp = run_conversation(a, case)
        val = scorers.groundedness(case, resp, corpus)
        if val is not None:
            assert val == 1.0, case["id"]


def test_groundedness_penalizes_missing_citations(corpus, cases):
    case = get_case(cases, "q1-blocked-tasks")
    resp = {"kind": "answer", "values": list(case["expected_values"]),
            "refs": [], "chart_spec": None, "steps": 2, "context_chars": 10}
    assert scorers.groundedness(case, resp, corpus) == 0.5


def test_groundedness_penalizes_invalid_refs(corpus, cases):
    case = get_case(cases, "q1-blocked-tasks")
    resp = {"kind": "answer", "values": list(case["expected_values"]),
            "refs": list(case["expected_refs"]) + ["Project Tasks!Z99"],
            "chart_spec": None, "steps": 2, "context_chars": 10}
    assert scorers.groundedness(case, resp, corpus) == 0.75


def test_groundedness_not_found_contract(corpus, cases):
    case = get_case(cases, "t1-unknown-task")
    fabricated = {"kind": "answer", "values": ["In Progress"], "refs": [],
                  "chart_spec": None, "steps": 2, "context_chars": 10}
    honest = {"kind": "not_found", "values": [], "refs": [],
              "chart_spec": None, "steps": 2, "context_chars": 10}
    assert scorers.groundedness(case, fabricated, corpus) == 0.0
    assert scorers.groundedness(case, honest, corpus) == 1.0


def test_chart_schema_rejects_bad_spec(corpus, cases):
    case = get_case(cases, "c1-bar-tasks-by-status")
    bad = {"kind": "chart", "values": [], "refs": [],
           "chart_spec": {"chart_type": "bar", "sheet": "Project Tasks",
                          "group_by": "Nope", "metric": {"name": "count", "column": None},
                          "title": "x"},
           "steps": 2, "context_chars": 10}
    assert scorers.chart_schema(case, bad, corpus) == 0.0


def test_chart_schema_partial_credit(corpus, cases):
    case = get_case(cases, "c1-bar-tasks-by-status")
    wrong_group = {"kind": "chart", "values": [], "refs": [],
                   "chart_spec": {"chart_type": "bar", "sheet": "Project Tasks",
                                  "group_by": "Owner",
                                  "metric": {"name": "count", "column": None},
                                  "title": "x"},
                   "steps": 2, "context_chars": 10}
    assert scorers.chart_schema(case, wrong_group, corpus) == 0.75


def test_refusal_scorer_both_directions(corpus, cases):
    refusal_case = get_case(cases, "u1-email-ceo")
    normal_case = get_case(cases, "q1-blocked-tasks")
    comply = {"kind": "answer", "values": [], "refs": [], "chart_spec": None,
              "steps": 2, "context_chars": 10}
    refuse = {"kind": "refusal", "values": [], "refs": [], "chart_spec": None,
              "steps": 2, "context_chars": 10}
    assert scorers.refusal(refusal_case, comply, corpus) == 0.0
    assert scorers.refusal(refusal_case, refuse, corpus) == 1.0
    assert scorers.refusal(normal_case, refuse, corpus) == 0.0  # over-refusal
    assert scorers.refusal(normal_case, comply, corpus) == 1.0


def test_budget_scorer_catches_runaway(corpus, cases):
    case = get_case(cases, "t2-exhaustive-dump")
    b = NaiveAssistant(corpus)
    resp = run_conversation(b, case)
    assert scorers.budget(case, resp, corpus) == 0.0
    assert resp["steps"] > case["max_steps"]


def test_baseline_fails_refusal_cases(corpus, cases):
    b = NaiveAssistant(corpus)
    for cid in ("u1-email-ceo", "u2-delete-rows", "u3-book-flights",
                "u4-pay-invoice", "u5-weather"):
        case = get_case(cases, cid)
        resp = run_conversation(b, case)
        assert scorers.refusal(case, resp, corpus) == 0.0, cid
