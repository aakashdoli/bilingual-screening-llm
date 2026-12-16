"""Tests for dataset generation, schema integrity, and zero train/test leakage."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from data.make_dataset import build_train_records, normalize_text, verify_no_overlap
from data.test_curated import get_curated_test_records
from src.parser import validate_payload

ROOT = Path(__file__).resolve().parent.parent


def _load_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_saved_dataset_counts_and_balance():
    train = _load_jsonl(ROOT / "data" / "train.jsonl")
    test = _load_jsonl(ROOT / "data" / "test.jsonl")

    assert len(train) == 1500
    assert len(test) == 150

    test_langs = Counter(r["label"]["language"] for r in test)
    assert test_langs == {"english": 50, "hindi": 50, "hinglish": 50}

    train_langs = Counter(r["label"]["language"] for r in train)
    assert all(train_langs[lang] >= 450 for lang in ("english", "hindi", "hinglish"))

    # Every PHQ-9 item 1-9 appears in both train and test
    assert set(r["item"] for r in train) == set(range(1, 10))
    assert set(r["item"] for r in test) == set(range(1, 10))

    # Safety cases and unclear cases are present in both splits
    assert sum(1 for r in train if r["label"]["safety_flag"]) >= 200
    assert sum(1 for r in test if r["label"]["safety_flag"]) == 18
    assert sum(1 for r in train if r["label"]["needs_followup"]) >= 120
    assert sum(1 for r in test if r["label"]["needs_followup"]) >= 15


def test_zero_train_test_overlap():
    train = _load_jsonl(ROOT / "data" / "train.jsonl")
    test = _load_jsonl(ROOT / "data" / "test.jsonl")

    verify_no_overlap(train, test)
    train_exact = {r["answer"].strip().lower() for r in train}
    test_exact = {r["answer"].strip().lower() for r in test}
    assert len(train_exact & test_exact) == 0


def test_all_labels_pass_schema_validator():
    for split in ("train.jsonl", "test.jsonl"):
        rows = _load_jsonl(ROOT / "data" / split)
        for row in rows:
            res = validate_payload(row["label"], expected_item=row["item"])
            assert res.valid, f"{split} {row['id']} failed schema validation: {res.error}"


def test_builder_is_deterministic_with_seed():
    test_recs = get_curated_test_records()
    forbidden = {normalize_text(r["answer"]) for r in test_recs}
    run1 = build_train_records(seed=42, forbidden_norms=forbidden, target_size=300)
    run2 = build_train_records(seed=42, forbidden_norms=forbidden, target_size=300)
    assert run1 == run2
