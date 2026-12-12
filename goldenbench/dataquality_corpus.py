"""Synthetic contributor-label corpus for the data quality pack.

A fictional frontier lab commissioned a benchmark of expert-labeled
items in a neutral professional-reasoning domain. This module builds
that engagement deterministically from a seed: 60 items whose correct
answers are computed by construction, 12 synthetic contributors with
planted quality profiles, and a label set in which each item is
labeled by 4 contributors on a fixed rotation.

The rotation interleaves the planted profiles so that no item draws
more than one planted-bad labeler (the near-random contributor or the
spammer). That is a deliberate v1 design choice, stated here rather
than hidden: it keeps the raw majority vote competitive, so the
cleaning pipeline has to earn its improvement on the careless labels
and on the items where a bad labeler does land, instead of winning by
construction against stacked items.

Planted profiles:
- 8 reliable contributors (planted accuracy 0.92 to 0.95). When wrong,
  they pick uniformly among the distractors.
- 2 careless contributors (planted accuracy 0.76 and 0.78). When
  wrong, they pick the distractor next to the correct option 60
  percent of the time, which mimics off-by-one and misread-question
  errors.
- 1 near-random contributor, who labels uniformly at random.
- 1 spammer, who always picks the first listed option, whatever the
  item says.

Half of the items (the even-indexed ones) are designated gold-seeded:
they are interleaved through the set exactly like the others, and the
engine measures each contributor's accuracy on the gold-seeded items
they labeled. The full gold truth for all 60 items lives in the truth
file (eval/dataquality_truth.json) and is used only to score the
delivery, never by the cleaning rules themselves, except where a rule
is explicitly defined over gold-seeded items (contributor accuracy).

Everything here is invented: the lab, the contributors, the items, and
the labels. No real lab, benchmark, or contributor data is involved,
and the pack implies no affiliation with any lab or employer.
"""

import random

VERSION = "1.0.0"
SEED = 20261281
ITEM_COUNT = 60
LABELS_PER_ITEM = 4
LAB_NAME = "a fictional frontier lab"

CODENAMES = [
    "Atlas", "Beacon", "Cobalt", "Harbor", "Juniper", "Kestrel",
    "Linden", "Mosaic", "Northfield", "Onyx", "Prairie", "Quartz",
]

# Roster order is the assignment rotation order. The planted profiles
# are interleaved on purpose (see the module docstring): positions 2
# and 8 are careless, position 5 is near-random, position 10 is the
# spammer, the rest are reliable.
CONTRIBUTORS = [
    ("C01", "Amara O.", "reliable", 0.95),
    ("C02", "Ben K.", "reliable", 0.94),
    ("C03", "Dana P.", "careless", 0.78),
    ("C04", "Priya S.", "reliable", 0.93),
    ("C05", "Tomas R.", "reliable", 0.95),
    ("C06", "Omar F.", "random", 0.25),
    ("C07", "Ingrid L.", "reliable", 0.92),
    ("C08", "Marcus W.", "reliable", 0.94),
    ("C09", "Ruth G.", "careless", 0.76),
    ("C10", "Sofia D.", "reliable", 0.93),
    ("C11", "Kyle B.", "spammer", 0.25),
    ("C12", "Kenji T.", "reliable", 0.92),
]

PLANTED_BEHAVIOR = {
    "reliable": "answers correctly with the planted probability; errors are uniform over distractors",
    "careless": "answers correctly with the planted probability; errors favor the distractor next to the correct option",
    "random": "labels uniformly at random over the four options",
    "spammer": "always picks the first listed option",
}


def _money(n):
    return "$%s" % format(n, ",")


def _clock(minutes):
    hour, minute = divmod(minutes, 60)
    suffix = "AM" if hour < 12 else "PM"
    hour12 = hour % 12 or 12
    return "%d:%02d %s" % (hour12, minute, suffix)


def _finalize(rng, stem, options, gold_index):
    order = list(range(len(options)))
    rng.shuffle(order)
    shuffled = [options[i] for i in order]
    return stem, shuffled, order.index(gold_index)


def _fam_budget(rng):
    while True:
        budget = rng.randrange(4000, 9001, 250)
        units = rng.randint(6, 24)
        price = rng.randrange(45, 181, 5)
        fee = rng.randrange(50, 401, 25)
        spent = units * price + fee
        left = budget - spent
        options = [left, budget - units * price,
                   budget - (units + 1) * price - fee,
                   budget - units * price + fee]
        if left > 0 and min(options) > 0 and len(set(options)) == 4:
            break
    stem = ("A project has a budget of %s. The plan buys %d software "
            "licenses at %s each and pays a one-time setup fee of %s. "
            "How much of the budget is left unspent?"
            % (_money(budget), units, _money(price), _money(fee)))
    return _finalize(rng, stem, [_money(o) for o in options], 0)


def _fam_schedule(rng):
    start = rng.choice([480, 510, 540, 555, 600, 780, 870])
    first = rng.choice([30, 45, 60, 90])
    pause = rng.choice([10, 15, 20])
    second = rng.choice([30, 45, 60])
    end = start + first + pause + second
    options = [end, end - pause, start + pause + second, end + 10]
    stem = ("A workshop starts at %s and runs for %d minutes. After a "
            "%d minute break, a second session runs for %d minutes. At "
            "what time does the second session end?"
            % (_clock(start), first, pause, second))
    return _finalize(rng, stem, [_clock(o) for o in options], 0)


def _fam_percent(rng):
    while True:
        base = rng.choice([100, 150, 200, 250, 300, 400])
        pct = rng.choice([10, 20, 25, 40, 50])
        if pct == 25 and base % 4 != 0:
            continue
        up = rng.random() < 0.5
        new = base * (100 + pct) // 100 if up else base * (100 - pct) // 100
        wrong_base = int(abs(new - base) / new * 100 + 0.5)
        third = pct - 10 if pct >= 20 else pct + 15
        options = [pct, wrong_base, pct + 10, third]
        if len(set(options)) == 4 and min(options) > 0:
            break
    if up:
        stem = ("A team's monthly signups grew from %d to %d. By what "
                "percent did signups grow?" % (base, new))
    else:
        stem = ("A team's monthly signups fell from %d to %d. By what "
                "percent did signups fall?" % (base, new))
    return _finalize(rng, stem, ["%d%%" % o for o in options], 0)


def _fam_order(rng):
    names = rng.sample(CODENAMES, 4)
    order = names[:]
    rng.shuffle(order)
    statements = ["%s finished immediately before %s."
                  % (order[i], order[i + 1]) for i in range(3)]
    rng.shuffle(statements)
    position = rng.choice([1, 2, 3, 4])
    stem = ("Four pilot projects, %s, %s, %s and %s, finished a review "
            "round in some order. The review log records: %s Which "
            "project finished in position %d?"
            % (names[0], names[1], names[2], names[3],
               " ".join(statements), position))
    return _finalize(rng, stem, names, names.index(order[position - 1]))


def _fam_policy(rng):
    if rng.random() < 0.5:
        policy = ("Company expense policy: amounts up to $200 are "
                  "approved automatically. Amounts over $200 and up to "
                  "$1,000 need a team manager's approval. Amounts over "
                  "$1,000 need a director's approval. Contractors may "
                  "not submit expenses, and a contractor's expense is "
                  "rejected.")
        options = ["Approved automatically",
                   "Needs a team manager's approval",
                   "Needs a director's approval",
                   "Rejected"]
        if rng.random() < 0.25:
            amount = rng.choice([rng.randint(25, 200),
                                 rng.randrange(225, 1001, 25),
                                 rng.randrange(1050, 5001, 50)])
            stem = (policy + " A contractor submits an expense of %s. "
                    "What does the policy say happens?"
                    % _money(amount))
            gold = 3
        else:
            band = rng.choice([0, 1, 2])
            amount = [rng.randint(25, 200),
                      rng.randrange(225, 1001, 25),
                      rng.randrange(1050, 5001, 50)][band]
            stem = (policy + " An employee submits an expense of %s. "
                    "What does the policy say happens?"
                    % _money(amount))
            gold = band
        return _finalize(rng, stem, options, gold)
    policy = ("System access policy: read access is granted by the "
              "team lead alone. Write access needs the team lead and a "
              "security review. Admin access needs a security review "
              "and a vice president's sign-off.")
    level = rng.choice(["read", "write", "admin"])
    options = ["Team lead alone",
               "Team lead plus security review",
               "Security review plus vice president sign-off",
               "No approval path exists"]
    gold = {"read": 0, "write": 1, "admin": 2}[level]
    stem = (policy + " An engineer requests %s access to the reporting "
            "system. Which approval path does the policy require?"
            % level)
    return _finalize(rng, stem, options, gold)


def _fam_table(rng):
    if rng.random() < 0.5:
        while True:
            vals = [rng.randint(60, 240) for _ in range(4)]
            if vals[0] != vals[3]:
                break
        total = sum(vals)
        options = [total, total - vals[0], total - vals[3], total + 25]
        stem = ("A support team resolved tickets by quarter: Q1: %d, "
                "Q2: %d, Q3: %d, Q4: %d. How many tickets did the team "
                "resolve across the whole year?"
                % (vals[0], vals[1], vals[2], vals[3]))
        return _finalize(rng, stem, [str(o) for o in options], 0)
    while True:
        vals = [rng.randint(60, 240) for _ in range(4)]
        diffs = [vals[i + 1] - vals[i] for i in range(3)]
        if diffs.count(max(diffs)) == 1:
            break
    gold_quarter = diffs.index(max(diffs)) + 2
    stem = ("A support team resolved tickets by quarter: Q1: %d, Q2: "
            "%d, Q3: %d, Q4: %d. In which quarter did the count grow "
            "the most compared with the quarter before it?"
            % (vals[0], vals[1], vals[2], vals[3]))
    return _finalize(rng, stem, ["Q1", "Q2", "Q3", "Q4"],
                     gold_quarter - 1)


FAMILIES = [
    ("budget_remainder", _fam_budget),
    ("schedule_end", _fam_schedule),
    ("percent_change", _fam_percent),
    ("order_logic", _fam_order),
    ("policy_classify", _fam_policy),
    ("table_reading", _fam_table),
]


def _draw_label(rng, profile, gold_index):
    kind, accuracy = profile[2], profile[3]
    if kind == "spammer":
        return 0
    if kind == "random":
        return rng.randrange(4)
    if rng.random() < accuracy:
        return gold_index
    distractors = [i for i in range(4) if i != gold_index]
    if kind == "careless" and rng.random() < 0.6:
        return (gold_index + 1) % 4
    return rng.choice(distractors)


def build_dataquality_dataset():
    """Return (corpus, truth). The corpus carries items, the roster,
    and the contributed labels, with no answers. The truth carries the
    gold answer for every item, the gold-seeded item ids, and the
    planted profile of every contributor."""
    rng = random.Random(SEED)
    items = []
    gold = {}
    for i in range(ITEM_COUNT):
        family_name, family_fn = FAMILIES[i % len(FAMILIES)]
        stem, options, gold_index = family_fn(rng)
        item_id = "DQ-%03d" % (i + 1)
        items.append({
            "id": item_id,
            "family": family_name,
            "stem": stem,
            "options": options,
        })
        gold[item_id] = gold_index

    roster = [c[0] for c in CONTRIBUTORS]
    labels = []
    for i, item in enumerate(items):
        for slot in range(LABELS_PER_ITEM):
            contributor = CONTRIBUTORS[(i + slot) % len(CONTRIBUTORS)]
            choice = _draw_label(rng, contributor, gold[item["id"]])
            labels.append({
                "item_id": item["id"],
                "contributor_id": contributor[0],
                "choice": choice,
            })

    gold_seeded = [item["id"] for i, item in enumerate(items)
                   if i % 2 == 0]
    corpus = {
        "dataset": "dataquality",
        "client": LAB_NAME,
        "version": VERSION,
        "seed": SEED,
        "synthetic": True,
        "note": (
            "Synthetic engagement data for a fictional frontier lab: "
            "60 professional-reasoning items labeled by 12 invented "
            "contributors with planted quality profiles. No real "
            "lab, benchmark, or contributor data is involved."
        ),
        "items": items,
        "contributors": [{"id": c[0], "name": c[1]}
                         for c in CONTRIBUTORS],
        "labels": labels,
    }
    truth = {
        "version": VERSION,
        "note": (
            "Frozen truth for the data quality pack, authored with "
            "the corpus and hash-locked before the cleaning engine "
            "was written. Gold answers are correct by construction: "
            "each item generator computes its answer from the same "
            "parameters it prints in the stem."
        ),
        "gold": gold,
        "gold_seeded_item_ids": gold_seeded,
        "planted_profiles": {
            c[0]: {
                "planted_class": c[2],
                "planted_accuracy": c[3],
                "planted_behavior": PLANTED_BEHAVIOR[c[2]],
            } for c in CONTRIBUTORS
        },
        "planted_bad_ids": [c[0] for c in CONTRIBUTORS
                            if c[2] in ("random", "spammer")],
    }
    return corpus, truth


def assignment_for(item_index):
    """Contributor ids labeling the item at the given 0-based index."""
    return [CONTRIBUTORS[(item_index + slot) % len(CONTRIBUTORS)][0]
            for slot in range(LABELS_PER_ITEM)]
