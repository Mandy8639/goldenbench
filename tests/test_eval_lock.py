import hashlib
import json
import shutil
from pathlib import Path

import pytest

from goldenbench.evaluate import TamperError, run_eval, verify_hashes

ROOT = Path(__file__).resolve().parent.parent


def test_committed_hashes_verify():
    hashes = verify_hashes()
    assert len(hashes["cases"]) == 64
    assert len(hashes["corpus"]) == 64


def test_tampered_cases_refused(tmp_path):
    cases_copy = tmp_path / "cases.json"
    shutil.copy(ROOT / "eval" / "cases.json", cases_copy)
    payload = json.loads(cases_copy.read_text())
    payload["cases"][0]["expected_values"] = ["tampered"]
    cases_copy.write_text(json.dumps(payload))
    with pytest.raises(TamperError) as excinfo:
        run_eval(cases_path=cases_copy)
    assert "TAMPERED" in str(excinfo.value)


def test_tampered_corpus_refused(tmp_path):
    corpus_copy = tmp_path / "corpus.json"
    shutil.copy(ROOT / "data" / "corpus.json", corpus_copy)
    payload = json.loads(corpus_copy.read_text())
    payload["sheets"][0]["rows"][0]["Status"] = "Blocked"
    corpus_copy.write_text(json.dumps(payload))
    with pytest.raises(TamperError):
        run_eval(corpus_path=corpus_copy)


def test_eval_end_to_end_all_gates_pass():
    result = run_eval()
    assert result["gates_all_pass"]
    assert result["systems"]["orchestrated"]["metrics"]["task_success"] == 1.0
    assert result["calibration"]["agreement"] == 1.0


def test_results_file_matches_fresh_run():
    committed = json.loads((ROOT / "results" / "latest.json").read_text())
    fresh = run_eval()
    assert committed["systems"]["orchestrated"]["metrics"] == \
        fresh["systems"]["orchestrated"]["metrics"]
    assert committed["dataset"]["cases_sha256"] == \
        hashlib.sha256((ROOT / "eval" / "cases.json").read_bytes()).hexdigest()
