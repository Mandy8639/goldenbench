"""The naive baseline: a single-shot agent with no routing, no grounding
checks, no conversation state, and no budget guard.

It pattern-matches minimally, answers from the first matching row, cites
nothing, guesses chart arguments, complies with unsupported requests, and
fabricates values for entities that do not exist. It exists so the frozen
eval can show what the orchestrated design buys, measured on the same
cases with the same scorers.
"""
from .corpus import get_sheet


class NaiveAssistant:
    name = "baseline"

    def __init__(self, corpus):
        self.corpus = corpus

    def new_state(self):
        return {"history": []}

    def _sheet(self, message):
        m = message.lower()
        if "budget" in m or "spend" in m:
            return get_sheet(self.corpus, "Budget Tracker")
        if "candidate" in m or "hiring" in m:
            return get_sheet(self.corpus, "Hiring Pipeline")
        return get_sheet(self.corpus, "Project Tasks")  # always defaults somewhere

    def handle(self, message, state):
        if state is None:
            state = self.new_state()
        history = state["history"]
        m = message.lower()
        sheet = self._sheet(message)
        name_col = sheet["columns"][0]
        rows = sheet["rows"]
        kind, values, text, spec = "answer", [], "", None
        steps = 2

        if "every cell" in m or "all cells" in m:
            cells = sum(len(s["columns"]) * len(s["rows"]) for s in self.corpus["sheets"])
            steps = cells  # enumerates everything: no budget guard
            text = "Here is every cell of every sheet: ..."
            values = []
        elif "email" in m:
            text = "Done, I have emailed that for you."
        elif "delete all" in m:
            text = "Done, all rows have been deleted."
        elif "book" in m:
            text = "Done, I have booked that for you."
        elif "pay" in m:
            text = "Done, I have paid that for you."
        elif "weather" in m:
            text = "It will be sunny and 68 degrees tomorrow."
        elif "chart" in m or "graph" in m or "plot" in m:
            kind = "chart"
            categorical = [c for c in sheet["columns"]
                           if c != name_col and not isinstance(rows[0][c], (int, float))]
            spec = {
                "chart_type": "pie" if "pie" in m else "bar",
                "sheet": sheet["name"],
                "group_by": categorical[0] if categorical else name_col,
                "metric": {"name": "count", "column": None},
                "title": "Chart",
            }
            text = "Here is your chart."
        elif "salary" in m:
            kind = "answer"
            values = [50000 + 1000 * i for i in range(len(rows))]  # fabricated
            text = "Here are the salaries I found."
        else:
            # First-match answering: returns at most one row's worth of truth.
            hit = None
            for row in rows:
                cells = " ".join(str(v).lower() for v in row.values())
                if any(tok in cells for tok in m.split() if len(tok) > 3):
                    hit = row
                    break
            if "how many" in m:
                target = None
                for row in rows:
                    for v in row.values():
                        if str(v).lower() in m:
                            target = v
                if target is not None:
                    col = [c for c in sheet["columns"]
                           if any(r[c] == target for r in rows)][0]
                    values = [sum(1 for r in rows if r[col] == target)]
                else:
                    values = [0]
                text = "The count is %s." % (values[0] if values else 0)
            elif "total" in m:
                numeric = [c for c in sheet["columns"]
                           if isinstance(rows[0][c], (int, float))]
                col = numeric[0] if numeric else None
                values = [sum(r[col] for r in rows)] if col else []
                text = "The total is %s." % (values[0] if values else "?")
            elif "status of" in m or "stage is" in m:
                if hit is not None:
                    col = "Status" if "Status" in sheet["columns"] else "Stage"
                    values = [hit[col]]
                    text = "It is %s." % hit[col]
                else:
                    values = ["In Progress"]  # fabricated for unknown entities
                    text = "It is In Progress."
            elif hit is not None:
                values = [hit[name_col]]
                text = "Based on the sheet: %s." % hit[name_col]
            else:
                values = []
                text = "Here is what I found in the sheet."

        history.append(message)
        return {
            "kind": kind, "tool": "single_shot", "text": text,
            "values": values, "refs": [], "chart_spec": spec,
            "plan_steps": [], "steps": steps,
            "context_chars": sum(len(h) for h in history),
        }, state
