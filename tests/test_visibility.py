import json

from goldenbench.visibility import (
    aggregate,
    build_report,
    extract,
    extract_citations,
    load_battery,
    load_labels,
    run_probe,
    verify_locks,
)

BATTERY = load_battery()
BRANDS = BATTERY["brands"]


def test_locks_verify():
    verify_locks()


def test_prose_brand_name_is_a_mention_not_a_citation():
    got = extract("Monday.com is also popular with agencies.", BRANDS)
    assert [m["brand"] for m in got["mentions"]] == ["Monday.com"]
    assert got["citations"] == []


def test_sources_line_domains_are_citations_not_mentions():
    got = extract("Several tools publish comparisons. Sources: asana.com, g2.com", BRANDS)
    assert got["mentions"] == []
    assert got["citations"] == ["asana.com", "g2.com"]


def test_url_with_path_is_a_citation():
    assert extract_citations("See asana.com/pricing for details.") == ["asana.com"]


def test_alias_matching_and_order():
    got = extract("ClickUp, Asana and Monday all offer free tiers.", BRANDS)
    assert [m["brand"] for m in got["mentions"]] == ["ClickUp", "Asana", "Monday.com"]


def test_brand_name_period_does_not_split_sentiment():
    got = extract("Monday.com's boards make onboarding easy and intuitive.", BRANDS)
    assert got["mentions"][0]["sentiment"] == "positive"


def test_sentiment_directions():
    pos = extract("Asana is a strong, reliable pick.", BRANDS)
    neg = extract("Asana's free plan is limited and slow.", BRANDS)
    neu = extract("Asana suits structured workflows.", BRANDS)
    assert pos["mentions"][0]["sentiment"] == "positive"
    assert neg["mentions"][0]["sentiment"] == "negative"
    assert neu["mentions"][0]["sentiment"] == "neutral"


def test_probe_is_deterministic():
    records_a, hash_a = run_probe(BATTERY)
    records_b, hash_b = run_probe(BATTERY)
    assert hash_a == hash_b
    assert [r["text"] for r in records_a] == [r["text"] for r in records_b]
    expected = len(BATTERY["prompts"]) * len(BATTERY["engines"]) * BATTERY["runs_per_prompt"]
    assert len(records_a) == expected


def test_aggregate_share_of_voice_sums_to_one():
    records, _ = run_probe(BATTERY)
    summary = aggregate(records, BATTERY)
    total = sum(v["share_of_voice_mean"] for v in summary.values())
    assert abs(total - 1.0) < 0.01


def test_label_eval_thresholds():
    report = build_report()
    le = report["label_eval"]
    assert le["mention_precision"] == 1.0
    assert le["mention_recall"] == 1.0
    assert le["citation_precision"] == 1.0
    assert le["citation_recall"] == 1.0
    # The four known misses (shared-sentence bleed x2, implicit
    # endorsement, negation) are documented in the module docstring;
    # agreement must not silently degrade below them.
    assert le["sentiment_agreement"] >= 0.90
    assert report["dataset"]["regeneration_byte_identical"] is True


def test_report_shape_for_dashboard():
    report = build_report()
    assert set(report["brands"]) == {b["name"] for b in BRANDS}
    for summary in report["brands"].values():
        for key in (
            "share_of_voice_mean",
            "share_of_voice_sd",
            "citation_share_mean",
            "first_mention_rate",
            "mean_sentiment",
        ):
            assert key in summary
    json.dumps(report)  # must stay JSON-serializable for the snapshot
