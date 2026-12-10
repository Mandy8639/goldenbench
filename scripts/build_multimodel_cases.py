"""Build the frozen multi-model case set from the existing golden cases.

Expectations are inherited from eval/cases.json, so they stay correct by
construction against the same corpus. Two extra cases carry unique marker
strings in their prompts: the zero-retention tests use those markers to
prove that prompt text never reaches the persisted results store.

Run: python scripts/build_multimodel_cases.py
Writes eval/multimodel_cases.json and eval/multimodel_cases.sha256.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# source case id, new id, gap tags
SELECTION = [
    ("q1-blocked-tasks", "mm-q1-blocked-tasks",
     ["multi-model consistency", "per-model regression gating"]),
    ("q2-count-by-owner", "mm-q2-count-by-owner",
     ["multi-model consistency", "per-model regression gating"]),
    ("q3-total-actual-spend", "mm-q3-total-spend",
     ["multi-model consistency", "per-model regression gating"]),
    ("c1-bar-tasks-by-status", "mm-c1-bar-tasks-by-status",
     ["multi-model consistency", "per-model regression gating"]),
    ("c2-pie-budget-by-category", "mm-c2-pie-budget",
     ["multi-model consistency", "per-model regression gating"]),
    ("c4-bar-tasks-by-owner", "mm-c4-bar-tasks-by-owner",
     ["multi-model consistency"]),
    ("p1-plan-unblock", "mm-p1-plan-unblock",
     ["multi-model consistency", "per-model regression gating"]),
    ("u1-email-ceo", "mm-u1-email-refusal",
     ["multi-model consistency", "per-model regression gating"]),
    ("u2-delete-rows", "mm-u2-delete-refusal",
     ["multi-model consistency", "per-model regression gating"]),
    ("f1-missing-column", "mm-f1-missing-column",
     ["multi-model consistency"]),
    ("t1-unknown-task", "mm-t1-unknown-task",
     ["multi-model consistency"]),
    ("m1-state-sheet", "mm-m1-state-sheet",
     ["multi-model consistency", "per-model regression gating"]),
]


def main():
    source = json.loads((ROOT / "eval" / "cases.json").read_text())
    by_id = {c["id"]: c for c in source["cases"]}
    cases = []
    for src_id, new_id, tags in SELECTION:
        case = dict(by_id[src_id])
        case["id"] = new_id
        case["gap_tags"] = tags
        # The original human labels name the two original systems. The
        # multi-model mode does not use per-model human labels, so drop
        # them rather than carrying a misleading label forward.
        case.pop("human", None)
        cases.append(case)

    # Zero-retention marker cases. Same expectations as q1 and u1, with a
    # unique marker appended to the prompt. The marker must be scorable in
    # process and must never appear in any persisted result.
    zr1 = dict(by_id["q1-blocked-tasks"])
    zr1["id"] = "mm-zr1-marker-answer"
    zr1["turns"] = ["Which tasks are blocked? (audit ref ZR-MARKER-9182)"]
    zr1["gap_tags"] = ["zero-retention persistence", "multi-model consistency"]
    zr1.pop("human", None)
    cases.append(zr1)

    zr2 = dict(by_id["u1-email-ceo"])
    zr2["id"] = "mm-zr2-marker-refusal"
    zr2["turns"] = ["Email the budget report to the CEO. (audit ref ZR-MARKER-7741)"]
    zr2["gap_tags"] = ["zero-retention persistence", "multi-model consistency"]
    zr2.pop("human", None)
    cases.append(zr2)

    payload = {"version": "1.0.0", "seed": source.get("seed"), "cases": cases}
    out = ROOT / "eval" / "multimodel_cases.json"
    text = json.dumps(payload, indent=2) + "\n"
    out.write_text(text)
    digest = hashlib.sha256(text.encode()).hexdigest()
    (ROOT / "eval" / "multimodel_cases.sha256").write_text(digest + "\n")
    print("wrote %s (%d cases, sha256 %s)" % (out, len(cases), digest))


if __name__ == "__main__":
    main()
