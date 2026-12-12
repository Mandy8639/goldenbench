"""Data quality pack: a contributor data-quality pipeline for a lab
benchmark delivery.

The pack mirrors the delivery half of a forward deployed engagement
with a frontier lab: the lab commissioned a benchmark, expert
contributors labeled the items, and someone has to hand back a
cleaned dataset the lab can trust, with the evidence for why each
label survived. The pipeline here is deterministic: it measures each
contributor against hidden gold-seeded items, quarantines the
contributors who fail, adjudicates every item from the surviving
labels, flags what it cannot resolve for expert review instead of
guessing, and scores the delivery against the frozen truth.

Everything is synthetic. The corpus describes a fictional engagement
(invented lab, invented contributors, invented items) built by
goldenbench/dataquality_corpus.py; the planted contributor profiles
exist so the quarantine can be scored for precision and recall
against known ground truth. No real lab, benchmark, or contributor
data is involved, and the pack implies no affiliation with any lab
or employer.

Files:
- data/dataquality_corpus.json (+ .sha256): the engagement input.
  Items, the contributor roster, and the contributed labels. It
  carries no answers.
- eval/dataquality_truth.json (+ .sha256): the frozen truth. Gold
  answers for all 60 items, the gold-seeded item ids, and the
  planted profile of every contributor. Authored and locked before
  the engine in this file was written.

Method, in the order the pipeline runs it:
1. Contributor gold accuracy: for each contributor, the fraction of
   their labels on gold-seeded items that match gold.
2. Agreement: mean pairwise agreement over contributor pairs that
   share at least one item, plus a pooled Cohen's kappa computed
   from the same pair observations (observed agreement corrected by
   the agreement expected from the pooled label marginals).
3. Quarantine: a contributor is quarantined when their gold
   accuracy falls below 0.60, or when one option makes up at least
   90 percent of their labels (a degenerate distribution, the
   signature of a labeler who is not reading the items). Quarantine
   is the only place gold answers influence the cleaning; every
   other rule works from the labels alone.
4. Adjudication: majority vote among the surviving contributors.
   A tie, or a winner holding less than 60 percent of the surviving
   labels, sends the item to expert review with no delivered label
   rather than a silent guess.
5. Delivery scoring: the cleaned labels and the raw majority vote
   (all contributors, ties broken by roster order) are both scored
   against the full hidden gold truth. The cleaned accuracy counts
   review-flagged items as not correct, which is the conservative
   reading; accuracy over delivered items and coverage are reported
   alongside it.

Known v1 limits, stated plainly:
- Gold accuracy is measured on 10 gold-seeded items per contributor.
  That is enough to separate the planted profiles in this corpus,
  but the confidence interval around any single contributor's score
  is wide; a production version would seed more gold or score
  continuously.
- The quarantine threshold (0.60) and the degenerate-distribution
  threshold (0.90) are fixed constants, not learned. A careless
  contributor above the threshold stays in the pool by design; the
  pack handles their noise through majority vote and review flags,
  and the delivery numbers show the cost.
- The label-noise flags are heuristics: low surviving agreement,
  and gold-seeded items where the raw majority conflicts with gold.
  They flag items for a human; they do not prove an item is noisy,
  and on non-seeded items there is no gold to conflict with, so a
  confidently wrong consensus passes unflagged.
- The assignment rotation interleaves the planted profiles, so no
  item draws more than one planted-bad labeler. Real contributor
  pools are not assigned that kindly; the raw majority baseline here
  is therefore a stronger baseline than a random draw would give.
- Pooled kappa treats every pair observation equally and uses the
  pooled label marginals for the chance term; per-pair kappa
  averaged over pairs would give a slightly different number.

Run: python -m goldenbench.dataquality
Writes results/dataquality.json, docs/dataquality.json, and the
delivery evidence report (results/dataquality_evidence.json
and .md).
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .evaluate import TamperError, sha256_of

ROOT = Path(__file__).resolve().parent.parent
CORPUS_PATH = ROOT / "data" / "dataquality_corpus.json"
TRUTH_PATH = ROOT / "eval" / "dataquality_truth.json"

QUARANTINE_GOLD_ACCURACY = 0.60
DEGENERATE_SHARE = 0.90
REVIEW_MIN_SHARE = 0.60
LOW_AGREEMENT_SHARE = 0.75


def _read_expected_sha(sha_path):
    text = Path(sha_path).read_text().strip()
    return text.split()[0] if text else ""


def verify_dataquality_locks(corpus_path=CORPUS_PATH,
                             truth_path=TRUTH_PATH):
    """Return dict of actual hashes, or raise TamperError on mismatch."""
    actual = {}
    for label, path in (("dataquality_corpus", corpus_path),
                        ("dataquality_truth", truth_path)):
        sha_path = path.with_suffix(".sha256")
        digest = sha256_of(path)
        expected = _read_expected_sha(sha_path)
        if digest != expected:
            raise TamperError(
                "FROZEN EVAL TAMPERED: sha256 mismatch for %s (%s). "
                "Expected %s, got %s. Refusing to run."
                % (label, path, expected, digest))
        actual[label] = digest
    return actual


def load_dataquality_corpus():
    return json.loads(CORPUS_PATH.read_text())


def load_dataquality_truth():
    return json.loads(TRUTH_PATH.read_text())


# ---------------------------------------------------------------------------
# Contributor measurement
# ---------------------------------------------------------------------------
def _labels_by_item(corpus):
    by_item = defaultdict(list)
    for entry in corpus["labels"]:
        by_item[entry["item_id"]].append(
            (entry["contributor_id"], entry["choice"]))
    return by_item


def _labels_by_contributor(corpus):
    by_contributor = defaultdict(list)
    for entry in corpus["labels"]:
        by_contributor[entry["contributor_id"]].append(
            (entry["item_id"], entry["choice"]))
    return by_contributor


def pairwise_agreement(corpus):
    """Pairwise agreement between contributors over shared items.

    Returns the mean agreement over pairs that share at least one
    item, a pooled Cohen's kappa over the same pair observations,
    and the per-contributor mean of their own pair agreements."""
    by_item = _labels_by_item(corpus)
    pair_agree = defaultdict(int)
    pair_total = defaultdict(int)
    observed = 0
    agreed = 0
    marginal = Counter()
    for item_id, pairs in by_item.items():
        for a in range(len(pairs)):
            for b in range(a + 1, len(pairs)):
                key = (pairs[a][0], pairs[b][0])
                pair_total[key] += 1
                observed += 1
                marginal[pairs[a][1]] += 1
                marginal[pairs[b][1]] += 1
                if pairs[a][1] == pairs[b][1]:
                    pair_agree[key] += 1
                    agreed += 1
    pair_rates = {k: pair_agree[k] / pair_total[k] for k in pair_total}
    mean_pairwise = (round(sum(pair_rates.values()) / len(pair_rates), 4)
                     if pair_rates else 0.0)
    po = agreed / observed if observed else 0.0
    total_marginal = sum(marginal.values())
    pe = sum((count / total_marginal) ** 2
             for count in marginal.values()) if total_marginal else 0.0
    kappa = (po - pe) / (1 - pe) if pe < 1 else 0.0
    per_contributor = {}
    for cid in {c["id"] for c in corpus["contributors"]}:
        rates = [rate for (a, b), rate in pair_rates.items()
                 if cid in (a, b)]
        per_contributor[cid] = (round(sum(rates) / len(rates), 4)
                                if rates else None)
    return {
        "mean_pairwise_agreement": mean_pairwise,
        "pooled_kappa": round(kappa, 4),
        "observed_agreement": round(po, 4),
        "expected_agreement": round(pe, 4),
        "pairs_compared": len(pair_rates),
        "pair_observations": observed,
        "per_contributor": per_contributor,
    }


def contributor_stats(corpus, truth, agreement):
    """Per-contributor gold accuracy, label distribution, and the
    quarantine decision with its reasons."""
    gold = truth["gold"]
    seeded = set(truth["gold_seeded_item_ids"])
    by_contributor = _labels_by_contributor(corpus)
    names = {c["id"]: c["name"] for c in corpus["contributors"]}
    stats = []
    for cid in [c["id"] for c in corpus["contributors"]]:
        entries = by_contributor[cid]
        gold_entries = [(i, ch) for i, ch in entries if i in seeded]
        gold_correct = sum(1 for i, ch in gold_entries
                           if ch == gold[i])
        gold_accuracy = (round(gold_correct / len(gold_entries), 4)
                         if gold_entries else None)
        distribution = Counter(ch for _, ch in entries)
        max_share = (max(distribution.values()) / len(entries)
                     if entries else 0.0)
        reasons = []
        if (gold_accuracy is not None
                and gold_accuracy < QUARANTINE_GOLD_ACCURACY):
            reasons.append("gold_accuracy_below_threshold")
        if max_share >= DEGENERATE_SHARE:
            reasons.append("degenerate_label_distribution")
        stats.append({
            "id": cid,
            "name": names[cid],
            "labels": len(entries),
            "gold_items": len(gold_entries),
            "gold_accuracy": gold_accuracy,
            "mean_pairwise_agreement":
                agreement["per_contributor"].get(cid),
            "max_option_share": round(max_share, 4),
            "status": "quarantined" if reasons else "active",
            "quarantine_reasons": reasons,
        })
    return stats


# ---------------------------------------------------------------------------
# Adjudication and delivery
# ---------------------------------------------------------------------------
def _majority(choices_with_order):
    """Winning choice from (roster_index, choice) pairs. Ties go to
    the choice backed by the earliest contributor in roster order.
    Returns (choice, winner_count)."""
    counts = Counter(ch for _, ch in choices_with_order)
    top = max(counts.values())
    tied = [ch for ch, n in counts.items() if n == top]
    if len(tied) == 1:
        return tied[0], top
    earliest = {}
    for roster_index, ch in choices_with_order:
        if ch in tied and ch not in earliest:
            earliest[ch] = roster_index
    return min(earliest, key=earliest.get), top


def adjudicate(corpus, truth, stats):
    """Adjudicate every item and score the delivery against truth.

    Returns (delivery_entries, delivery_metrics, flag_counts)."""
    gold = truth["gold"]
    seeded = set(truth["gold_seeded_item_ids"])
    roster = [c["id"] for c in corpus["contributors"]]
    roster_index = {cid: i for i, cid in enumerate(roster)}
    quarantined = {s["id"] for s in stats
                   if s["status"] == "quarantined"}
    by_item = _labels_by_item(corpus)
    items = {it["id"]: it for it in corpus["items"]}

    entries = []
    flag_counts = Counter()
    raw_correct = 0
    cleaned_correct = 0
    delivered_correct = 0
    delivered = 0
    for item in corpus["items"]:
        item_id = item["id"]
        labels = sorted(by_item[item_id],
                        key=lambda pair: roster_index[pair[0]])
        raw_choice, _ = _majority(
            [(roster_index[cid], ch) for cid, ch in labels])
        if raw_choice == gold[item_id]:
            raw_correct += 1
        surviving = [(cid, ch) for cid, ch in labels
                     if cid not in quarantined]
        excluded = [cid for cid, _ in labels if cid in quarantined]
        counts = Counter(ch for _, ch in surviving)
        top = max(counts.values())
        winners = [ch for ch, n in counts.items() if n == top]
        share = top / len(surviving) if surviving else 0.0

        flags = []
        if share < LOW_AGREEMENT_SHARE:
            flags.append("low_agreement")
        if item_id in seeded and raw_choice != gold[item_id]:
            flags.append("gold_conflict")

        if len(winners) > 1:
            delivered_choice = None
            status = "needs_review"
            path = "needs_review_tie"
        elif share < REVIEW_MIN_SHARE:
            delivered_choice = None
            status = "needs_review"
            path = "needs_review_low_agreement"
        else:
            delivered_choice = winners[0]
            status = "delivered"
            base = "unanimous" if share == 1.0 else "majority"
            path = base + ("_after_quarantine" if excluded else "")
            delivered += 1
            if delivered_choice == gold[item_id]:
                cleaned_correct += 1
                delivered_correct += 1
            if delivered_choice != raw_choice:
                flags.append("quarantine_changed_outcome")
        for flag in flags:
            flag_counts[flag] += 1
        entries.append({
            "item_id": item_id,
            "family": item["family"],
            "status": status,
            "path": path,
            "delivered_label": delivered_choice,
            "delivered_option": (item["options"][delivered_choice]
                                 if delivered_choice is not None
                                 else None),
            "raw_majority_label": raw_choice,
            "gold_label": gold[item_id],
            "agreement": round(share, 4),
            "labelers": [cid for cid, _ in labels],
            "surviving_labelers": [cid for cid, _ in surviving],
            "excluded_labelers": excluded,
            "flags": flags,
        })

    total = len(corpus["items"])
    metrics = {
        "items": total,
        "delivered": delivered,
        "needs_review": total - delivered,
        "coverage": round(delivered / total, 4),
        "raw_majority_accuracy": round(raw_correct / total, 4),
        "cleaned_accuracy": round(cleaned_correct / total, 4),
        "cleaned_accuracy_on_delivered": (
            round(delivered_correct / delivered, 4) if delivered
            else None),
        "accuracy_improvement": round(
            cleaned_correct / total - raw_correct / total, 4),
    }
    return entries, metrics, dict(flag_counts)


def quarantine_evaluation(truth, stats):
    """Precision and recall of the quarantine against the planted
    bad profiles recorded in the truth file."""
    planted_bad = set(truth["planted_bad_ids"])
    quarantined = {s["id"] for s in stats
                   if s["status"] == "quarantined"}
    hits = planted_bad & quarantined
    return {
        "planted_bad_ids": sorted(planted_bad),
        "quarantined_ids": sorted(quarantined),
        "true_positives": len(hits),
        "precision": (round(len(hits) / len(quarantined), 4)
                      if quarantined else None),
        "recall": (round(len(hits) / len(planted_bad), 4)
                   if planted_bad else None),
    }


# ---------------------------------------------------------------------------
# Runner and gates
# ---------------------------------------------------------------------------
DQ_GATES = {
    "cleaned_accuracy": 0.90,
    "accuracy_improvement": 0.03,
    "quarantine_recall": 1.0,
    "quarantine_precision": 1.0,
    "coverage": 0.85,
    "mean_pairwise_agreement": 0.55,
}


def _evaluate_gates(gate_metrics):
    results = {}
    for name, threshold in DQ_GATES.items():
        value = gate_metrics.get(name)
        results[name] = {
            "value": value,
            "threshold": threshold,
            "status": "PASS" if (value is not None
                                 and value >= threshold) else "FAIL",
        }
    return results


def run_dataquality_eval():
    hashes = verify_dataquality_locks()
    corpus = load_dataquality_corpus()
    truth = load_dataquality_truth()
    agreement = pairwise_agreement(corpus)
    stats = contributor_stats(corpus, truth, agreement)
    entries, delivery, flag_counts = adjudicate(corpus, truth, stats)
    quarantine = quarantine_evaluation(truth, stats)

    gate_metrics = {
        "cleaned_accuracy": delivery["cleaned_accuracy"],
        "accuracy_improvement": delivery["accuracy_improvement"],
        "quarantine_recall": quarantine["recall"],
        "quarantine_precision": quarantine["precision"],
        "coverage": delivery["coverage"],
        "mean_pairwise_agreement":
            agreement["mean_pairwise_agreement"],
    }
    gate_results = _evaluate_gates(gate_metrics)

    items_by_id = {it["id"]: it for it in corpus["items"]}
    examples = []
    for entry in entries:
        if (entry["flags"] or entry["status"] == "needs_review"
                or entry["excluded_labelers"]):
            item = items_by_id[entry["item_id"]]
            examples.append({
                "item_id": entry["item_id"],
                "family": entry["family"],
                "stem": item["stem"],
                "options": item["options"],
                "gold_label": entry["gold_label"],
                "delivered_label": entry["delivered_label"],
                "raw_majority_label": entry["raw_majority_label"],
                "path": entry["path"],
                "agreement": entry["agreement"],
                "flags": entry["flags"],
            })
        if len(examples) >= 8:
            break

    return {
        "mode": "data-quality-pack",
        "note": (
            "Synthetic engagement for a fictional frontier lab; the "
            "contributors and their quality profiles are planted so "
            "the cleaning can be scored against known truth. All "
            "numbers come from the frozen corpus and truth files "
            "and the deterministic rules in this module; no live "
            "model was called and no real data was used."
        ),
        "dataset": {
            "version": corpus["version"],
            "seed": corpus["seed"],
            "items": len(corpus["items"]),
            "contributors": len(corpus["contributors"]),
            "labels": len(corpus["labels"]),
            "gold_seeded_items": len(truth["gold_seeded_item_ids"]),
            "corpus_sha256": hashes["dataquality_corpus"],
            "truth_sha256": hashes["dataquality_truth"],
        },
        "thresholds": {
            "quarantine_gold_accuracy": QUARANTINE_GOLD_ACCURACY,
            "degenerate_share": DEGENERATE_SHARE,
            "review_min_share": REVIEW_MIN_SHARE,
            "low_agreement_share": LOW_AGREEMENT_SHARE,
        },
        "contributors": stats,
        "agreement": {
            "mean_pairwise_agreement":
                agreement["mean_pairwise_agreement"],
            "pooled_kappa": agreement["pooled_kappa"],
            "observed_agreement": agreement["observed_agreement"],
            "expected_agreement": agreement["expected_agreement"],
            "pairs_compared": agreement["pairs_compared"],
            "pair_observations": agreement["pair_observations"],
        },
        "quarantine": quarantine,
        "delivery": delivery,
        "flag_counts": flag_counts,
        "items": entries,
        "examples": examples,
        "gates": gate_results,
        "gates_all_pass": all(g["status"] == "PASS"
                               for g in gate_results.values()),
    }


# ---------------------------------------------------------------------------
# Delivery evidence report
# ---------------------------------------------------------------------------
def build_evidence_report(results):
    d = results["dataset"]
    delivery = results["delivery"]
    quarantine = results["quarantine"]
    limitations = [
        "Synthetic engagement, small N: %d items and %d invented "
        "contributors for a fictional lab. The numbers measure this "
        "pipeline against its planted truth, not accuracy on a real "
        "contributor pool." % (d["items"], d["contributors"]),
        "Gold accuracy rests on 10 gold-seeded items per contributor. "
        "The planted profiles are far enough apart for that to "
        "separate them here; a real pool with profiles near the "
        "threshold would need more seeded gold per contributor.",
        "The quarantine threshold (gold accuracy below %.2f) and the "
        "degenerate-distribution threshold (one option at %.0f "
        "percent or more of a contributor's labels) are fixed v1 "
        "constants. The two planted careless contributors sit above "
        "the accuracy threshold and stay in the pool; their noise is "
        "handled by majority vote and review flags, at a visible "
        "cost in the delivery numbers."
        % (QUARANTINE_GOLD_ACCURACY, DEGENERATE_SHARE * 100),
        "Noise flags are heuristics. Low surviving agreement and "
        "gold-seeded majority conflicts flag items for a human; "
        "neither proves an item is noisy, and a confidently wrong "
        "consensus on a non-seeded item passes unflagged because "
        "there is no gold to conflict with.",
        "The assignment rotation interleaves the planted profiles so "
        "no item draws more than one planted-bad labeler. The raw "
        "majority baseline is therefore stronger than a random "
        "assignment would make it, and the measured improvement is "
        "the conservative side of what the same cleaning would show "
        "on a stacked draw.",
        "Cleaned accuracy counts review-flagged items as not "
        "correct. The pack also reports accuracy over delivered "
        "items only (%.4f) and coverage (%.4f); a reader who prefers "
        "the delivered-only reading can use those, but the gate "
        "uses the conservative number."
        % (delivery["cleaned_accuracy_on_delivered"],
           delivery["coverage"]),
    ]
    return {
        "report_type": "delivery-evidence",
        "title": "Data quality pack delivery evidence report",
        "system_under_test": {
            "name": "goldenbench data quality pipeline (deterministic)",
            "kind": "rule-based deterministic pipeline, no live model",
            "dataset": ("dataquality corpus v%s (fictional lab, "
                        "synthetic contributors, planted profiles)"
                        % d["version"]),
        },
        "intended_use": (
            "Delivery evidence for a lab benchmark built from expert "
            "contributor labels: how contributors were measured, who "
            "was quarantined and why, how every delivered label was "
            "adjudicated, what was held back for expert review, and "
            "how much the cleaning improved on the raw majority vote, "
            "all measured against a frozen truth the cleaning rules "
            "could not see except through the gold-seeded items."
        ),
        "dataset_provenance": {
            "corpus_file": "data/dataquality_corpus.json",
            "corpus_sha256": d["corpus_sha256"],
            "truth_file": "eval/dataquality_truth.json",
            "truth_sha256": d["truth_sha256"],
            "items": d["items"],
            "contributors": d["contributors"],
            "labels": d["labels"],
            "gold_seeded_items": d["gold_seeded_items"],
            "synthetic_statement": (
                "All items, contributors, and labels are invented "
                "and generated deterministically from seed %d. Item "
                "answers are correct by construction: each generator "
                "computes the answer from the same parameters it "
                "prints in the stem. Contributor names are invented "
                "first names with a last initial." % d["seed"]
            ),
            "truth_ordering": (
                "The corpus and the truth file were committed before "
                "the cleaning engine, so the rules in "
                "goldenbench/dataquality.py were written against a "
                "frozen target. Both files are sha256 hash-locked; "
                "the runner refuses to run on a mismatch."
            ),
        },
        "methodology": [
            "Contributor gold accuracy: each contributor's labels on "
            "the %d gold-seeded items are compared with gold. This "
            "is the only cleaning input that uses gold answers."
            % d["gold_seeded_items"],
            "Agreement: mean pairwise agreement over contributor "
            "pairs sharing at least one item, plus a pooled Cohen's "
            "kappa over the same pair observations using the pooled "
            "label marginals as the chance term.",
            "Quarantine: gold accuracy below %.2f, or one option "
            "making up at least %.0f percent of a contributor's "
            "labels. Quarantined labels are excluded from "
            "adjudication and the exclusion is recorded per item."
            % (QUARANTINE_GOLD_ACCURACY, DEGENERATE_SHARE * 100),
            "Adjudication: majority vote among surviving "
            "contributors. A tie, or a winner under %.0f percent of "
            "the surviving labels, delivers no label and flags the "
            "item for expert review."
            % (REVIEW_MIN_SHARE * 100),
            "Delivery scoring: raw majority (all contributors, ties "
            "by roster order) and the cleaned delivery are both "
            "scored against the full gold truth. Quarantine quality "
            "is scored as precision and recall against the planted "
            "bad profiles in the truth file.",
        ],
        "results": {
            "contributors": results["contributors"],
            "agreement": results["agreement"],
            "quarantine": quarantine,
            "delivery": delivery,
            "flag_counts": results["flag_counts"],
            "gates": results["gates"],
            "gates_all_pass": results["gates_all_pass"],
        },
        "limitations": limitations,
        "ongoing_monitoring": [
            "Re-run the pack on every change to the corpus, the "
            "truth, or the cleaning rules; the hash locks make a "
            "stale or edited dataset fail loudly instead of silently "
            "changing the delivery numbers.",
            "Track the gate table run over run: any gate moving from "
            "PASS to FAIL blocks delivery until the affected items "
            "and contributors are reviewed.",
            "Rotate the gold-seeded subset each engagement and keep "
            "the planted profiles of any synthetic rehearsal "
            "separate from real contributor records, so calibration "
            "keeps measuring the pipeline and not the rehearsal.",
            "Review the review-flagged items with a domain expert "
            "before delivery and record their resolutions as new "
            "gold, so the next run's truth covers the items the "
            "rules could not resolve.",
            "If this pipeline were adopted for a live engagement, "
            "sample delivered items for expert re-labeling on a "
            "fixed cadence and report drift in gold accuracy per "
            "contributor, rather than treating the onboarding "
            "measurement as permanent. In this portfolio build there "
            "is no live engagement; the item is part of the method, "
            "not a claim about usage.",
        ],
        "reproducibility": [
            "python -m goldenbench.dataquality",
            "python scripts/generate_dataquality_corpus.py",
            "python -m pytest -q",
        ],
    }


def render_evidence_markdown(report):
    prov = report["dataset_provenance"]
    res = report["results"]
    delivery = res["delivery"]
    lines = []
    lines.append("# %s" % report["title"])
    lines.append("")
    lines.append("System under test: **%s** (%s)."
                 % (report["system_under_test"]["name"],
                    report["system_under_test"]["kind"]))
    lines.append("")
    lines.append("Dataset: %s." % report["system_under_test"]["dataset"])
    lines.append("")
    lines.append("## Intended use")
    lines.append("")
    lines.append(report["intended_use"])
    lines.append("")
    lines.append("## Dataset provenance")
    lines.append("")
    lines.append("| Artefact | File | sha256 | Count |")
    lines.append("|---|---|---|---|")
    lines.append("| Corpus | %s | %s | %d items, %d contributors, %d labels |"
                 % (prov["corpus_file"], prov["corpus_sha256"],
                    prov["items"], prov["contributors"],
                    prov["labels"]))
    lines.append("| Truth | %s | %s | %d gold-seeded items |"
                 % (prov["truth_file"], prov["truth_sha256"],
                    prov["gold_seeded_items"]))
    lines.append("")
    lines.append(prov["synthetic_statement"])
    lines.append("")
    lines.append(prov["truth_ordering"])
    lines.append("")
    lines.append("## Methodology")
    lines.append("")
    for item in report["methodology"]:
        lines.append("- %s" % item)
    lines.append("")
    lines.append("## Contributor results")
    lines.append("")
    lines.append("| Contributor | Labels | Gold accuracy | Mean agreement | Max option share | Status |")
    lines.append("|---|---|---|---|---|---|")
    for c in res["contributors"]:
        lines.append("| %s (%s) | %d | %s | %s | %.4f | %s |"
                     % (c["name"], c["id"], c["labels"],
                        c["gold_accuracy"],
                        c["mean_pairwise_agreement"],
                        c["max_option_share"], c["status"]))
    lines.append("")
    lines.append("Agreement: mean pairwise %.4f, pooled kappa %.4f "
                 "over %d pair observations."
                 % (res["agreement"]["mean_pairwise_agreement"],
                    res["agreement"]["pooled_kappa"],
                    res["agreement"]["pair_observations"]))
    lines.append("")
    lines.append("Quarantine: %s quarantined; planted bad %s; "
                 "precision %s, recall %s."
                 % (", ".join(res["quarantine"]["quarantined_ids"])
                    or "none",
                    ", ".join(res["quarantine"]["planted_bad_ids"]),
                    res["quarantine"]["precision"],
                    res["quarantine"]["recall"]))
    lines.append("")
    lines.append("## Delivery results")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    for name, value in sorted(delivery.items()):
        lines.append("| %s | %s |" % (name, value))
    lines.append("")
    lines.append("Flag counts: %s."
                 % ", ".join("%s %d" % (k, v)
                             for k, v in sorted(
                                 res["flag_counts"].items())) or "none")
    lines.append("")
    lines.append("### Regression gates")
    lines.append("")
    lines.append("| Gate | Value | Threshold | Status |")
    lines.append("|---|---|---|---|")
    for name, gate in res["gates"].items():
        lines.append("| %s | %s | %.2f | %s |"
                     % (name, gate["value"], gate["threshold"],
                        gate["status"]))
    lines.append("")
    lines.append("Gates overall: **%s**."
                 % ("ALL PASS" if res["gates_all_pass"] else "FAIL"))
    lines.append("")
    lines.append("## Known limitations")
    lines.append("")
    for item in report["limitations"]:
        lines.append("- %s" % item)
    lines.append("")
    lines.append("## Ongoing monitoring")
    lines.append("")
    for item in report["ongoing_monitoring"]:
        lines.append("- %s" % item)
    lines.append("")
    lines.append("## Reproducibility")
    lines.append("")
    for cmd in report["reproducibility"]:
        lines.append("- `%s`" % cmd)
    lines.append("")
    return "\n".join(lines)


def write_evidence_report(results):
    report = build_evidence_report(results)
    json_path = ROOT / "results" / "dataquality_evidence.json"
    md_path = ROOT / "results" / "dataquality_evidence.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n")
    md_path.write_text(render_evidence_markdown(report))
    return report, json_path, md_path


def _print_summary(result):
    d = result["dataset"]
    print("goldenbench data quality pack")
    print("  corpus: %d items, %d contributors, %d labels "
          "(sha256 %s...)"
          % (d["items"], d["contributors"], d["labels"],
             d["corpus_sha256"][:12]))
    print("  truth: %d gold-seeded items (sha256 %s...)"
          % (d["gold_seeded_items"], d["truth_sha256"][:12]))
    a = result["agreement"]
    print("  agreement: mean pairwise %.4f, pooled kappa %.4f "
          "over %d pairs"
          % (a["mean_pairwise_agreement"], a["pooled_kappa"],
             a["pairs_compared"]))
    for c in result["contributors"]:
        print("  contributor %-4s %-10s gold %.4f agreement %s "
              "status %s"
              % (c["id"], c["name"], c["gold_accuracy"],
                 c["mean_pairwise_agreement"], c["status"]))
    q = result["quarantine"]
    print("  quarantine: precision %s, recall %s (planted bad %s)"
          % (q["precision"], q["recall"],
             ", ".join(q["planted_bad_ids"])))
    dv = result["delivery"]
    print("  delivery: raw %.4f, cleaned %.4f (on delivered %.4f), "
          "coverage %.4f, needs review %d"
          % (dv["raw_majority_accuracy"], dv["cleaned_accuracy"],
             dv["cleaned_accuracy_on_delivered"], dv["coverage"],
             dv["needs_review"]))
    for gate, g in result["gates"].items():
        print("  gate %-24s %s (value %s, threshold %.2f)"
              % (gate, g["status"], g["value"], g["threshold"]))
    print("  gates: %s" % ("ALL PASS" if result["gates_all_pass"]
                           else "FAIL"))


def main(argv=None):
    try:
        result = run_dataquality_eval()
    except TamperError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    out = ROOT / "results" / "dataquality.json"
    out.write_text(json.dumps(result, indent=2) + "\n")
    docs_out = ROOT / "docs" / "dataquality.json"
    docs_out.write_text(json.dumps(result, indent=2) + "\n")
    _report, json_path, md_path = write_evidence_report(result)
    _print_summary(result)
    print("  wrote %s, %s, %s, %s" % (out, docs_out, json_path, md_path))
    return 0 if result["gates_all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
