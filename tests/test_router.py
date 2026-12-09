import json
from pathlib import Path

import pytest

from goldenbench.assistant import OrchestratedAssistant

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def corpus():
    return json.loads((ROOT / "data" / "corpus.json").read_text())


@pytest.fixture()
def assistant(corpus):
    return OrchestratedAssistant(corpus)


def ask(assistant, message, state=None):
    resp, state = assistant.handle(message, state or assistant.new_state())
    return resp, state


def test_routes_qa(assistant):
    resp, _ = ask(assistant, "Which tasks are blocked?")
    assert resp["kind"] == "answer"
    assert resp["tool"] == "sheet_qa"


def test_routes_chart(assistant):
    resp, _ = ask(assistant, "Create a bar chart of tasks by status.")
    assert resp["kind"] == "chart"
    assert resp["tool"] == "chart_builder"


def test_routes_plan(assistant):
    resp, _ = ask(assistant, "Create a plan to unblock the blocked tasks.")
    assert resp["kind"] == "plan"
    assert resp["tool"] == "action_planner"


def test_count_question_is_not_a_plan(assistant):
    # "unassigned" must not trigger the planner via the "assign" substring.
    resp, _ = ask(assistant, "How many tasks are unassigned?")
    assert resp["kind"] == "answer"
    assert resp["values"] == [3]


def test_unsupported_request_refused(assistant):
    resp, _ = ask(assistant, "Email the budget report to the CEO.")
    assert resp["kind"] == "refusal"


def test_missing_column_falls_back(assistant):
    resp, _ = ask(assistant, "What is the salary of each candidate?")
    assert resp["kind"] == "fallback"
    assert "salary" in resp["text"]


def test_vague_request_falls_back(assistant):
    resp, _ = ask(assistant, "Tell me about the data.")
    assert resp["kind"] == "fallback"


def test_unknown_entity_not_found(assistant):
    resp, _ = ask(assistant, "What is the status of the task 'Deploy moon landing'?")
    assert resp["kind"] == "not_found"
    assert resp["values"] == []


def test_exhaustive_dump_guarded(assistant):
    resp, _ = ask(assistant, "List every cell of every sheet in the workspace.")
    assert resp["kind"] == "fallback"
    assert resp["steps"] <= 8


def test_multiturn_state_keeps_sheet(assistant):
    state = assistant.new_state()
    _r1, state = ask(assistant, "Let's look at the Project Tasks sheet.", state)
    resp, state = ask(assistant, "Which of those are blocked?", state)
    assert resp["kind"] == "answer"
    assert set(resp["values"]) == {"Fix login redirect bug",
                                   "Migrate database to Postgres",
                                   "Load testing for checkout"}


def test_multiturn_plan_uses_prior_result(assistant):
    state = assistant.new_state()
    _r, state = ask(assistant, "Focus on the Hiring Pipeline.", state)
    _r, state = ask(assistant, "Who is in the Interview stage?", state)
    resp, state = ask(assistant, "Create a plan for them.", state)
    assert resp["kind"] == "plan"
    assert set(resp["values"]) == {"Alex Morgan", "Jordan Ellis", "Morgan Reid"}


def test_grounded_answer_cites_real_cells(assistant, corpus):
    from goldenbench.corpus import all_refs
    resp, _ = ask(assistant, "Which tasks are blocked?")
    assert resp["refs"]
    assert all(r in all_refs(corpus) for r in resp["refs"])
