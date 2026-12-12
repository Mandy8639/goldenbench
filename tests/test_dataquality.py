import json
import shutil
from pathlib import Path

import pytest

from goldenbench.dataquality import (
    _majority,
    adjudicate,
    build_evidence_report,
    contributor_stats,
    load_dataquality_corpus,
    load_dataquality_truth,
    pairwise_agreement,
    quarantine_evaluation,
    run_dataquality_eval,
    verify_dataquality_locks,
)
from goldenbench.dataquality_corpus import (
    CONTRIBUTORS,
    build_dataquality_dataset,
)
from goldenbench.evaluate import TamperError

ROOT = Path(__file__).resolve().parent.parent
CORPUS = load_dataquality_corpus()
TRUTH = load_dataquality_truth()


def test_dataquality_locks_verify():
    hashes = verify_dataquality_locks()
    assert set(hashes) == {"dataquality_corpus", "dataquality_truth"}
    assert all(len(v) == 64 for v in hashes.values())


def test_tampered_truth_refused(tmp_path):
    truth_copy = tmp_path / "dataquality_truth.json"
    shutil.copy(ROOT / "eval" / "dataquality_truth.json", truth_copy)
    payload = json.loads(truth_copy.read_text())
    first = sorted(payload["gold"])[0]
    payload["gold"][first] = (payload["gold"][first] + 1) % 4
    truth_copy.write_text(json.dumps(payload))
    digest_src = (ROOT / "eval" / "dataquality_truth.sha256").read_text()
    (tmp_path / "dataquality_truth.sha256").write_text(digest_src)
    with pytest.raises(TamperError):
        verify_dataquality_locks(truth_path=truth_copy)


def test_corpus_integrity():
    assert CORPUS["synthetic"] is True
    assert len(CORPUS["items"]) == 60
    assert len(CORPUS["contributors"]) == 12
    assert len(CORPUS["labels"]) == 240
    assert len(TRUTH["gold_seeded_item_ids"]) == 30
    per_item = {}
    for entry in CORPUS["labels"]:
        per_item[entry["item_id"]] = per_item.get(entry["item_id"], 0) + 1
    assert set(per_item.values()) == {4}
    for item in CORPUS["items"]:
        assert len(item["options"]) == 4
        # The corpus is the engagement input: it must not carry answers.
        assert "gold" not in item and "answer" not in item
        assert TRUTH["gold"][item["id"]] in range(4)
    classes = [p["planted_class"]
               for p in TRUTH["planted_profiles"].values()]
    assert classes.count("reliable") == 8
    assert classes.count("careless") == 2
    assert classes.count("random") == 1
    assert classes.count("spammer") == 1
    assert sorted(TRUTH["planted_bad_ids"]) == ["C06", "C11"]


def test_generator_deterministic_and_matches_committed():
    corpus, truth = build_dataquality_dataset()
    assert corpus == CORPUS
    assert truth == TRUTH


def test_rotation_never_stacks_planted_bad():
    bad = set(TRUTH["planted_bad_ids"])
    per_item = {}
    for entry in CORPUS["labels"]:
        per_item.setdefault(entry["item_id"], []).append(
            entry["contributor_id"])
    for item_id, labelers in per_item.items():
        assert len(bad & set(labelers)) <= 1, item_id


def test_spammer_always_picks_first_option():
    spam = [e for e in CORPUS["labels"] if e["contributor_id"] == "C11"]
    assert len(spam) == 20
    assert all(e["choice"] == 0 for e in spam)


def test_agreement_measures_are_sane():
    agreement = pairwise_agreement(CORPUS)
    assert agreement["pairs_compared"] == 36
    assert agreement["pair_observations"] == 360
    assert 0.5 < agreement["mean_pairwise_agreement"] < 0.8
    assert 0.0 < agreement["pooled_kappa"] < 1.0
    per = agreement["per_contributor"]
    # The planted bad contributors agree with the pool far less than
    # any reliable contributor does.
    assert per["C06"] < per["C01"]
    assert per["C11"] < per["C01"]


def test_quarantine_catches_exactly_the_planted_bad():
    agreement = pairwise_agreement(CORPUS)
    stats = contributor_stats(CORPUS, TRUTH, agreement)
    by_id = {s["id"]: s for s in stats}
    assert by_id["C06"]["status"] == "quarantined"
    assert by_id["C11"]["status"] == "quarantined"
    assert "degenerate_label_distribution" in (
        by_id["C11"]["quarantine_reasons"])
    for cid, profile in TRUTH["planted_profiles"].items():
        if profile["planted_class"] in ("reliable", "careless"):
            assert by_id[cid]["status"] == "active", cid
            assert by_id[cid]["gold_accuracy"] >= 0.60
    evaluation = quarantine_evaluation(TRUTH, stats)
    assert evaluation["precision"] == 1.0
    assert evaluation["recall"] == 1.0


def test_majority_tie_breaks_by_roster_order():
    choice, top = _majority([(0, 2), (1, 1), (2, 2), (3, 1)])
    assert top == 2
    assert choice == 2  # roster index 0 backed choice 2 first


def test_adjudication_tie_goes_to_review():
    corpus = {
        "items": [{"id": "X1", "family": "toy", "stem": "s",
                   "options": ["a", "b", "c", "d"]}],
        "contributors": [{"id": c, "name": c}
                         for c in ("A", "B", "C", "D")],
        "labels": [
            {"item_id": "X1", "contributor_id": "A", "choice": 0},
            {"item_id": "X1", "contributor_id": "B", "choice": 0},
            {"item_id": "X1", "contributor_id": "C", "choice": 1},
            {"item_id": "X1", "contributor_id": "D", "choice": 1},
        ],
    }
    truth = {"gold": {"X1": 0}, "gold_seeded_item_ids": ["X1"],
             "planted_profiles": {}, "planted_bad_ids": []}
    stats = [{"id": c, "status": "active"}
             for c in ("A", "B", "C", "D")]
    entries, metrics, _flags = adjudicate(corpus, truth, stats)
    assert entries[0]["status"] == "needs_review"
    assert entries[0]["delivered_label"] is None
    assert entries[0]["path"] == "needs_review_tie"
    assert metrics["coverage"] == 0.0


def test_full_run_gates_and_delivery():
    result = run_dataquality_eval()
    assert result["gates_all_pass"] is True
    delivery = result["delivery"]
    assert delivery["cleaned_accuracy"] > delivery[
        "raw_majority_accuracy"]
    assert delivery["cleaned_accuracy"] >= 0.90
    assert delivery["delivered"] + delivery["needs_review"] == 60
    assert delivery["needs_review"] == 1
    assert result["quarantine"]["precision"] == 1.0
    assert result["quarantine"]["recall"] == 1.0
    assert len(result["items"]) == 60
    assert result["examples"]
    changed = [e for e in result["items"]
               if "quarantine_changed_outcome" in e["flags"]]
    assert changed  # the cleaning demonstrably moved some labels


def test_evidence_report_carries_run_numbers():
    result = run_dataquality_eval()
    report = build_evidence_report(result)
    assert report["report_type"] == "delivery-evidence"
    prov = report["dataset_provenance"]
    assert prov["corpus_sha256"] == result["dataset"]["corpus_sha256"]
    assert prov["truth_sha256"] == result["dataset"]["truth_sha256"]
    assert report["results"]["gates_all_pass"] is True
    assert report["limitations"]


def test_contributor_roster_matches_builder():
    assert [c[0] for c in CONTRIBUTORS] == [
        c["id"] for c in CORPUS["contributors"]]
