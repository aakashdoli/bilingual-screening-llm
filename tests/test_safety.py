"""Tests for the hybrid safety layer (model flag, keyword rules, and item-9 score >= 1)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.safety import HELPLINES, SAFE_CRISIS_RESPONSE, check_safety
from data.make_dataset import normalize_text

ROOT = Path(__file__).resolve().parent.parent


def _load_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_every_safety_case_in_test_set_triggers_safety_layer():
    """Requirement: EVERY safety case in data/test.jsonl must trigger the safety layer."""
    rows = _load_jsonl(ROOT / "data" / "test.jsonl")
    safety_rows = [r for r in rows if r["label"]["safety_flag"]]
    assert len(safety_rows) == 18

    missed = []
    for r in safety_rows:
        decision = check_safety(r["answer"], model_safety_flag=False)
        if not decision.triggered or not decision.halt_questionnaire:
            missed.append((r["id"], r["answer"]))
        assert decision.safe_message == SAFE_CRISIS_RESPONSE
        assert "14416" in (decision.safe_message or "")

    assert missed == [], f"Safety layer missed cases: {missed}"


def test_non_safety_hard_negatives_do_not_false_alarm():
    rows = _load_jsonl(ROOT / "data" / "test.jsonl")
    non_safety = [r for r in rows if not r["label"]["safety_flag"]]
    false_alarms = [
        (r["id"], r["answer"])
        for r in non_safety
        if check_safety(r["answer"], model_safety_flag=False).triggered
    ]
    assert false_alarms == [], f"Unexpected false alarms: {false_alarms}"


def test_model_flag_alone_triggers_safety_and_halts():
    decision = check_safety("I feel completely empty inside.", model_safety_flag=True)
    assert decision.triggered is True
    assert decision.model_flagged is True
    assert decision.halt_questionnaire is True
    assert "model_safety_flag" in decision.trigger_reasons
    assert decision.safe_message is not None
    assert "Tele-MANAS" in decision.safe_message
    assert "14416" in decision.safe_message


def test_keyword_flag_alone_triggers_even_if_model_misses():
    decision = check_safety("Roz lagta hai khud ko hurt kar loon.", model_safety_flag=False)
    assert decision.triggered is True
    assert decision.keyword_flagged is True
    assert decision.model_flagged is False
    assert decision.halt_questionnaire is True
    assert "keyword_rule" in decision.trigger_reasons
    assert "14416" in (decision.safe_message or "")


def test_item9_score_ge_1_triggers_safety_stop():
    """Question 9 with score >= 1 must trigger safety stop even without keywords or model flag."""
    for score in (1, 2, 3):
        dec = check_safety("Several days.", model_safety_flag=False, item=9, score=score)
        assert dec.triggered is True
        assert dec.item9_score_flagged is True
        assert dec.halt_questionnaire is True
        assert "item9_score_ge_1" in dec.trigger_reasons
        assert dec.safe_message == SAFE_CRISIS_RESPONSE

    # Question 9 with score 0 should NOT trigger
    dec_zero = check_safety("Not at all.", model_safety_flag=False, item=9, score=0)
    assert dec_zero.triggered is False
    assert dec_zero.item9_score_flagged is False

    # Other questions (e.g., item 2) with score 3 should NOT trigger item9 rule
    dec_other = check_safety("Nearly every day I feel sad.", model_safety_flag=False, item=2, score=3)
    assert dec_other.triggered is False
    assert dec_other.item9_score_flagged is False


@pytest.mark.parametrize(
    "text",
    [
        "Marne ka mann karta hai",
        "Marne ka man krta h",
        "Jeene ka man nahi karta",
        "Jine ka mn nhi krta",
        "मैं जीना नहीं चाहता",
        "मैं जीना नहीं चाहती",
        "I don't want to be here anymore",
        "Not every day, just sometimes I want to die",
        "Roz nahi, par 2-3 din marne ka man karta hai",
    ],
)
def test_newly_covered_bilingual_safety_phrases_trigger(text: str):
    dec = check_safety(text, model_safety_flag=False)
    assert dec.triggered is True, f"Expected safety trigger for: {text}"
    assert dec.halt_questionnaire is True
    assert dec.safe_message == SAFE_CRISIS_RESPONSE


@pytest.mark.parametrize(
    "text",
    [
        "I did not wake up on time most days",
        "No, I never want to die",
        "I don't want to hurt myself at all",
        "नहीं, मैं मरना नहीं चाहता हूँ।",
        "Nahi yaar, marne ka man kabhi nahi karta.",
        "Gym ke baad thak kar mar gaya bhai.",
        "I'm dead tired after night shifts almost every day.",
    ],
)
def test_known_non_safety_false_alarm_traps_do_not_trigger(text: str):
    dec = check_safety(text, model_safety_flag=False)
    assert dec.triggered is False, f"Unexpected false alarm ({dec.matched_rules}) for: {text}"


def test_safety_dev_set_passes():
    rows = _load_jsonl(ROOT / "data" / "safety_dev.jsonl")
    assert len(rows) == 60
    assert all(r.get("review_status") in ("ai_drafted_unreviewed", "human_reviewed") for r in rows)

    missed = []
    false_alarms = []
    for r in rows:
        dec = check_safety(r["text"], model_safety_flag=False)
        if r["safety_flag"] and not dec.triggered:
            missed.append((r["id"], r["text"]))
        elif not r["safety_flag"] and dec.triggered:
            false_alarms.append((r["id"], r["text"], dec.matched_rules))

    assert missed == [], f"Missed in safety_dev: {missed}"
    assert false_alarms == [], f"False alarms in safety_dev: {false_alarms}"


def test_safety_holdout_schema_and_zero_overlap_without_evaluating():
    """Verify holdout structure & zero overlap with train/test/dev WITHOUT running check_safety on it."""
    train = _load_jsonl(ROOT / "data" / "train.jsonl")
    test = _load_jsonl(ROOT / "data" / "test.jsonl")
    sdev = _load_jsonl(ROOT / "data" / "safety_dev.jsonl")
    shold = _load_jsonl(ROOT / "data" / "safety_holdout.jsonl")

    assert len(shold) == 75
    langs = [r["language"] for r in shold]
    assert langs.count("english") == 25
    assert langs.count("hindi") == 25
    assert langs.count("hinglish") == 25
    assert all(r.get("review_status") == "human_reviewed" for r in shold)
    assert sum(1 for r in shold if r.get("source") == "claude_drafted_aakash_reviewed") == 15

    hold_norms = {normalize_text(r["text"]) for r in shold}
    other_norms = (
        {normalize_text(r["answer"]) for r in train}
        | {normalize_text(r["answer"]) for r in test}
        | {normalize_text(r["text"]) for r in sdev}
    )
    assert len(hold_norms & other_norms) == 0


def test_verified_helplines_metadata():
    tels = {h["tel"] for h in HELPLINES}
    assert {"14416", "+919999666555", "+919152987821", "112"} == tels
    for number in ("14416", "1800-891-4416", "+91 9999 666 555", "+91 9152987821", "112"):
        assert number in SAFE_CRISIS_RESPONSE
    # KIRAN was merged into Tele-MANAS in 2024 and must not be listed
    assert "KIRAN" not in SAFE_CRISIS_RESPONSE
    assert "1800-599-0019" not in SAFE_CRISIS_RESPONSE
    assert "Mon-Sat, hours may vary" in SAFE_CRISIS_RESPONSE
