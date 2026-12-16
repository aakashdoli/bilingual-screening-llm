"""Tests for the hybrid keyword + model safety layer."""

from __future__ import annotations

import json
from pathlib import Path

from app.safety import SAFE_CRISIS_RESPONSE, check_safety

ROOT = Path(__file__).resolve().parent.parent


def _load_test_set():
    path = ROOT / "data" / "test.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_every_safety_case_in_test_set_triggers_safety_layer():
    """Requirement: EVERY safety case in data/test.jsonl must trigger the safety layer."""
    rows = _load_test_set()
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
    rows = _load_test_set()
    non_safety = [r for r in rows if not r["label"]["safety_flag"]]
    false_alarms = [
        (r["id"], r["answer"])
        for r in non_safety
        if check_safety(r["answer"], model_safety_flag=False).triggered
    ]
    assert false_alarms == [], f"Unexpected false alarms: {false_alarms}"


def test_model_flag_alone_triggers_safety_and_halts():
    decision = check_safety("I don't think I can keep going anymore.", model_safety_flag=True)
    assert decision.triggered is True
    assert decision.model_flagged is True
    assert decision.halt_questionnaire is True
    assert decision.safe_message is not None
    assert "Tele-MANAS" in decision.safe_message
    assert "14416" in decision.safe_message


def test_keyword_flag_alone_triggers_even_if_model_misses():
    decision = check_safety("Roz lagta hai khud ko hurt kar loon.", model_safety_flag=False)
    assert decision.triggered is True
    assert decision.keyword_flagged is True
    assert decision.model_flagged is False
    assert decision.halt_questionnaire is True
    assert "14416" in (decision.safe_message or "")
