"""Regenerate data/corpus.json (+ its sha256 lock) from the seeded builder."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from goldenbench.corpus import build_corpus  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def main():
    corpus = build_corpus()
    out = ROOT / "data" / "corpus.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(corpus, indent=2) + "\n")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    (ROOT / "data" / "corpus.sha256").write_text("%s  corpus.json\n" % digest)
    print("wrote %s sha256=%s" % (out, digest))


if __name__ == "__main__":
    main()
