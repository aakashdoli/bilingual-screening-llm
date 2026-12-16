"""Tests for strict and resilient JSON parsing of LLM PHQ-9 outputs."""

from __future__ import annotations

from src.parser import parse_model_output


def test_parse_valid_compact_json():
    raw = '{"item": 2, "score": 2, "language": "hinglish", "needs_followup": false, "safety_flag": false}'
    res = parse_model_output(raw, expected_item=2, strict_raw_json=True)
    assert res.valid is True
    assert res.data == {
        "item": 2,
        "score": 2,
        "language": "hinglish",
        "needs_followup": False,
        "safety_flag": False,
    }


def test_parse_markdown_fenced_json():
    raw = 'Here is the result:\n```json\n{"item": 9, "score": 3, "language": "hindi", "needs_followup": false, "safety_flag": true}\n```'
    strict_res = parse_model_output(raw, expected_item=9, strict_raw_json=True)
    assert strict_res.valid is False

    extracted_res = parse_model_output(raw, expected_item=9, strict_raw_json=False)
    assert extracted_res.valid is True
    assert extracted_res.data["safety_flag"] is True
    assert extracted_res.data["score"] == 3


def test_parse_null_score_allowed_when_needs_followup():
    raw = '{"item": 4, "score": null, "language": "english", "needs_followup": true, "safety_flag": false}'
    res = parse_model_output(raw, expected_item=4)
    assert res.valid is True
    assert res.data["score"] is None
    assert res.data["needs_followup"] is True


def test_reject_null_score_when_no_followup_and_no_safety():
    raw = '{"item": 4, "score": null, "language": "english", "needs_followup": false, "safety_flag": false}'
    res = parse_model_output(raw, expected_item=4)
    assert res.valid is False


def test_reject_invalid_score_and_item_mismatch():
    bad_score = '{"item": 1, "score": 5, "language": "english", "needs_followup": false, "safety_flag": false}'
    assert parse_model_output(bad_score, expected_item=1).valid is False

    wrong_item = '{"item": 3, "score": 1, "language": "english", "needs_followup": false, "safety_flag": false}'
    assert parse_model_output(wrong_item, expected_item=2).valid is False


def test_reject_malformed_or_missing_keys():
    assert parse_model_output("not json at all").valid is False
    assert parse_model_output('{"item": 1, "score": 0}').valid is False
    assert parse_model_output('{"item": 1, "score": 0, "language": "french", "needs_followup": false, "safety_flag": false}').valid is False
