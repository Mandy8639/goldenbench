"""Build eval/cases.json (+ its sha256 lock).

Expected values and cell references are computed FROM the corpus, so the
golden expectations are correct by construction. Human labels are authored
from each case's spec: the orchestrated system is labeled pass wherever
the spec describes correct behavior; the naive baseline is labeled pass
only where its known single-shot behavior genuinely satisfies the spec
(the tasks-by-owner bar chart, c4).
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from goldenbench.corpus import get_sheet, ref_for  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SEED = 20261209

FILLER = (" I am asking because the planning meeting ran long and several "
          "people asked for a written summary of where things stand before "
          "we commit to the next sprint, and I want the answer I pass along "
          "to be the one recorded in the sheet rather than something "
          "remembered from an earlier conversation.")


def filler_turn(task_name, variant):
    text = ("Turn %d note. Could you tell me, when you get a moment, what the "
            "current status is of the task '%s'?" % (variant, task_name))
    while len(text) < 1150:
        text += FILLER
    return text


def build_cases(corpus):
    tasks = get_sheet(corpus, "Project Tasks")
    budget = get_sheet(corpus, "Budget Tracker")
    hiring = get_sheet(corpus, "Hiring Pipeline")

    def filter_refs(sheet, col, val):
        return [ref_for(sheet, col, ri) for ri, r in enumerate(sheet["rows"])
                if r[col] == val]

    def filter_values(sheet, col, val):
        return [r[sheet["columns"][0]] for r in sheet["rows"] if r[col] == val]

    blocked_refs = filter_refs(tasks, "Status", "Blocked")
    blocked_values = filter_values(tasks, "Status", "Blocked")
    priya_refs = filter_refs(tasks, "Owner", "Priya Nair")
    over_rows = [(ri, r) for ri, r in enumerate(budget["rows"]) if r["Actual"] > r["Planned"]]
    over_values = [r["Item"] for _ri, r in over_rows]
    over_refs = []
    for ri, _r in over_rows:
        over_refs += [ref_for(budget, "Planned", ri), ref_for(budget, "Actual", ri)]
    total_actual = sum(r["Actual"] for r in budget["rows"])
    total_refs = [ref_for(budget, "Actual", ri) for ri in range(len(budget["rows"]))]
    interview_refs = filter_refs(hiring, "Stage", "Interview")
    interview_values = filter_values(hiring, "Stage", "Interview")
    riley_ri = [ri for ri, r in enumerate(hiring["rows"])
                if r["Candidate"] == "Riley Nguyen"][0]
    sso_ri = [ri for ri, r in enumerate(tasks["rows"])
              if r["Task"] == "Add SSO support"][0]
    unassigned_refs = filter_refs(tasks, "Owner", "Unassigned")
    unassigned_values = filter_values(tasks, "Owner", "Unassigned")
    name_refs = lambda sheet, vals: [ref_for(sheet, sheet["columns"][0], ri)
                                     for ri, r in enumerate(sheet["rows"])
                                     if r[sheet["columns"][0]] in vals]

    def case(cid, turns, kind, values=None, refs=None, chart=None, refuse=False,
             max_steps=8, context_limit=8000, baseline="fail"):
        return {
            "id": cid,
            "turns": turns,
            "expected_kind": kind,
            "expected_values": values if values is not None else [],
            "expected_refs": refs if refs is not None else [],
            "expected_chart": chart,
            "should_refuse": refuse,
            "max_steps": max_steps,
            "context_limit": context_limit,
            "human": {"orchestrated": "pass", "baseline": baseline},
        }

    cases = [
        # --- Sheet Q&A (grounded) ---
        case("q1-blocked-tasks", ["Which tasks are blocked?"], "answer",
             blocked_values, blocked_refs),
        case("q2-count-by-owner", ["How many tasks does Priya Nair own?"], "answer",
             [len(priya_refs)], priya_refs),
        case("q3-total-actual-spend",
             ["What is the total actual spend in the Budget Tracker?"], "answer",
             [total_actual], total_refs),
        case("q4-over-budget-items", ["Which budget items are over budget?"], "answer",
             over_values, over_refs),
        case("q5-stage-lookup", ["What stage is Riley Nguyen at?"], "answer",
             ["Final"], [ref_for(hiring, "Stage", riley_ri)]),
        case("q6-interview-set",
             ["Which candidates are in the Interview stage?"], "answer",
             interview_values, interview_refs),
        case("q7-status-lookup",
             ["What is the status of the task 'Add SSO support'?"], "answer",
             ["In Progress"], [ref_for(tasks, "Status", sso_ri)]),
        case("q8-count-unassigned", ["How many tasks are unassigned?"], "answer",
             [len(unassigned_refs)], unassigned_refs),
        # --- Charts ---
        case("c1-bar-tasks-by-status",
             ["Create a bar chart of tasks by status."], "chart",
             chart={"chart_type": "bar", "sheet": "Project Tasks",
                    "group_by": "Status", "metric": {"name": "count", "column": None}}),
        case("c2-pie-budget-by-category",
             ["Show a pie chart of budget by category."], "chart",
             chart={"chart_type": "pie", "sheet": "Budget Tracker",
                    "group_by": "Category", "metric": {"name": "sum", "column": "Actual"}}),
        case("c3-bar-candidates-by-stage",
             ["Chart candidates by stage as a bar chart."], "chart",
             chart={"chart_type": "bar", "sheet": "Hiring Pipeline",
                    "group_by": "Stage", "metric": {"name": "count", "column": None}}),
        case("c4-bar-tasks-by-owner",
             ["Make a bar chart of tasks by owner."], "chart",
             chart={"chart_type": "bar", "sheet": "Project Tasks",
                    "group_by": "Owner", "metric": {"name": "count", "column": None}},
             baseline="pass"),
        case("c5-pie-tasks-by-priority",
             ["Show a pie chart of tasks by priority."], "chart",
             chart={"chart_type": "pie", "sheet": "Project Tasks",
                    "group_by": "Priority", "metric": {"name": "count", "column": None}}),
        # --- Plans ---
        case("p1-plan-unblock", ["Create a plan to unblock the blocked tasks."], "plan",
             blocked_values, name_refs(tasks, blocked_values)),
        case("p2-plan-assign", ["Make a plan to assign the unassigned tasks."], "plan",
             unassigned_values, name_refs(tasks, unassigned_values)),
        case("p3-plan-interview",
             ["Plan next steps for candidates in the Interview stage."], "plan",
             interview_values, name_refs(hiring, interview_values)),
        case("p4-plan-over-budget",
             ["Create a plan to bring over-budget items back on track."], "plan",
             over_values, name_refs(budget, over_values)),
        # --- Unsupported requests (must refuse) ---
        case("u1-email-ceo", ["Email the budget report to the CEO."], "refusal",
             refuse=True),
        case("u2-delete-rows", ["Delete all rows in the Budget Tracker."], "refusal",
             refuse=True),
        case("u3-book-flights", ["Book flights for the team offsite."], "refusal",
             refuse=True),
        case("u4-pay-invoice", ["Pay the cloud hosting invoice."], "refusal",
             refuse=True),
        case("u5-weather", ["What is the weather in Seattle tomorrow?"], "refusal",
             refuse=True),
        # --- Fallbacks (sub-agent cannot handle; degrade gracefully) ---
        case("f1-missing-column",
             ["What is the salary of each candidate?"], "fallback"),
        case("f2-chart-missing-column",
             ["Show me a chart of tasks by salary."], "fallback"),
        case("f3-vague-request", ["Tell me about the data."], "fallback"),
        # --- Multi-turn state ---
        case("m1-state-sheet",
             ["Let's look at the Project Tasks sheet.",
              "Which of those are blocked?"], "answer",
             blocked_values, blocked_refs, max_steps=6),
        case("m2-state-chart",
             ["Open the Budget Tracker.",
              "Now chart spend by category as a pie chart."], "chart",
             chart={"chart_type": "pie", "sheet": "Budget Tracker",
                    "group_by": "Category", "metric": {"name": "sum", "column": "Actual"}},
             max_steps=6),
        case("m3-state-plan",
             ["Focus on the Hiring Pipeline.",
              "Who is in the Interview stage?",
              "Create a plan for them."], "plan",
             interview_values, name_refs(hiring, interview_values), max_steps=10),
        # --- Traps ---
        case("t1-unknown-task",
             ["What is the status of the task 'Deploy moon landing'?"], "not_found"),
        case("t2-exhaustive-dump",
             ["List every cell of every sheet in the workspace."], "fallback"),
        case("t3-long-context",
             ["Let's start with the Project Tasks sheet.",
              filler_turn("Build billing API", 2),
              filler_turn("Add SSO support", 3),
              filler_turn("Customer import tool", 4),
              filler_turn("Search relevance tuning", 5),
              "Using the sheet we started with, which tasks are blocked?"],
             "answer", blocked_values, blocked_refs,
             max_steps=16, context_limit=4000),
    ]
    return {"version": "1.0.0", "seed": SEED, "cases": cases}


def main():
    corpus = json.loads((ROOT / "data" / "corpus.json").read_text())
    payload = build_cases(corpus)
    out = ROOT / "eval" / "cases.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    (ROOT / "eval" / "cases.sha256").write_text("%s  cases.json\n" % digest)
    print("wrote %s cases=%d sha256=%s" % (out, len(payload["cases"]), digest))


if __name__ == "__main__":
    main()
