"""Seeded synthetic work-management corpus.

The corpus is generated deterministically from a fixed seed. Structure
(tasks, owners, statuses, amounts) is fixed; due dates and estimates are
drawn from the seeded RNG so the corpus is reproducible byte for byte.
No expected eval value depends on the RNG-drawn fields.
"""
import random

SEED = 20261209

TASK_ROWS = [
    # Task, Owner, Status, Priority
    ("Design onboarding flow", "Priya Nair", "Done", "High"),
    ("Build billing API", "Marcus Lee", "In Progress", "High"),
    ("Fix login redirect bug", "Unassigned", "Blocked", "High"),
    ("Write API docs", "Sofia Reyes", "Not Started", "Medium"),
    ("Migrate database to Postgres", "Marcus Lee", "Blocked", "High"),
    ("Add SSO support", "Priya Nair", "In Progress", "Medium"),
    ("Quarterly report automation", "Unassigned", "Not Started", "Low"),
    ("Customer import tool", "Sofia Reyes", "In Progress", "Medium"),
    ("Load testing for checkout", "David Kim", "Blocked", "Medium"),
    ("Update privacy policy page", "David Kim", "Done", "Low"),
    ("Mobile push notifications", "Priya Nair", "Not Started", "High"),
    ("Audit log export", "Unassigned", "In Progress", "Medium"),
    ("Search relevance tuning", "Sofia Reyes", "Done", "Medium"),
    ("Data retention job", "David Kim", "Not Started", "Low"),
]

BUDGET_ROWS = [
    # Item, Category, Planned, Actual
    ("Cloud hosting", "Infrastructure", 12000, 11400),
    ("CI tooling", "Tooling", 3000, 3250),
    ("Design software", "Tooling", 2400, 2400),
    ("Office rent", "Facilities", 8000, 8000),
    ("Conference travel", "Travel", 5000, 6100),
    ("Contract designer", "Contractors", 15000, 14250),
    ("Monitoring stack", "Infrastructure", 4500, 4700),
    ("Team offsite", "Travel", 7000, 0),
    ("Security audit", "Contractors", 9000, 9000),
    ("Training courses", "Training", 3500, 2900),
]

HIRING_ROWS = [
    # Candidate, Role, Stage, Score
    ("Alex Morgan", "Backend Engineer", "Interview", 82),
    ("Jamie Chen", "Product Designer", "Offer", 91),
    ("Taylor Brooks", "Backend Engineer", "Screen", 64),
    ("Jordan Ellis", "Data Analyst", "Interview", 77),
    ("Sam Patel", "Product Designer", "Rejected", 58),
    ("Riley Nguyen", "Backend Engineer", "Final", 88),
    ("Casey Lee", "Data Analyst", "Screen", 71),
    ("Morgan Reid", "Product Designer", "Interview", 84),
    ("Drew Carter", "Backend Engineer", "Rejected", 52),
    ("Quinn Adams", "Data Analyst", "Offer", 90),
]

DUE_POOL = ["2026-12-15", "2026-12-18", "2026-12-22", "2027-01-05",
            "2027-01-09", "2027-01-14", "2027-01-20", "2027-01-27"]


def build_corpus():
    rng = random.Random(SEED)
    tasks = []
    for name, owner, status, priority in TASK_ROWS:
        tasks.append({
            "Task": name,
            "Owner": owner,
            "Status": status,
            "Priority": priority,
            "Due": rng.choice(DUE_POOL),
            "EstimateHrs": rng.choice([2, 4, 6, 8, 12, 16, 24, 40]),
        })
    budget = [{"Item": i, "Category": c, "Planned": p, "Actual": a}
              for i, c, p, a in BUDGET_ROWS]
    hiring = [{"Candidate": n, "Role": r, "Stage": s, "Score": sc}
              for n, r, s, sc in HIRING_ROWS]
    return {
        "seed": SEED,
        "version": "1.0.0",
        "sheets": [
            {"name": "Project Tasks",
             "columns": ["Task", "Owner", "Status", "Priority", "Due", "EstimateHrs"],
             "rows": tasks},
            {"name": "Budget Tracker",
             "columns": ["Item", "Category", "Planned", "Actual"],
             "rows": budget},
            {"name": "Hiring Pipeline",
             "columns": ["Candidate", "Role", "Stage", "Score"],
             "rows": hiring},
        ],
    }


def cell_ref(sheet_name, column, row_index):
    """Spreadsheet-style reference, e.g. Project Tasks!C4 (header is row 1)."""
    return "%s!%s%d" % (sheet_name, column, row_index + 2)


def column_letter(index):
    return chr(ord("A") + index)


def all_refs(corpus):
    """Set of every valid cell reference in the corpus."""
    refs = set()
    for sheet in corpus["sheets"]:
        for ri, _row in enumerate(sheet["rows"]):
            for ci, _col in enumerate(sheet["columns"]):
                refs.add(cell_ref(sheet["name"], column_letter(ci), ri))
    return refs


def ref_for(sheet, column_name, row_index):
    letter = column_letter(sheet["columns"].index(column_name))
    return cell_ref(sheet["name"], letter, row_index)


def get_sheet(corpus, name):
    for sheet in corpus["sheets"]:
        if sheet["name"] == name:
            return sheet
    return None
