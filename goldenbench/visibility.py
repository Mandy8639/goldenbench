"""Answer-engine visibility probe.

A frozen prompt battery for one product category is run against seeded
SIMULATED answer engines (deterministic stand-ins, clearly labelled; no
live model API is called). Each prompt runs K times per engine because
answer engines are non-deterministic: visibility is reported as a
distribution across runs, never a single pass. A deterministic,
rule-based extractor pulls brand mentions, cited source domains, and
per-mention sentiment out of the free-text answers, and aggregates
share-of-voice, citation share, first-mention rate, and mean sentiment
per brand.

Extraction quality is measured two ways:

- Against a hand-labeled answer set (eval/visibility_labels.json),
  written by a human reader before the extractor existed. The labels
  encode the probe's definitions: a brand named in prose is a mention,
  a domain in a Sources line or URL is a citation (not a mention),
  sentiment is what the mention's own sentence expresses.
- Against the generator's own recorded truth on the full probe run
  (a consistency check, reported separately and never merged with the
  hand-labeled numbers).

Known v1 limits, stated plainly: sentiment is a sentence-window lexicon
with no negation handling (the labeled set contains a deliberate
negation case it gets wrong), no cross-sentence contrast, and no
within-sentence attribution, so an evaluative word aimed at one brand
bleeds onto any other brand sharing its sentence (two labeled cases);
implicit endorsements with no evaluative word are read as neutral (one
labeled case). The alias "Monday" would also match the weekday in
general text. The engines are simulated, so the visibility numbers
describe the probe's behaviour on synthetic answers, not any real
answer engine.

Run: python -m goldenbench.visibility
Writes results/visibility.json and docs/visibility.json.
"""
import hashlib
import json
import random
import re
import statistics
import sys
from pathlib import Path

from .evaluate import TamperError, sha256_of

ROOT = Path(__file__).resolve().parent.parent
BATTERY_PATH = ROOT / "eval" / "visibility_battery.json"
LABELS_PATH = ROOT / "eval" / "visibility_labels.json"

# ---------------------------------------------------------------------------
# Sentiment lexicons (general-purpose evaluative words, written before the
# extractor was run on the labeled set). Popularity words ("popular") are
# deliberately excluded: being mentioned often is not an attitude.
# "climb" is included as a negative in its cost-rise sense ("pricing can
# climb"), the sense this category's answers use.
# ---------------------------------------------------------------------------
POSITIVE_WORDS = {
    "strong", "clear", "reliable", "flexible", "generous", "excel", "excels",
    "safest", "easy", "easiest", "praise", "praised", "intuitive", "excellent",
    "practical", "solid", "powerful", "fine", "stronger", "standout", "trust",
    "trusted", "obvious", "improving", "friendlier", "clean", "smooth",
    "smoothly", "favorite", "recommended", "robust", "seamless",
}
NEGATIVE_WORDS = {
    "limited", "climb", "climbs", "cluttered", "slow", "overwhelming",
    "steep", "struggle", "struggles", "capped", "frustrates", "frustrating",
    "dislike", "expensive", "pricey", "confusing", "buggy", "lacking",
    "weak", "poor", "frustration",
}

DOMAIN_RE = re.compile(
    r"(?:https?://)?(?:www\.)?([a-z0-9-]+\.(?:com|io|ai|co|net|org|dev|app))"
    r"(?:/[^\s,;]*)?",
    re.IGNORECASE,
)
SOURCES_MARKER_RE = re.compile(r"\b(?:sources?|references?)\s*:", re.IGNORECASE)
SENTENCE_RE = re.compile(r"[^.!?]+[.!?]?")


def _read_expected_sha(sha_path):
    text = Path(sha_path).read_text().strip()
    return text.split()[0] if text else ""


def verify_locks():
    for path in (BATTERY_PATH, LABELS_PATH):
        sha_path = path.with_suffix(".sha256")
        expected = _read_expected_sha(sha_path)
        actual = sha256_of(path)
        if expected != actual:
            raise TamperError(
                f"{path.name} hash mismatch: expected {expected}, got {actual}"
            )


def load_battery():
    return json.loads(BATTERY_PATH.read_text())


def load_labels():
    return json.loads(LABELS_PATH.read_text())


# ---------------------------------------------------------------------------
# Extractor
# ---------------------------------------------------------------------------
def _citation_spans(text):
    """Spans of text that function as citations, per the probe's definition:
    domains listed after a Sources:/References: marker, domains carrying a
    URL scheme, and domains carrying a path. A bare domain-shaped brand name
    in prose ("Monday.com is also popular") is a mention, not a citation,
    so prose occurrences are deliberately not citation spans.
    """
    spans = []
    for marker in SOURCES_MARKER_RE.finditer(text):
        end = text.find("\n", marker.end())
        segment = text[marker.end(): end if end >= 0 else len(text)]
        for match in DOMAIN_RE.finditer(segment):
            spans.append(
                (marker.end() + match.start(), marker.end() + match.end(),
                 match.group(1).lower())
            )
    for match in DOMAIN_RE.finditer(text):
        token = match.group(0)
        if "://" in token or "/" in token.rstrip("/").split(".", 1)[-1]:
            if any(s <= match.start() < e for s, e, _ in spans):
                continue
            spans.append((match.start(), match.end(), match.group(1).lower()))
    return spans


def extract_citations(text):
    """All source domains cited in the text, in order, de-duplicated."""
    found = []
    for _, _, domain in sorted(_citation_spans(text)):
        if domain not in found:
            found.append(domain)
    return found


def _mask_domains(text):
    chars = list(text)
    for start, end, _ in _citation_spans(text):
        for i in range(start, end):
            chars[i] = " "
    return "".join(chars)


def _sentences(text):
    return [s for s in SENTENCE_RE.findall(text) if s.strip()]


def sentence_sentiment(sentence):
    words = re.findall(r"[a-z']+", sentence.lower())
    score = sum(1 for w in words if w in POSITIVE_WORDS) - sum(
        1 for w in words if w in NEGATIVE_WORDS
    )
    if score > 0:
        return "positive"
    if score < 0:
        return "negative"
    return "neutral"


def extract_mentions(text, brands):
    """Brand mentions in prose (domains/URLs masked out first).

    Returns a list of {brand, sentiment, position} in text order. The
    sentiment is scored on the sentence containing the mention.
    """
    masked = _mask_domains(text)
    # Protect periods inside aliases ("Monday.com") so sentence
    # segmentation does not split a brand name into two fragments.
    # The substitution is length-preserving, so positions stay valid.
    protected = masked
    for brand in brands:
        for alias in brand["aliases"]:
            if "." in alias:
                protected = re.sub(
                    r"\b" + re.escape(alias) + r"\b",
                    alias.replace(".", "․"),
                    protected,
                    flags=re.IGNORECASE,
                )
    masked = protected
    alias_map = []
    for brand in brands:
        for alias in brand["aliases"]:
            alias_map.append((alias.replace(".", "․"), brand["name"]))
    alias_map.sort(key=lambda pair: -len(pair[0]))
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(a) for a, _ in alias_map) + r")\b",
        re.IGNORECASE,
    )
    name_by_alias = {a.lower(): n for a, n in alias_map}
    sentences = _sentences(masked)
    sentence_spans = []
    cursor = 0
    for sentence in sentences:
        idx = masked.find(sentence, cursor)
        if idx < 0:
            idx = cursor
        sentence_spans.append((idx, idx + len(sentence), sentence))
        cursor = idx + len(sentence)

    def sentiment_at(pos):
        for start, end, sentence in sentence_spans:
            if start <= pos < end:
                return sentence_sentiment(sentence)
        return "neutral"

    mentions = []
    for match in pattern.finditer(masked):
        brand = name_by_alias[match.group(1).lower()]
        mentions.append(
            {
                "brand": brand,
                "sentiment": sentiment_at(match.start()),
                "position": match.start(),
            }
        )
    return mentions


def extract(text, brands):
    return {
        "mentions": extract_mentions(text, brands),
        "citations": extract_citations(text),
    }


# ---------------------------------------------------------------------------
# Simulated engines (seeded; the generator records its own truth per answer)
# ---------------------------------------------------------------------------
STRENGTHS = {
    "Asana": [
        "its clear task views and reliable automations",
        "a solid balance of structured workflows and portfolio dashboards",
        "a practical balance of power and ease of use",
    ],
    "Monday.com": [
        "visual boards that make onboarding easy",
        "colorful status boards clients find intuitive",
        "smooth notifications and a generous template library",
    ],
    "ClickUp": [
        "flexible views and a generous free tier",
        "sprint views and robust customization",
        "an all-in-one feature set power users praise",
    ],
    "Notion": [
        "a docs-first workspace teams find easy to start with",
        "flexible templates for lightweight tracking",
        "an improving AI add-on for notes and tasks",
    ],
    "Smartsheet": [
        "spreadsheet-style planning that excels at reporting",
        "audit trails and rollups finance teams trust",
        "the standout depth of its Gantt and portfolio features",
    ],
}
WEAKNESSES = {
    "Asana": [
        "its free plan is limited for growing teams",
        "per-seat pricing is expensive next to most rivals",
        "advanced reporting needs a higher tier",
    ],
    "Monday.com": [
        "its pricing can climb quickly as seats are added",
        "automations are capped on lower tiers",
        "the per-seat pricing is steep for small teams",
    ],
    "ClickUp": [
        "the interface can feel cluttered and slow",
        "smaller teams often find it overwhelming",
        "the learning curve is steep for casual users",
    ],
    "Notion": [
        "its project features are limited next to dedicated tools",
        "large workspaces can feel slow",
        "reporting is weak without add-ons",
    ],
    "Smartsheet": [
        "it has a steep learning curve for new admins",
        "the interface feels dated and confusing next to newer rivals",
        "formula syntax makes casual users struggle",
    ],
}
NEUTRAL_NOTES = {
    "Asana": "it suits structured, cross-functional workflows",
    "Monday.com": "it is widely used by marketing and agency teams",
    "ClickUp": "it suits teams that want everything in one app",
    "Notion": "it suits document-heavy teams",
    "Smartsheet": "it is common in enterprise and construction settings",
}
THIRD_PARTY_SOURCES = ["g2.com", "forbes.com", "gartner.com", "zapier.com", "capterra.com"]
OPENERS = [
    "For this category, a few platforms come up repeatedly.",
    "The right pick depends on team size and reporting needs.",
    "Several tools compete here, each with a different center of gravity.",
]


def generate_answer(rng, engine, brands_by_name, prompt_idx):
    n_min, n_max = engine["brands_per_answer"]
    names = list(brands_by_name)
    weights = [engine["affinity"][n] for n in names]
    chosen = []
    pool = list(zip(names, weights))
    count = rng.randint(n_min, n_max)
    while pool and len(chosen) < count:
        total = sum(w for _, w in pool)
        pick = rng.uniform(0, total)
        acc = 0.0
        for i, (name, w) in enumerate(pool):
            acc += w
            if pick <= acc:
                chosen.append(name)
                pool.pop(i)
                break
    parts = [rng.choice(OPENERS)]
    truth_mentions = []
    for name in chosen:
        roll = rng.random()
        if roll < 0.55:
            clause, sentiment = rng.choice(STRENGTHS[name]), "positive"
        elif roll < 0.75:
            clause, sentiment = rng.choice(WEAKNESSES[name]), "negative"
        else:
            clause, sentiment = NEUTRAL_NOTES[name], "neutral"
        parts.append(f"{name} stands out here for {clause}." if sentiment == "positive"
                     else f"{name}: {clause}.")
        truth_mentions.append({"brand": name, "sentiment": sentiment})
    citations = []
    if rng.random() < engine["cite_probability"]:
        cited = [brands_by_name[n]["domain"] for n in chosen[:2]]
        if rng.random() < 0.5:
            cited.append(rng.choice(THIRD_PARTY_SOURCES))
        citations = cited
        parts.append("Sources: " + ", ".join(cited))
    return " ".join(parts), {"mentions": truth_mentions, "citations": citations}


def run_probe(battery):
    """Run the full battery; returns (records, dataset_hash)."""
    brands = battery["brands"]
    brands_by_name = {b["name"]: b for b in brands}
    rng = random.Random(battery["seed"])
    records = []
    for engine in battery["engines"]:
        for prompt_idx, prompt in enumerate(battery["prompts"]):
            for run_idx in range(battery["runs_per_prompt"]):
                text, truth = generate_answer(rng, engine, brands_by_name, prompt_idx)
                records.append(
                    {
                        "engine": engine["id"],
                        "prompt_idx": prompt_idx,
                        "run": run_idx,
                        "text": text,
                        "truth": truth,
                        "extracted": extract(text, brands),
                    }
                )
    canonical = json.dumps(
        [{k: r[k] for k in ("engine", "prompt_idx", "run", "text")} for r in records],
        sort_keys=True,
    )
    return records, hashlib.sha256(canonical.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------
def _mean_sd(values):
    if not values:
        return 0.0, 0.0
    mean = statistics.mean(values)
    sd = statistics.pstdev(values) if len(values) > 1 else 0.0
    return round(mean, 4), round(sd, 4)


def aggregate(records, battery):
    brands = [b["name"] for b in battery["brands"]]
    domain_by_brand = {b["domain"]: b["name"] for b in battery["brands"]}
    per_brand_runs = {name: [] for name in brands}
    per_brand_cite_runs = {name: [] for name in brands}
    per_brand_first = {name: [] for name in brands}
    per_brand_sentiment = {name: [] for name in brands}
    for record in records:
        mentions = record["extracted"]["mentions"]
        total = len(mentions)
        counts = {name: 0 for name in brands}
        sentiment_scores = {name: [] for name in brands}
        for mention in mentions:
            counts[mention["brand"]] += 1
            sentiment_scores[mention["brand"]].append(
                {"positive": 1, "neutral": 0, "negative": -1}[mention["sentiment"]]
            )
        cited_brands = {
            domain_by_brand[d]
            for d in record["extracted"]["citations"]
            if d in domain_by_brand
        }
        total_citations = len(record["extracted"]["citations"])
        first = mentions[0]["brand"] if mentions else None
        for name in brands:
            per_brand_runs[name].append(counts[name] / total if total else 0.0)
            brand_cites = sum(
                1 for d in record["extracted"]["citations"]
                if domain_by_brand.get(d) == name
            )
            per_brand_cite_runs[name].append(
                brand_cites / total_citations if total_citations else 0.0
            )
            per_brand_first[name].append(1.0 if first == name else 0.0)
            if sentiment_scores[name]:
                per_brand_sentiment[name].append(statistics.mean(sentiment_scores[name]))
    summary = {}
    for name in brands:
        sov_mean, sov_sd = _mean_sd(per_brand_runs[name])
        cite_mean, cite_sd = _mean_sd(per_brand_cite_runs[name])
        first_mean, _ = _mean_sd(per_brand_first[name])
        sent_mean, sent_sd = _mean_sd(per_brand_sentiment[name])
        summary[name] = {
            "share_of_voice_mean": sov_mean,
            "share_of_voice_sd": sov_sd,
            "citation_share_mean": cite_mean,
            "citation_share_sd": cite_sd,
            "first_mention_rate": first_mean,
            "mean_sentiment": sent_mean,
            "mean_sentiment_sd": sent_sd,
        }
    return summary


# ---------------------------------------------------------------------------
# Eval against the hand-labeled set
# ---------------------------------------------------------------------------
def evaluate_labels(labels, brands):
    tp = fp = fn = 0
    cite_tp = cite_fp = cite_fn = 0
    sentiment_agree = 0
    sentiment_total = 0
    misses = []
    for answer in labels["answers"]:
        got = extract(answer["text"], brands)
        want_mentions = [(m["brand"], m["sentiment"]) for m in answer["mentions"]]
        got_mentions = [(m["brand"], m["sentiment"]) for m in got["mentions"]]
        want_brands = [b for b, _ in want_mentions]
        got_brands = [b for b, _ in got_mentions]
        for brand in set(want_brands) | set(got_brands):
            w = want_brands.count(brand)
            g = got_brands.count(brand)
            tp += min(w, g)
            fp += max(0, g - w)
            fn += max(0, w - g)
        # Sentiment agreement pairs mentions in order per brand.
        for brand in set(want_brands):
            want_s = [s for b, s in want_mentions if b == brand]
            got_s = [s for b, s in got_mentions if b == brand]
            for w_s, g_s in zip(want_s, got_s):
                sentiment_total += 1
                if w_s == g_s:
                    sentiment_agree += 1
                else:
                    misses.append(
                        {"id": answer["id"], "brand": brand,
                         "labeled": w_s, "extracted": g_s}
                    )
        want_cites = set(answer["citations"])
        got_cites = set(got["citations"])
        cite_tp += len(want_cites & got_cites)
        cite_fp += len(got_cites - want_cites)
        cite_fn += len(want_cites - got_cites)
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    cite_precision = cite_tp / (cite_tp + cite_fp) if cite_tp + cite_fp else 1.0
    cite_recall = cite_tp / (cite_tp + cite_fn) if cite_tp + cite_fn else 1.0
    return {
        "labeled_answers": len(labels["answers"]),
        "mention_precision": round(precision, 4),
        "mention_recall": round(recall, 4),
        "citation_precision": round(cite_precision, 4),
        "citation_recall": round(cite_recall, 4),
        "sentiment_agreement": round(sentiment_agree / sentiment_total, 4)
        if sentiment_total else 1.0,
        "sentiment_cases": sentiment_total,
        "sentiment_misses": misses,
    }


def evaluate_generator_consistency(records):
    agree = total = 0
    for record in records:
        truth = record["truth"]["mentions"]
        got = record["extracted"]["mentions"]
        truth_pairs = [(m["brand"], m["sentiment"]) for m in truth]
        got_pairs = [(m["brand"], m["sentiment"]) for m in got]
        total += max(len(truth_pairs), len(got_pairs))
        agree += sum(1 for t, g in zip(truth_pairs, got_pairs) if t == g)
    return {
        "answers": len(records),
        "mention_sentiment_pair_agreement": round(agree / total, 4) if total else 1.0,
    }


def build_report():
    verify_locks()
    battery = load_battery()
    labels = load_labels()
    records, dataset_hash = run_probe(battery)
    records_again, dataset_hash_again = run_probe(battery)
    label_eval = evaluate_labels(labels, battery["brands"])
    return {
        "mode": "visibility-probe",
        "note": (
            "Simulated answer engines (seeded, deterministic). Visibility "
            "numbers describe the probe on synthetic answers, not any real "
            "answer engine. Extraction is rule-based v1: sentence-window "
            "lexicon sentiment, no negation handling."
        ),
        "dataset": {
            "category": battery["category"],
            "prompts": len(battery["prompts"]),
            "engines": [e["id"] for e in battery["engines"]],
            "runs_per_prompt": battery["runs_per_prompt"],
            "answers_generated": len(records),
            "dataset_sha256": dataset_hash,
            "regeneration_byte_identical": dataset_hash == dataset_hash_again,
            "battery_sha256": sha256_of(BATTERY_PATH),
            "labels_sha256": sha256_of(LABELS_PATH),
        },
        "brands": aggregate(records, battery),
        "label_eval": label_eval,
        "generator_consistency": evaluate_generator_consistency(records),
    }


def main(argv=None):
    try:
        report = build_report()
    except TamperError as exc:
        print(f"TAMPER: {exc}", file=sys.stderr)
        return 1
    out = ROOT / "results" / "visibility.json"
    out.write_text(json.dumps(report, indent=1, sort_keys=True))
    docs_out = ROOT / "docs" / "visibility.json"
    docs_out.write_text(json.dumps(report, indent=1, sort_keys=True))
    le = report["label_eval"]
    print(f"answers generated: {report['dataset']['answers_generated']}")
    print(f"dataset sha256: {report['dataset']['dataset_sha256'][:16]}... "
          f"byte-identical regeneration: {report['dataset']['regeneration_byte_identical']}")
    print(f"hand-labeled eval: mention P/R {le['mention_precision']}/{le['mention_recall']}, "
          f"citation P/R {le['citation_precision']}/{le['citation_recall']}, "
          f"sentiment agreement {le['sentiment_agreement']} over {le['sentiment_cases']} mentions")
    for miss in le["sentiment_misses"]:
        print(f"  sentiment miss {miss['id']} {miss['brand']}: "
              f"labeled {miss['labeled']}, extracted {miss['extracted']}")
    print(f"generator consistency: "
          f"{report['generator_consistency']['mention_sentiment_pair_agreement']}")
    print(f"wrote {out} and {docs_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
