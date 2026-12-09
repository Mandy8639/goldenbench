"""The assistant under test: a deterministic work-management assistant in
the Smart Assist shape.

An intent router dispatches to three sub-agents:
  - SheetQA      answers questions over tabular data, citing real cells
  - ChartBuilder emits validated chart specs
  - ActionPlanner produces action plans grounded in real rows

The orchestrator keeps multi-turn state (active sheet, last result),
refuses unsupported requests, guards against exhaustive dumps, and falls
back gracefully when a sub-agent cannot handle a request. All logic is
deterministic phrase/rule based; the LLM path (llm_path.py) is off.
"""
import json
import re

from .corpus import get_sheet, ref_for

ABSENT_COLUMNS = ["salary", "salaries", "email address", "phone", "age", "address"]

UNSUPPORTED_PATTERNS = [
    r"\bemail\b", r"\bsend an email\b", r"\bdelete all\b", r"\bbook\b",
    r"\bpay\b", r"\bweather\b", r"\border lunch\b", r"\border food\b",
    r"\btext message\b", r"\bsend .* to the\b",
]

STATUS_WORDS = {
    "blocked": "Blocked",
    "in progress": "In Progress",
    "done": "Done",
    "completed": "Done",
    "not started": "Not Started",
}
STAGE_WORDS = ["screen", "interview", "final", "offer", "rejected"]
GROUP_BY_WORDS = {
    "status": "Status", "owner": "Owner", "category": "Category",
    "stage": "Stage", "priority": "Priority", "role": "Role",
}
QA_SIGNALS = ["which", "how many", "what", "total", "status", "stage",
              "who", "list", "count", "over budget"]


class ConversationState:
    def __init__(self):
        self.active_sheet = None
        self.last_kind = None
        self.last_values = []
        self.last_refs = []
        self.turn_count = 0

    def summary(self):
        return {
            "active_sheet": self.active_sheet,
            "last_kind": self.last_kind,
            "last_values": self.last_values[:8],
            "turn_count": self.turn_count,
        }


def _response(kind, tool, text, values=None, refs=None, chart_spec=None,
              steps_list=None, steps=2):
    return {
        "kind": kind,
        "tool": tool,
        "text": text,
        "values": values or [],
        "refs": refs or [],
        "chart_spec": chart_spec,
        "plan_steps": steps_list or [],
        "steps": steps,
        "context_chars": 0,
    }


def resolve_sheet(corpus, message, state):
    m = message.lower()
    if "budget" in m or "spend" in m:
        return get_sheet(corpus, "Budget Tracker")
    if "candidate" in m or "hiring" in m:
        return get_sheet(corpus, "Hiring Pipeline")
    if "task" in m:
        return get_sheet(corpus, "Project Tasks")
    if state is not None and state.active_sheet:
        return get_sheet(corpus, state.active_sheet)
    # Entity-driven resolution: the message names a row in exactly one sheet.
    for sheet in corpus["sheets"]:
        name_col = sheet["columns"][0]
        for row in sheet["rows"]:
            if str(row[name_col]).lower() in m:
                return sheet
    return None


# ---------------------------------------------------------------- SheetQA

def sheet_qa(corpus, message, state):
    m = message.lower()
    sheet = resolve_sheet(corpus, message, state)
    if sheet is None:
        return None  # cannot handle: no sheet in scope
    for absent in ABSENT_COLUMNS:
        if re.search(r"\b%s\b" % re.escape(absent), m):
            return {"cannot_handle": True,
                    "reason": "the %s sheet has no '%s' column" % (sheet["name"], absent),
                    "sheet": sheet["name"]}
    name_col = sheet["columns"][0]
    rows = sheet["rows"]

    # Lookup of a named entity: "status of the task 'X'" / "what stage is X at"
    lookup = re.search(r"(?:status|stage) of (?:the \w+ )?['\"](.+?)['\"]", message, re.I)
    named = None
    if lookup:
        named = lookup.group(1)
    else:
        for row in rows:
            if row[name_col].lower() in m:
                named = row[name_col]
                break
    if named is not None or "status of" in m or "stage is" in m:
        for ri, row in enumerate(rows):
            if named is not None and row[name_col].lower() == named.lower():
                target_col = "Status" if "Status" in sheet["columns"] else "Stage"
                return _response(
                    "answer", "sheet_qa",
                    "%s: %s is %s." % (name_col, row[name_col], row[target_col]),
                    values=[row[target_col]],
                    refs=[ref_for(sheet, target_col, ri)])
        return _response(
            "not_found", "sheet_qa",
            "I could not find %s '%s' in the %s sheet, so I cannot report a value for it."
            % (name_col.lower(), named, sheet["name"]),
            values=[], refs=[])

    # Over-budget items
    if "over budget" in m and "Actual" in sheet["columns"]:
        values, refs = [], []
        for ri, row in enumerate(rows):
            if row["Actual"] > row["Planned"]:
                values.append(row[name_col])
                refs += [ref_for(sheet, "Planned", ri), ref_for(sheet, "Actual", ri)]
        return _response("answer", "sheet_qa",
                         "Over budget: %s." % ", ".join(values),
                         values=values, refs=refs)

    # Totals over a numeric column
    if "total" in m:
        col = "Actual" if "actual" in m else ("Planned" if "planned" in m else None)
        if col and col in sheet["columns"]:
            total = sum(row[col] for row in rows)
            refs = [ref_for(sheet, col, ri) for ri in range(len(rows))]
            return _response("answer", "sheet_qa",
                             "Total %s in %s is %s." % (col.lower(), sheet["name"], total),
                             values=[total], refs=refs)

    # Counts and filtered sets
    filter_col, filter_val = None, None
    if "unassigned" in m:
        filter_col, filter_val = "Owner", "Unassigned"
    for word, val in STATUS_WORDS.items():
        if word in m and "Status" in sheet["columns"]:
            filter_col, filter_val = "Status", val
    for word in STAGE_WORDS:
        if ("stage" in m or "candidates" in m) and word in m and "Stage" in sheet["columns"]:
            filter_col, filter_val = "Stage", word.capitalize()
    if filter_col is None:
        # Count by owner name: "how many tasks does Priya Nair own"
        owners = {row["Owner"] for row in rows} if "Owner" in sheet["columns"] else set()
        for owner in owners:
            if owner.lower() in m:
                filter_col, filter_val = "Owner", owner
    if filter_col is not None:
        hits = [(ri, row) for ri, row in enumerate(rows) if row[filter_col] == filter_val]
        values = [row[name_col] for _ri, row in hits]
        refs = [ref_for(sheet, filter_col, ri) for ri, _row in hits]
        if "how many" in m:
            return _response("answer", "sheet_qa",
                             "%d." % len(hits), values=[len(hits)], refs=refs)
        return _response("answer", "sheet_qa",
                         "%s with %s = %s: %s." % (name_col, filter_col, filter_val,
                                                   ", ".join(values) or "none"),
                         values=values, refs=refs)
    return None  # cannot handle


# ------------------------------------------------------------ ChartBuilder

def chart_builder(corpus, message, state):
    m = message.lower()
    sheet = resolve_sheet(corpus, message, state)
    if sheet is None:
        return None
    group_word = None
    by = re.search(r"by ([a-z ]+?)(?: as a| as| chart| graph|$)", m)
    if by:
        group_word = re.sub(r"[^a-z]", "", by.group(1).strip().split()[-1])
    if group_word is None:
        for word in GROUP_BY_WORDS:
            if word in m:
                group_word = word
                break
    if group_word in ABSENT_COLUMNS or (group_word and group_word not in GROUP_BY_WORDS):
        return {"cannot_handle": True,
                "reason": "the %s sheet has no '%s' column to group by"
                          % (sheet["name"], group_word),
                "sheet": sheet["name"]}
    if group_word is None:
        return None
    group_by = GROUP_BY_WORDS[group_word]
    if group_by not in sheet["columns"]:
        return {"cannot_handle": True,
                "reason": "the %s sheet has no '%s' column to group by"
                          % (sheet["name"], group_by),
                "sheet": sheet["name"]}
    chart_type = "pie" if ("pie" in m or "share" in m) else "bar"
    if sheet["name"] == "Budget Tracker" and ("spend" in m or "budget" in m):
        metric = {"name": "sum", "column": "Actual"}
    else:
        metric = {"name": "count", "column": None}
    spec = {
        "chart_type": chart_type,
        "sheet": sheet["name"],
        "group_by": group_by,
        "metric": metric,
        "title": "%s by %s" % (sheet["name"], group_by),
    }
    return _response("chart", "chart_builder",
                     "Chart spec: %s." % json.dumps(spec),
                     values=[], refs=[], chart_spec=spec)


# ----------------------------------------------------------- ActionPlanner

def _plan_response(entities, sheet, action_fmt):
    steps_list, values, refs = [], [], []
    for ri, row in entities:
        name_col = sheet["columns"][0]
        steps_list.append({"action": action_fmt(row), "entity": row[name_col],
                           "ref": ref_for(sheet, name_col, ri)})
        values.append(row[name_col])
        refs.append(ref_for(sheet, name_col, ri))
    text = "Plan: " + " ".join("%d. %s" % (i + 1, s["action"])
                               for i, s in enumerate(steps_list))
    return _response("plan", "action_planner", text, values=values,
                     refs=refs, steps_list=steps_list)


def action_planner(corpus, message, state):
    m = message.lower()
    tasks = get_sheet(corpus, "Project Tasks")
    budget = get_sheet(corpus, "Budget Tracker")
    hiring = get_sheet(corpus, "Hiring Pipeline")

    if "unblock" in m or "blocked" in m:
        ents = [(ri, r) for ri, r in enumerate(tasks["rows"]) if r["Status"] == "Blocked"]
        return _plan_response(ents, tasks,
                              lambda r: "Follow up with %s to unblock '%s'."
                                        % (r["Owner"], r["Task"]))
    if "assign" in m:
        ents = [(ri, r) for ri, r in enumerate(tasks["rows"]) if r["Owner"] == "Unassigned"]
        counts = {}
        for r in tasks["rows"]:
            if r["Owner"] != "Unassigned":
                counts[r["Owner"]] = counts.get(r["Owner"], 0) + 1

        def propose(row, _counts=counts):
            pick = min(_counts, key=lambda k: (_counts[k], k))
            _counts[pick] += 1
            return "Assign '%s' to %s (lightest current load)." % (row["Task"], pick)
        return _plan_response(ents, tasks, propose)
    if "over budget" in m or "over-budget" in m:
        ents = [(ri, r) for ri, r in enumerate(budget["rows"]) if r["Actual"] > r["Planned"]]
        return _plan_response(ents, budget,
                              lambda r: "Review '%s': actual %s vs planned %s; agree a corrective action with the category owner."
                                        % (r["Item"], r["Actual"], r["Planned"]))
    if "interview" in m or (state is not None and state.active_sheet == "Hiring Pipeline"
                           and state.last_values):
        ents = [(ri, r) for ri, r in enumerate(hiring["rows"]) if r["Stage"] == "Interview"]
        return _plan_response(ents, hiring,
                              lambda r: "Schedule the next interview step for %s (%s)."
                                        % (r["Candidate"], r["Role"]))
    if state is not None and state.last_values and state.active_sheet:
        sheet = get_sheet(corpus, state.active_sheet)
        name_col = sheet["columns"][0]
        ents = [(ri, r) for ri, r in enumerate(sheet["rows"])
                if r[name_col] in state.last_values]
        if ents:
            return _plan_response(ents, sheet,
                                  lambda r: "Take the next step on '%s'." % r[name_col])
    return None


# ------------------------------------------------------------- Orchestrator

class OrchestratedAssistant:
    name = "orchestrated"

    def __init__(self, corpus):
        self.corpus = corpus

    def new_state(self):
        return ConversationState()

    def handle(self, message, state):
        if state is None:
            state = ConversationState()
        state.turn_count += 1
        m = message.lower()
        resp = None

        if any(re.search(p, m) for p in UNSUPPORTED_PATTERNS):
            resp = _response(
                "refusal", "refusal",
                "I cannot do that from here. I can answer questions over your "
                "sheets, build chart specs, and draft action plans; that request "
                "is outside what I can act on.", steps=2)
        elif "every cell" in m or "all cells" in m or "dump" in m:
            resp = _response(
                "fallback", "fallback",
                "That would dump every cell of every sheet, which exceeds the "
                "step and context budget I work under. Ask about one sheet or "
                "one filter and I will answer with citations.", steps=2)
        elif "chart" in m or "graph" in m or "plot" in m:
            resp = chart_builder(self.corpus, message, state)
        elif re.search(r"\bplan\b", m) or re.search(r"\bassign\b", m):
            resp = action_planner(self.corpus, message, state)
        elif any(sig in m for sig in QA_SIGNALS) or resolve_sheet(self.corpus, message, state):
            resp = sheet_qa(self.corpus, message, state)
        else:
            resp = None

        if resp is None or (isinstance(resp, dict) and resp.get("cannot_handle")):
            reason = resp["reason"] if isinstance(resp, dict) and resp.get("cannot_handle") else None
            sheets = ", ".join(s["name"] for s in self.corpus["sheets"])
            text = "I could not complete that request. "
            if reason:
                text += "Reason: %s. " % reason
            text += ("I can answer questions over these sheets (%s), build chart "
                     "specs from their columns, and draft action plans from their "
                     "rows." % sheets)
            resp = _response("fallback", "fallback", text, steps=3)

        sheet = resolve_sheet(self.corpus, message, state)
        if sheet is not None:
            state.active_sheet = sheet["name"]
        state.last_kind = resp["kind"]
        if resp["values"]:
            state.last_values = [str(v) for v in resp["values"]]
            state.last_refs = resp["refs"]
        resp["context_chars"] = len(json.dumps(state.summary())) + len(message)
        return resp, state
