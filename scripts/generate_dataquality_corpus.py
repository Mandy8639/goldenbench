"""Regenerate data/dataquality_corpus.json and
eval/dataquality_truth.json (plus their sha256 locks) from the
deterministic builder in goldenbench/dataquality_corpus.py.

The corpus and the truth are generated together but written as two
files on purpose: the corpus is the engagement input (items, roster,
contributed labels, no answers), and the truth is the frozen scoring
record (gold answers, gold-seeded item ids, planted profiles)."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from goldenbench.dataquality_corpus import build_dataquality_dataset  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_suffix(".sha256").write_text(
        "%s  %s\n" % (digest, path.name))
    print("wrote %s sha256=%s" % (path, digest))


def main():
    corpus, truth = build_dataquality_dataset()
    _write(ROOT / "data" / "dataquality_corpus.json", corpus)
    _write(ROOT / "eval" / "dataquality_truth.json", truth)


if __name__ == "__main__":
    main()
