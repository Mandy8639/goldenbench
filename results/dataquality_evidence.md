# Data quality pack delivery evidence report

System under test: **goldenbench data quality pipeline (deterministic)** (rule-based deterministic pipeline, no live model).

Dataset: dataquality corpus v1.0.0 (fictional lab, synthetic contributors, planted profiles).

## Intended use

Delivery evidence for a lab benchmark built from expert contributor labels: how contributors were measured, who was quarantined and why, how every delivered label was adjudicated, what was held back for expert review, and how much the cleaning improved on the raw majority vote, all measured against a frozen truth the cleaning rules could not see except through the gold-seeded items.

## Dataset provenance

| Artefact | File | sha256 | Count |
|---|---|---|---|
| Corpus | data/dataquality_corpus.json | 059f2e8b10b5a6fb3c206828b41d09f366ce63cc55b1c28596b66ed0912de454 | 60 items, 12 contributors, 240 labels |
| Truth | eval/dataquality_truth.json | 2294752ad9034014fc20b35e2b93c99372f3c6d93a086244c4389f5ccb97edf8 | 30 gold-seeded items |

All items, contributors, and labels are invented and generated deterministically from seed 20261281. Item answers are correct by construction: each generator computes the answer from the same parameters it prints in the stem. Contributor names are invented first names with a last initial.

The corpus and the truth file were committed before the cleaning engine, so the rules in goldenbench/dataquality.py were written against a frozen target. Both files are sha256 hash-locked; the runner refuses to run on a mismatch.

## Methodology

- Contributor gold accuracy: each contributor's labels on the 30 gold-seeded items are compared with gold. This is the only cleaning input that uses gold answers.
- Agreement: mean pairwise agreement over contributor pairs sharing at least one item, plus a pooled Cohen's kappa over the same pair observations using the pooled label marginals as the chance term.
- Quarantine: gold accuracy below 0.60, or one option making up at least 90 percent of a contributor's labels. Quarantined labels are excluded from adjudication and the exclusion is recorded per item.
- Adjudication: majority vote among surviving contributors. A tie, or a winner under 60 percent of the surviving labels, delivers no label and flags the item for expert review.
- Delivery scoring: raw majority (all contributors, ties by roster order) and the cleaned delivery are both scored against the full gold truth. Quarantine quality is scored as precision and recall against the planted bad profiles in the truth file.

## Contributor results

| Contributor | Labels | Gold accuracy | Mean agreement | Max option share | Status |
|---|---|---|---|---|---|
| Amara O. (C01) | 20 | 1.0 | 0.8611 | 0.3000 | active |
| Ben K. (C02) | 20 | 1.0 | 0.8778 | 0.4000 | active |
| Dana P. (C03) | 20 | 0.8 | 0.7333 | 0.3500 | active |
| Priya S. (C04) | 20 | 0.9 | 0.7333 | 0.3500 | active |
| Tomas R. (C05) | 20 | 1.0 | 0.6556 | 0.5000 | active |
| Omar F. (C06) | 20 | 0.3 | 0.3056 | 0.3000 | quarantined |
| Ingrid L. (C07) | 20 | 0.9 | 0.6833 | 0.3500 | active |
| Marcus W. (C08) | 20 | 0.8 | 0.5889 | 0.5000 | active |
| Ruth G. (C09) | 20 | 0.7 | 0.5889 | 0.3500 | active |
| Sofia D. (C10) | 20 | 1.0 | 0.7444 | 0.3500 | active |
| Kyle B. (C11) | 20 | 0.4 | 0.3 | 1.0000 | quarantined |
| Kenji T. (C12) | 20 | 0.9 | 0.7056 | 0.3500 | active |

Agreement: mean pairwise 0.6481, pooled kappa 0.5195 over 360 pair observations.

Quarantine: C06, C11 quarantined; planted bad C06, C11; precision 1.0, recall 1.0.

## Delivery results

| Metric | Value |
|---|---|
| accuracy_improvement | 0.0667 |
| cleaned_accuracy | 0.9833 |
| cleaned_accuracy_on_delivered | 1.0 |
| coverage | 0.9833 |
| delivered | 59 |
| items | 60 |
| needs_review | 1 |
| raw_majority_accuracy | 0.9167 |

Flag counts: gold_conflict 2, low_agreement 14, quarantine_changed_outcome 4.

### Regression gates

| Gate | Value | Threshold | Status |
|---|---|---|---|
| cleaned_accuracy | 0.9833 | 0.90 | PASS |
| accuracy_improvement | 0.0667 | 0.03 | PASS |
| quarantine_recall | 1.0 | 1.00 | PASS |
| quarantine_precision | 1.0 | 1.00 | PASS |
| coverage | 0.9833 | 0.85 | PASS |
| mean_pairwise_agreement | 0.6481 | 0.55 | PASS |

Gates overall: **ALL PASS**.

## Known limitations

- Synthetic engagement, small N: 60 items and 12 invented contributors for a fictional lab. The numbers measure this pipeline against its planted truth, not accuracy on a real contributor pool.
- Gold accuracy rests on 10 gold-seeded items per contributor. The planted profiles are far enough apart for that to separate them here; a real pool with profiles near the threshold would need more seeded gold per contributor.
- The quarantine threshold (gold accuracy below 0.60) and the degenerate-distribution threshold (one option at 90 percent or more of a contributor's labels) are fixed v1 constants. The two planted careless contributors sit above the accuracy threshold and stay in the pool; their noise is handled by majority vote and review flags, at a visible cost in the delivery numbers.
- Noise flags are heuristics. Low surviving agreement and gold-seeded majority conflicts flag items for a human; neither proves an item is noisy, and a confidently wrong consensus on a non-seeded item passes unflagged because there is no gold to conflict with.
- The assignment rotation interleaves the planted profiles so no item draws more than one planted-bad labeler. The raw majority baseline is therefore stronger than a random assignment would make it, and the measured improvement is the conservative side of what the same cleaning would show on a stacked draw.
- Cleaned accuracy counts review-flagged items as not correct. The pack also reports accuracy over delivered items only (1.0000) and coverage (0.9833); a reader who prefers the delivered-only reading can use those, but the gate uses the conservative number.

## Ongoing monitoring

- Re-run the pack on every change to the corpus, the truth, or the cleaning rules; the hash locks make a stale or edited dataset fail loudly instead of silently changing the delivery numbers.
- Track the gate table run over run: any gate moving from PASS to FAIL blocks delivery until the affected items and contributors are reviewed.
- Rotate the gold-seeded subset each engagement and keep the planted profiles of any synthetic rehearsal separate from real contributor records, so calibration keeps measuring the pipeline and not the rehearsal.
- Review the review-flagged items with a domain expert before delivery and record their resolutions as new gold, so the next run's truth covers the items the rules could not resolve.
- If this pipeline were adopted for a live engagement, sample delivered items for expert re-labeling on a fixed cadence and report drift in gold accuracy per contributor, rather than treating the onboarding measurement as permanent. In this portfolio build there is no live engagement; the item is part of the method, not a claim about usage.

## Reproducibility

- `python -m goldenbench.dataquality`
- `python scripts/generate_dataquality_corpus.py`
- `python -m pytest -q`
