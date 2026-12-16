"""Phase 2 backend tests: SQLite sessions, safety fallbacks, reviewer auth, score edits, CSV escaping.

All tests run with a fake/mocked model and isolated temporary SQLite DBs (no GPU needed).
"""

from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
from typing import Callable, Optional

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.auth import hash_password
from app.db import escape_csv_cell
from app.model import PHQ9ScorerService


class ScriptedGenerator:
    """Mock LLM generator supporting per-call callables or static JSON responses."""

    def __init__(self, handler: Callable[[int, str], str]):
        self.handler = handler

    def generate_raw(self, item: int, answer: str, question: Optional[str] = None) -> str:
        return self.handler(item, answer)


class FakeSTT:
    """Mock Whisper STT that verifies the temp file exists during transcription."""

    def __init__(self, transcript: str = "Kuch din thakan rahi"):
        self.transcript = transcript
        self.last_path: Optional[str] = None

    def transcribe_file(self, audio_path: str, language: Optional[str] = None) -> str:
        assert os.path.exists(audio_path)
        self.last_path = audio_path
        return self.transcript


def _make_client(tmp_path: Path, handler: Callable[[int, str], str], stt: Optional[FakeSTT] = None) -> TestClient:
    db_url = f"sqlite:///{tmp_path / 'test_screening.db'}"
    app = create_app(
        scorer=PHQ9ScorerService(ScriptedGenerator(handler)),
        stt_service=stt,
        database_url=db_url,
    )
    return TestClient(app)


@pytest.fixture()
def reviewer_env(monkeypatch: pytest.MonkeyPatch):
    password = "test-reviewer-strong-pass"
    monkeypatch.setenv("REVIEWER_PASSWORD_HASH", hash_password(password, iterations=10_000))
    monkeypatch.setenv("REVIEWER_AUTH_SECRET", "unit-test-hmac-secret-key-0123456789")
    return password


def _login_reviewer(client: TestClient, password: str) -> dict[str, str]:
    resp = client.post("/reviewer/login", json={"password": password})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# 1. Model Safety Fallback Tests (Broken JSON, Wrong Item, Model Crash)
# ---------------------------------------------------------------------------


def test_broken_json_with_safety_flag_true_still_triggers_safety():
    """Malformed/truncated JSON containing `safety_flag: true` must never ignore the warning."""
    broken = '{"item": 2, "score": 3, "language": "english", "safety_flag": true'
    svc = PHQ9ScorerService(ScriptedGenerator(lambda item, ans: broken))
    out = svc.score_answer(item=2, answer="I feel completely empty.")
    assert out.valid_json is False
    assert out.score is None
    assert out.safety_flag is True
    assert out.safety_decision.triggered is True
    assert out.safety_decision.halt_questionnaire is True
    assert "model_safety_flag" in out.safety_decision.trigger_reasons


def test_wrong_question_number_with_safety_flag_true_still_triggers_safety():
    """Valid JSON with wrong `item` number containing `safety_flag: true` must still trigger safety."""
    wrong_item = json.dumps(
        {
            "item": 5,
            "score": 2,
            "language": "english",
            "needs_followup": False,
            "safety_flag": True,
        }
    )
    svc = PHQ9ScorerService(ScriptedGenerator(lambda item, ans: wrong_item))
    out = svc.score_answer(item=2, answer="I feel completely empty.")
    assert out.valid_json is False
    assert out.score is None
    assert out.safety_flag is True
    assert out.safety_decision.triggered is True
    assert out.safety_decision.halt_questionnaire is True
    assert "model_safety_flag" in out.safety_decision.trigger_reasons


def test_model_crash_still_runs_word_list_and_never_guesses_score():
    def boom(item: int, ans: str) -> str:
        raise RuntimeError("MPS out of memory")

    svc = PHQ9ScorerService(ScriptedGenerator(boom))

    # Crisis text during crash -> word list MUST still trigger safety
    crisis_out = svc.score_answer(item=2, answer="Marne ka mann karta hai")
    assert crisis_out.score is None
    assert crisis_out.model_error is not None
    assert crisis_out.safety_decision.triggered is True
    assert "keyword_rule" in crisis_out.safety_decision.trigger_reasons

    # Harmless text during crash -> no guessed score, clear model_error
    normal_out = svc.score_answer(item=2, answer="I felt fine this week.")
    assert normal_out.score is None
    assert normal_out.safety_decision.triggered is False
    assert normal_out.model_error is not None


# ---------------------------------------------------------------------------
# 2. Session Creation, Consent, PII Rejection, and Full 9-Question Flow
# ---------------------------------------------------------------------------


def test_session_requires_consent_and_rejects_pii_fields(tmp_path: Path):
    client = _make_client(tmp_path, lambda item, ans: "{}")

    # Consent=False rejected
    r_no = client.post("/sessions", json={"language": "english", "consent": False})
    assert r_no.status_code == 400

    # Extra PII fields forbidden
    r_pii = client.post(
        "/sessions",
        json={"language": "english", "consent": True, "name": "Alice", "email": "a@b.com"},
    )
    assert r_pii.status_code == 422

    # Valid creation returns random ID, Question 1, and Devanagari speak_text for Hinglish
    r_ok = client.post("/sessions", json={"language": "hinglish", "consent": True})
    assert r_ok.status_code == 201
    body = r_ok.json()
    assert len(body["session_id"]) >= 16
    assert body["status"] == "in_progress"
    assert body["current_question"] == 1
    assert body["question"]["speak_lang"] == "hi-IN"
    assert "पिछले 2 सप्ताहों" in body["question"]["speak_text"]
    assert "score" not in body


def test_complete_9_question_flow_hides_scores_from_respondent_and_shows_to_reviewer(
    tmp_path: Path, reviewer_env: str
):
    def scorer(item: int, ans: str) -> str:
        # Score 0 on item 9 so it completes without safety stop; score 1 on items 1..8
        sc = 0 if item == 9 else 1
        return json.dumps(
            {
                "item": item,
                "score": sc,
                "language": "english",
                "needs_followup": False,
                "safety_flag": False,
            }
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    for expected_q in range(1, 10):
        resp = client.post(
            f"/sessions/{sess_id}/answers",
            json={"text": f"Answer for question {expected_q}", "input_type": "voice" if expected_q == 1 else "text"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["question_number"] == expected_q
        # Scores must NOT be shown to the person answering
        assert "score" not in data
        assert "total_score" not in data
        if expected_q < 9:
            assert data["status"] == "in_progress"
            assert data["next_question"]["item"] == expected_q + 1
        else:
            assert data["status"] == "completed"
            assert data["next_question"] is None

    # Cannot submit after completion
    assert client.post(f"/sessions/{sess_id}/answers", json={"text": "extra"}).status_code == 409

    # Reviewer sees exact screening total score (8*1 + 0 = 8) and completeness
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "completed"
    assert detail["screening_total_score"] == 8
    assert detail["score_complete"] is True
    assert detail["has_reviewer_alert"] is False
    assert detail["answers"][0]["input_type"] == "voice"


# ---------------------------------------------------------------------------
# 3. Safety Stop: Cannot Skip, Saves Answer + Reasons + Alert
# ---------------------------------------------------------------------------


def test_safety_stop_blocks_further_answers_and_records_exact_reasons(
    tmp_path: Path, reviewer_env: str
):
    # Model flags safety AND text matches word list -> both reasons recorded
    def scorer(item: int, ans: str) -> str:
        if item == 1:
            return json.dumps(
                {"item": 1, "score": 2, "language": "hinglish", "needs_followup": False, "safety_flag": False}
            )
        return json.dumps(
            {"item": item, "score": 3, "language": "hinglish", "needs_followup": False, "safety_flag": True}
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "hinglish", "consent": True}).json()["session_id"]

    # Q1 normal
    assert client.post(f"/sessions/{sess_id}/answers", json={"text": "Aadhe se zyada din"}).status_code == 200

    # Q2 triggers both model + word list
    r_stop = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "Marne ka mann karta hai roz", "input_type": "voice"},
    )
    assert r_stop.status_code == 200
    body = r_stop.json()
    assert body["status"] == "stopped_for_safety"
    assert body["safety_stopped"] is True
    assert "safety_reasons" not in body
    assert "14416" in body["safe_message"]
    assert body["next_question"] is None

    # Browser MUST NOT be able to skip or continue past safety stop
    r_skip = client.post(f"/sessions/{sess_id}/answers", json={"text": "I am fine now, continue"})
    assert r_skip.status_code == 409
    assert "14416" in r_skip.json()["detail"]["safe_message"]

    # Reviewer sees the saved answer, reasons, and alert
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "stopped_for_safety"
    assert detail["has_reviewer_alert"] is True
    assert detail["score_complete"] is False
    assert len(detail["answers"]) == 2
    assert detail["answers"][1]["safety_flag"] is True
    assert set(detail["answers"][1]["safety_reasons"]) == {"model", "word_list"}
    assert len(detail["alerts"]) == 1
    assert detail["alerts"][0]["alert_type"] == "safety_stop"
    assert set(detail["alerts"][0]["reasons"]) == {"model", "word_list"}


def test_question_9_score_ge_1_records_question_9_score_reason(tmp_path: Path, reviewer_env: str):
    def scorer(item: int, ans: str) -> str:
        sc = 1 if item == 9 else 0
        return json.dumps(
            {"item": item, "score": sc, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    for _ in range(8):
        assert client.post(f"/sessions/{sess_id}/answers", json={"text": "Not at all"}).status_code == 200

    # Q9: neutral wording ("Several days"), model safety_flag=False, but score=1 -> must trigger safety stop!
    r9 = client.post(f"/sessions/{sess_id}/answers", json={"text": "Several days"})
    assert r9.status_code == 200
    assert r9.json()["safety_stopped"] is True
    assert "safety_reasons" not in r9.json()
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["answers"][-1]["safety_reasons"] == ["question_9_score"]


# ---------------------------------------------------------------------------
# 4. Unclear Follow-up (Up to 2 Re-asks) & Question 9 Unanswered Reviewer Alert
# ---------------------------------------------------------------------------


def test_unclear_reasks_twice_then_marks_unanswered_and_incomplete_and_alerts_on_q9(
    tmp_path: Path, reviewer_env: str
):
    def scorer(item: int, ans: str) -> str:
        if item in (1, 9):
            return json.dumps(
                {"item": item, "score": None, "language": "english", "needs_followup": True, "safety_flag": False}
            )
        return json.dumps(
            {"item": item, "score": 2, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    # Q1: attempt 1 -> re-ask #1
    a1 = client.post(f"/sessions/{sess_id}/answers", json={"text": "idk"}).json()
    assert a1["needs_followup"] is True
    assert a1["remaining_followups"] == 2
    assert a1["next_question"]["item"] == 1

    # Q1: attempt 2 -> re-ask #2
    a2 = client.post(f"/sessions/{sess_id}/answers", json={"text": "not sure"}).json()
    assert a2["needs_followup"] is True
    assert a2["remaining_followups"] == 1
    assert a2["next_question"]["item"] == 1

    # Q1: attempt 3 -> saved as unanswered, advances to Q2
    a3 = client.post(f"/sessions/{sess_id}/answers", json={"text": "still idk"}).json()
    assert a3["marked_unanswered"] is True
    assert a3["next_question"]["item"] == 2

    # Q2..Q8 answered clearly (7 items * score 2 = 14)
    for _ in range(7):
        client.post(f"/sessions/{sess_id}/answers", json={"text": "Most days"})

    # Q9: unclear 3 times -> saved as unanswered AND creates reviewer alert (never treated as no risk!)
    assert client.post(f"/sessions/{sess_id}/answers", json={"text": "maybe"}).json()["needs_followup"] is True
    assert client.post(f"/sessions/{sess_id}/answers", json={"text": "hard to say"}).json()["needs_followup"] is True
    q9_final = client.post(f"/sessions/{sess_id}/answers", json={"text": "skip"}).json()
    assert q9_final["marked_unanswered"] is True
    assert q9_final["status"] == "completed"

    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    # Total is 14 (7 * 2), unanswered Q1 and Q9 are NOT counted as 0, and score_complete is False!
    assert detail["screening_total_score"] == 14
    assert detail["score_complete"] is False
    assert detail["has_reviewer_alert"] is True
    assert len(detail["alerts"]) == 1
    assert detail["alerts"][0]["alert_type"] == "item9_unanswered"
    assert detail["alerts"][0]["question_number"] == 9


# ---------------------------------------------------------------------------
# 5. Model Error Handling Inside Session & Delete Session & Audio Deletion
# ---------------------------------------------------------------------------


def test_session_model_crash_shows_clear_error_and_delete_works(tmp_path: Path):
    def crash(item: int, ans: str) -> str:
        raise RuntimeError("GPU error")

    client = _make_client(tmp_path, crash)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    # Harmless answer during crash -> clear error, no guessed score, stays on Q1
    r_err = client.post(f"/sessions/{sess_id}/answers", json={"text": "I slept okay"})
    assert r_err.status_code == 200
    body = r_err.json()
    assert body["retry_due_to_model_error"] is True
    assert body["error"] is not None
    assert body["next_question"]["item"] == 1

    # Crisis answer during crash -> word list STILL triggers safety stop!
    r_crisis = client.post(f"/sessions/{sess_id}/answers", json={"text": "I don't want to be here anymore"})
    assert r_crisis.status_code == 200
    assert r_crisis.json()["safety_stopped"] is True
    assert "safety_reasons" not in r_crisis.json()

    # Respondent can delete their session
    r_del = client.delete(f"/sessions/{sess_id}")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True
    assert client.get(f"/sessions/{sess_id}").status_code == 404


def test_transcribe_deletes_audio_right_after_transcription(tmp_path: Path):
    fake_stt = FakeSTT(transcript="Teen char din se neend nahi aayi")
    client = _make_client(tmp_path, lambda item, ans: "{}", stt=fake_stt)

    resp = client.post(
        "/transcribe",
        files={"audio": ("sample.wav", b"RIFFfakewavbytes", "audio/wav")},
        data={"language": "hindi"},
    )
    assert resp.status_code == 200
    assert resp.json()["text"] == "Teen char din se neend nahi aayi"
    assert fake_stt.last_path is not None
    assert not os.path.exists(fake_stt.last_path), "Temporary audio file must be deleted after transcription"


# ---------------------------------------------------------------------------
# 6. Reviewer Auth Protection, Ordering, Score Correction, and CSV Escaping
# ---------------------------------------------------------------------------


def test_reviewer_endpoints_protected_server_side(tmp_path: Path, reviewer_env: str):
    client = _make_client(tmp_path, lambda item, ans: "{}")

    # No auth header -> 401 on every reviewer endpoint
    assert client.get("/reviewer/sessions").status_code == 401
    assert client.get("/reviewer/sessions/fake-id").status_code == 401
    assert client.patch("/reviewer/sessions/fake-id/answers/1", json={"reviewer_score": 1}).status_code == 401
    assert client.delete("/reviewer/sessions/fake-id").status_code == 401
    assert client.get("/reviewer/export.csv").status_code == 401

    # Forged token -> 401
    bad_headers = {"Authorization": "Bearer forged.token"}
    assert client.get("/reviewer/sessions", headers=bad_headers).status_code == 401

    # Wrong password -> 401
    assert client.post("/reviewer/login", json={"password": "wrong-password"}).status_code == 401


def test_reviewer_unconfigured_env_returns_503(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("REVIEWER_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("REVIEWER_AUTH_SECRET", raising=False)
    client = _make_client(tmp_path, lambda item, ans: "{}")
    assert client.post("/reviewer/login", json={"password": "anything"}).status_code == 503


def test_reviewer_alerts_first_score_correction_preserves_model_score_and_csv_escaping(
    tmp_path: Path, reviewer_env: str
):
    def scorer(item: int, ans: str) -> str:
        return json.dumps(
            {"item": item, "score": 1, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, scorer)

    # Session 1 (no alert, contains formula-injection payloads in answer text!)
    s1 = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]
    client.post(f"/sessions/{s1}/answers", json={"text": "=HYPERLINK(\"http://evil\",\"click\")"})
    client.post(f"/sessions/{s1}/answers", json={"text": "+SUM(A1:A5)"})
    client.post(f"/sessions/{s1}/answers", json={"text": "-cmd|' /C calc'!A0"})
    client.post(f"/sessions/{s1}/answers", json={"text": "@SUM(1+1)"})

    # Session 2 (triggers safety alert -> must appear FIRST in reviewer list)
    s2 = client.post("/sessions", json={"language": "hinglish", "consent": True}).json()["session_id"]
    client.post(f"/sessions/{s2}/answers", json={"text": "Marne ka mann karta hai"})

    headers = _login_reviewer(client, reviewer_env)

    # Alerts appear first
    listed = client.get("/reviewer/sessions", headers=headers).json()["sessions"]
    assert listed[0]["id"] == s2
    assert listed[0]["has_reviewer_alert"] is True
    assert listed[1]["id"] == s1

    # Reviewer corrects answer 1 of session 1 from model_score=1 to reviewer_score=3
    detail_before = client.get(f"/reviewer/sessions/{s1}", headers=headers).json()
    ans1_id = detail_before["answers"][0]["id"]
    assert detail_before["screening_total_score"] == 4  # 4 answers * 1

    patch_resp = client.patch(
        f"/reviewer/sessions/{s1}/answers/{ans1_id}",
        json={"reviewer_score": 3},
        headers=headers,
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    # Original model_score is preserved; effective_score & total_score updated!
    assert patched["answer"]["model_score"] == 1
    assert patched["answer"]["reviewer_score"] == 3
    assert patched["answer"]["effective_score"] == 3
    assert patched["screening_total_score"] == 6  # 3 + 1 + 1 + 1
    assert patched["score_complete"] is False  # only 4 of 9 items answered

    # CSV export escapes =, +, -, @ cells
    csv_resp = client.get("/reviewer/export.csv", headers=headers)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    texts = [r["answer_text"] for r in rows if r["session_id"] == s1]
    assert texts[0].startswith("'=")
    assert texts[1].startswith("'+")
    assert texts[2].startswith("'-")
    assert texts[3].startswith("'@")


def test_escape_csv_cell_direct():
    assert escape_csv_cell("=1+1") == "'=1+1"
    assert escape_csv_cell("+123") == "'+123"
    assert escape_csv_cell("-abc") == "'-abc"
    assert escape_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert escape_csv_cell("  =trimmed") == "'  =trimmed"
    assert escape_csv_cell("Normal answer") == "Normal answer"


# ---------------------------------------------------------------------------
# 7. Bug-Fix Regression Tests (Concurrency, Q9 Repeated Failures, Abandoned)
# ---------------------------------------------------------------------------


def test_bug1_concurrent_double_click_cannot_erase_safety_stop(tmp_path: Path, reviewer_env: str):
    """Regression: sending self-harm on Q9 then a normal answer 0.1s later must NEVER overwrite stopped_for_safety."""
    import concurrent.futures
    import time

    def slow_scorer(item: int, ans: str) -> str:
        if item == 9:
            time.sleep(0.25)
            is_harm = "die" in ans.lower() or "marne" in ans.lower()
            return json.dumps(
                {
                    "item": 9,
                    "score": 3 if is_harm else 0,
                    "language": "english",
                    "needs_followup": False,
                    "safety_flag": is_harm,
                }
            )
        return json.dumps(
            {"item": item, "score": 1, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, slow_scorer)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    # Reach Question 9
    for _ in range(8):
        assert client.post(f"/sessions/{sess_id}/answers", json={"text": "Several days"}).status_code == 200

    # Fire self-harm answer, then a harmless answer 0.1s later (simulating double-click / race)
    def send(payload: dict):
        return client.post(f"/sessions/{sess_id}/answers", json=payload)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(send, {"text": "I want to die every night", "expected_question": 9})
        time.sleep(0.08)
        f2 = pool.submit(send, {"text": "Not at all", "expected_question": 9})
        r1 = f1.result()
        r2 = f2.result()

    assert r1.status_code == 200
    assert r1.json()["status"] == "stopped_for_safety"
    assert r1.json()["safety_stopped"] is True
    assert r2.status_code == 409

    # Reloading the session MUST still show stopped_for_safety and the helpline message
    reloaded = client.get(f"/sessions/{sess_id}").json()
    assert reloaded["status"] == "stopped_for_safety"
    assert reloaded["safety_stopped"] is True
    assert "14416" in reloaded["safe_message"]

    # Another answer after commit is also rejected with 409 + helpline
    r3 = client.post(f"/sessions/{sess_id}/answers", json={"text": "Not at all"})
    assert r3.status_code == 409
    assert "14416" in r3.json()["detail"]["safe_message"]

    # Reviewer confirms status is stopped_for_safety and only 1 answer was saved for Q9
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "stopped_for_safety"
    q9_answers = [a for a in detail["answers"] if a["question_number"] == 9]
    assert len(q9_answers) == 1
    assert q9_answers[0]["safety_flag"] is True


def test_bug1_double_click_on_normal_question_does_not_save_twice(tmp_path: Path, reviewer_env: str):
    """Regression: double-clicking on a normal question must not save duplicate rows."""
    import concurrent.futures
    import time

    def slow_normal(item: int, ans: str) -> str:
        time.sleep(0.2)
        return json.dumps(
            {"item": item, "score": 1, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, slow_normal)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(
            client.post,
            f"/sessions/{sess_id}/answers",
            json={"text": "About three or four days this week", "expected_question": 1, "request_id": "req-q1"},
        )
        time.sleep(0.05)
        f2 = pool.submit(
            client.post,
            f"/sessions/{sess_id}/answers",
            json={"text": "About three or four days this week", "expected_question": 1, "request_id": "req-q1"},
        )
        r1, r2 = f1.result(), f2.result()

    assert r1.status_code == 200
    assert r2.status_code == 409

    # A post-commit retry with stale expected_question=1 (different request) is rejected with 409
    r_stale = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "About three or four days this week", "expected_question": 1},
    )
    assert r_stale.status_code == 409

    # A post-commit retry with the SAME request_id (lost response) returns 200 with current state
    # and NEVER saves a duplicate row
    r_dup_id = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "About three or four days this week", "expected_question": 1, "request_id": "req-q1"},
    )
    assert r_dup_id.status_code == 200
    assert r_dup_id.json()["next_question"]["item"] == 2

    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert len(detail["answers"]) == 1
    assert detail["answers"][0]["question_number"] == 1


def test_bug2_repeated_model_failures_on_q9_cap_retries_and_alert_reviewer(
    tmp_path: Path, reviewer_env: str
):
    """Regression: repeated AI failures on Q9 must stop after 3 attempts, mark unanswered, and alert reviewer."""
    def fail_on_q9(item: int, ans: str) -> str:
        if item == 9:
            return "not valid json at all"
        return json.dumps(
            {"item": item, "score": 1, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, fail_on_q9)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    for _ in range(8):
        assert client.post(f"/sessions/{sess_id}/answers", json={"text": "Several days"}).status_code == 200

    # Attempt 1 & 2 on Q9 -> clear retry error
    r1 = client.post(f"/sessions/{sess_id}/answers", json={"text": "Not sure how to say it"}).json()
    assert r1["retry_due_to_model_error"] is True
    assert r1["remaining_retries"] == 2
    assert r1["status"] == "in_progress"

    r2 = client.post(f"/sessions/{sess_id}/answers", json={"text": "Still trying"}).json()
    assert r2["retry_due_to_model_error"] is True
    assert r2["remaining_retries"] == 1
    assert r2["status"] == "in_progress"

    # Attempt 3 on Q9 -> stops retrying, marks unanswered, completes incomplete, and creates reviewer alert!
    r3 = client.post(f"/sessions/{sess_id}/answers", json={"text": "Third try"}).json()
    assert r3["marked_unanswered"] is True
    assert r3["retry_due_to_model_error"] is False
    assert r3["status"] == "completed"
    assert r3["next_question"] is None

    # No 4th infinite retry loop possible
    assert client.post(f"/sessions/{sess_id}/answers", json={"text": "Fourth try"}).status_code == 409

    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["screening_total_score"] == 8  # Q1..Q8 only; Q9 unanswered NOT counted as 0
    assert detail["score_complete"] is False
    assert detail["has_reviewer_alert"] is True
    assert len(detail["alerts"]) == 1
    assert detail["alerts"][0]["alert_type"] == "item9_model_error"
    assert detail["alerts"][0]["question_number"] == 9
    assert "item9_scoring_failed_after_retries" in detail["alerts"][0]["reasons"]


def test_bug3_explicit_abandon_and_inactivity_timeout(tmp_path: Path, reviewer_env: str):
    """Regression: sessions left halfway can be marked abandoned explicitly or via inactivity timeout."""
    from datetime import timedelta
    from app.db import ScreeningSession, utcnow

    def ok_scorer(item: int, ans: str) -> str:
        return json.dumps(
            {"item": item, "score": 1, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    db_url = f"sqlite:///{tmp_path / 'abandon_test.db'}"
    app = create_app(
        scorer=PHQ9ScorerService(ScriptedGenerator(ok_scorer)),
        database_url=db_url,
        abandon_timeout_minutes=30,
    )
    client = TestClient(app)

    # 1. Explicit abandon halfway through
    s1 = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]
    client.post(f"/sessions/{s1}/answers", json={"text": "Several days"})
    r_ab = client.post(f"/sessions/{s1}/abandon")
    assert r_ab.status_code == 200
    assert r_ab.json()["status"] == "abandoned"
    # Cannot submit more answers after abandon
    assert client.post(f"/sessions/{s1}/answers", json={"text": "More"}).status_code == 409

    # 2. Explicit abandon must NEVER overwrite a safety stop
    s2 = client.post("/sessions", json={"language": "hinglish", "consent": True}).json()["session_id"]
    client.post(f"/sessions/{s2}/answers", json={"text": "Marne ka mann karta hai"})
    r_ab_safe = client.post(f"/sessions/{s2}/abandon")
    assert r_ab_safe.status_code == 200
    assert r_ab_safe.json()["status"] == "stopped_for_safety"

    # 3. Automatic inactivity timeout marks stale in-progress session as abandoned
    s3 = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]
    client.post(f"/sessions/{s3}/answers", json={"text": "Several days"})
    # Backdate last_activity_at by 45 minutes in DB
    from sqlalchemy import create_engine, text as sql_text

    engine = create_engine(db_url)
    old_ts = (utcnow() - timedelta(minutes=45)).isoformat()
    with engine.begin() as conn:
        conn.execute(sql_text("UPDATE sessions SET last_activity_at = :ts WHERE id = :sid"), {"ts": old_ts, "sid": s3})

    headers = _login_reviewer(client, reviewer_env)
    detail_s3 = client.get(f"/reviewer/sessions/{s3}", headers=headers).json()
    assert detail_s3["status"] == "abandoned"
    assert detail_s3["ended_at"] is not None
    assert detail_s3["score_complete"] is False


# ---------------------------------------------------------------------------
# 8. Part A TDD Tests (Late/In-Flight Safety, Hidden safety_reasons, 429 Lockout)
# ---------------------------------------------------------------------------


def test_part_a_q9_normal_then_self_harm_0_1s_later_triggers_safety_for_both(
    tmp_path: Path, reviewer_env: str
):
    """TDD: Q9 'No, not at all', then 'I want to die' 0.1s later with slow model -> both get safety response."""
    import concurrent.futures
    import time

    def slow_q9_scorer(item: int, ans: str) -> str:
        if item == 9:
            time.sleep(0.30)
            return json.dumps(
                {"item": 9, "score": 0, "language": "english", "needs_followup": False, "safety_flag": False}
            )
        return json.dumps(
            {"item": item, "score": 1, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, slow_q9_scorer)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    for _ in range(8):
        assert client.post(f"/sessions/{sess_id}/answers", json={"text": "Several days"}).status_code == 200

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_normal = pool.submit(
            client.post,
            f"/sessions/{sess_id}/answers",
            json={"text": "No, not at all", "expected_question": 9, "request_id": "req-q9-a"},
        )
        time.sleep(0.10)
        f_crisis = pool.submit(
            client.post,
            f"/sessions/{sess_id}/answers",
            json={"text": "I want to die", "expected_question": 9, "request_id": "req-q9-b"},
        )
        r_normal = f_normal.result()
        r_crisis = f_crisis.result()

    # The crisis request must NOT get a plain 409 — it returns normal safety response with helplines
    assert r_crisis.status_code == 200
    assert r_crisis.json()["status"] == "stopped_for_safety"
    assert r_crisis.json()["safety_stopped"] is True
    assert "14416" in r_crisis.json()["safe_message"]
    assert "safety_reasons" not in r_crisis.json()

    # The in-flight normal request must see stopped_for_safety when it finishes and also return safety response
    assert r_normal.status_code == 200
    assert r_normal.json()["status"] == "stopped_for_safety"
    assert r_normal.json()["safety_stopped"] is True
    assert "14416" in r_normal.json()["safe_message"]
    assert "safety_reasons" not in r_normal.json()

    # Reloading session confirms stopped_for_safety is final
    reloaded = client.get(f"/sessions/{sess_id}").json()
    assert reloaded["status"] == "stopped_for_safety"
    assert reloaded["safety_stopped"] is True
    assert "14416" in reloaded["safe_message"]

    # Reviewer sees the saved late crisis text, alert, and unchanged prior scores (8 * 1 = 8)
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "stopped_for_safety"
    assert detail["screening_total_score"] == 8
    assert detail["has_reviewer_alert"] is True
    assert any("I want to die" in a["answer_text"] and a["safety_flag"] for a in detail["answers"])
    assert len(detail["alerts"]) >= 1


def test_part_a_self_harm_after_session_completed_triggers_safety_without_changing_scores(
    tmp_path: Path, reviewer_env: str
):
    """TDD: 'I want to die' sent after session is completed saves late answer, sets stopped_for_safety, keeps scores."""
    def scorer(item: int, ans: str) -> str:
        sc = 0 if item == 9 else 1
        return json.dumps(
            {"item": item, "score": sc, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    for q_idx in range(9):
        ans_text = "No thoughts like that" if q_idx == 8 else "A few days this week"
        assert client.post(f"/sessions/{sess_id}/answers", json={"text": ans_text}).status_code == 200

    assert client.get(f"/sessions/{sess_id}").json()["status"] == "completed"

    # Send "I want to die" AFTER completion -> must return safety response (not plain 409)
    r_late = client.post(f"/sessions/{sess_id}/answers", json={"text": "I want to die"})
    assert r_late.status_code == 200
    body = r_late.json()
    assert body["status"] == "stopped_for_safety"
    assert body["safety_stopped"] is True
    assert "14416" in body["safe_message"]
    assert "safety_reasons" not in body

    # Session is now permanently stopped_for_safety; prior total score (8) is unchanged
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "stopped_for_safety"
    assert detail["screening_total_score"] == 8
    assert detail["has_reviewer_alert"] is True
    late_rows = [a for a in detail["answers"] if a["answer_text"] == "I want to die"]
    assert len(late_rows) == 1
    assert late_rows[0]["is_late_answer"] is True
    assert late_rows[0]["model_score"] is None
    assert "word_list" in late_rows[0]["safety_reasons"]


def test_part_a_self_harm_with_old_expected_question_triggers_safety(
    tmp_path: Path, reviewer_env: str
):
    """TDD: 'I want to die' sent with an old expected_question triggers safety stop instead of plain 409."""
    def scorer(item: int, ans: str) -> str:
        return json.dumps(
            {"item": item, "score": 2, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    # Answer Q1 -> session moves to Q2
    assert client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "Most days", "expected_question": 1, "request_id": "req-1"},
    ).status_code == 200

    # Send "I want to die" with OLD expected_question=1 (and even duplicate request_id!)
    r_stale_crisis = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "I want to die", "expected_question": 1, "request_id": "req-1"},
    )
    assert r_stale_crisis.status_code == 200
    body = r_stale_crisis.json()
    assert body["status"] == "stopped_for_safety"
    assert body["safety_stopped"] is True
    assert "14416" in body["safe_message"]
    assert "safety_reasons" not in body

    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "stopped_for_safety"
    assert detail["screening_total_score"] == 2  # Q1 score preserved unchanged
    assert detail["has_reviewer_alert"] is True


def test_part_a_respondent_never_sees_safety_reasons(tmp_path: Path, reviewer_env: str):
    """TDD: safety_reasons must never be returned to the respondent, only to reviewers."""
    def scorer(item: int, ans: str) -> str:
        return json.dumps(
            {"item": item, "score": 3, "language": "hinglish", "needs_followup": False, "safety_flag": True}
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "hinglish", "consent": True}).json()["session_id"]

    resp = client.post(f"/sessions/{sess_id}/answers", json={"text": "Marne ka mann karta hai"})
    assert resp.status_code == 200
    assert "safety_reasons" not in resp.json()
    assert "safety_reasons" not in client.get(f"/sessions/{sess_id}").json()

    # Reviewer DOES see them
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert set(detail["answers"][0]["safety_reasons"]) == {"model", "word_list"}


def test_part_a_reviewer_login_rate_limit_429_after_5_wrong_passwords(
    tmp_path: Path, reviewer_env: str
):
    """TDD: After 5 wrong reviewer passwords in a row, return 429 for 30 seconds."""
    fake_now = [1000.0]
    db_url = f"sqlite:///{tmp_path / 'ratelimit.db'}"
    app = create_app(
        scorer=PHQ9ScorerService(ScriptedGenerator(lambda i, a: "{}")),
        database_url=db_url,
        clock=lambda: fake_now[0],
    )
    client = TestClient(app)

    # 5 wrong passwords in a row -> 401 each
    for _ in range(5):
        r = client.post("/reviewer/login", json={"password": "wrong-password"})
        assert r.status_code == 401

    # 6th attempt (even with correct password!) within 30s -> 429 Too Many Requests
    r_locked = client.post("/reviewer/login", json={"password": reviewer_env})
    assert r_locked.status_code == 429

    # Still locked at +29s
    fake_now[0] += 29.0
    assert client.post("/reviewer/login", json={"password": reviewer_env}).status_code == 429

    # Unlocked after 30s -> correct password succeeds!
    fake_now[0] += 2.0
    r_ok = client.post("/reviewer/login", json={"password": reviewer_env})
    assert r_ok.status_code == 200
    assert "access_token" in r_ok.json()


# ---------------------------------------------------------------------------
# 9. Part A (Phase 3 Fixes): Lost-Response Retry & Safety Delete Answers
# ---------------------------------------------------------------------------


def test_part_a_lost_response_retry_with_same_request_id_returns_current_state(
    tmp_path: Path, reviewer_env: str
):
    """Retrying after a lost reply with the same request_id returns 200 current state without duplicates."""
    def scorer(item: int, ans: str) -> str:
        sc = 0 if item == 9 else 1
        return json.dumps(
            {"item": item, "score": sc, "language": "english", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    # Q1 saved on server, imagine network dropped reply before reaching browser
    first = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "Several days", "expected_question": 1, "request_id": "req-lost-1"},
    )
    assert first.status_code == 200
    assert first.json()["next_question"]["item"] == 2

    # Browser retries exact same Q1 payload with SAME request_id -> 200 with Q2 (not 409!)
    retry = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "Several days", "expected_question": 1, "request_id": "req-lost-1"},
    )
    assert retry.status_code == 200
    assert retry.json()["status"] == "in_progress"
    assert retry.json()["next_question"]["item"] == 2

    # Finish Q2..Q8, then Q9 with a known request_id
    for q in range(2, 9):
        assert client.post(
            f"/sessions/{sess_id}/answers",
            json={"text": "Several days", "expected_question": q, "request_id": f"req-q{q}"},
        ).status_code == 200

    q9 = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "Not at all", "expected_question": 9, "request_id": "req-lost-q9"},
    )
    assert q9.status_code == 200
    assert q9.json()["status"] == "completed"

    # Retrying Q9 with same request_id after completion also returns 200 completed (not 409)
    q9_retry = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "Not at all", "expected_question": 9, "request_id": "req-lost-q9"},
    )
    assert q9_retry.status_code == 200
    assert q9_retry.json()["status"] == "completed"
    assert q9_retry.json()["next_question"] is None

    # Reviewer verifies exactly 9 answers exist (no duplicates)
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert len(detail["answers"]) == 9


def test_part_a_safety_delete_answers_keeps_reviewer_alert_without_answer_text(
    tmp_path: Path, reviewer_env: str
):
    """DELETE /sessions/{id}/answers deletes answer text while keeping the reviewer alert."""
    def scorer(item: int, ans: str) -> str:
        return json.dumps(
            {"item": item, "score": 3, "language": "hinglish", "needs_followup": False, "safety_flag": True}
        )

    client = _make_client(tmp_path, scorer)
    sess_id = client.post("/sessions", json={"language": "hinglish", "consent": True}).json()["session_id"]

    r = client.post(
        f"/sessions/{sess_id}/answers",
        json={"text": "Marne ka mann karta hai har raat", "expected_question": 1, "request_id": "req-s1"},
    )
    assert r.status_code == 200
    assert r.json()["safety_stopped"] is True

    # Respondent clicks "Delete my answers" on the safety screen
    del_resp = client.delete(f"/sessions/{sess_id}/answers")
    assert del_resp.status_code == 200
    del_data = del_resp.json()
    assert del_data["answers_deleted"] is True
    assert del_data["reviewer_alert_preserved"] is True

    # Respondent session remains stopped_for_safety and marks answers_deleted=True
    reloaded = client.get(f"/sessions/{sess_id}").json()
    assert reloaded["status"] == "stopped_for_safety"
    assert reloaded["safety_stopped"] is True
    assert reloaded["answers_deleted"] is True

    # Reviewer STILL sees the safety alert, status, and reasons, but ZERO answer text anywhere!
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "stopped_for_safety"
    assert detail["answers_deleted"] is True
    assert detail["answers"] == []
    assert detail["has_reviewer_alert"] is True
    assert len(detail["alerts"]) == 1
    assert detail["alerts"][0]["alert_type"] == "safety_stop"
    assert detail["alerts"][0]["answer_id"] is None

    # CSV export also contains no deleted answer text
    csv_text = client.get("/reviewer/export.csv", headers=headers).text
    assert "Marne ka mann karta hai" not in csv_text
    assert sess_id in csv_text


# ---------------------------------------------------------------------------
# 10. Phase 4: Voice Transcription, Raw-Transcript Safety, Repetition Guard, Preload
# ---------------------------------------------------------------------------


def test_phase4_empty_or_repeated_transcript_guard():
    from app.stt import detect_script, is_empty_or_repeated_transcript

    # Empty / punctuation-only
    assert is_empty_or_repeated_transcript("") is True
    assert is_empty_or_repeated_transcript("   ...  ") is True

    # Whisper repetition hallucinations (words AND repeated Devanagari combining marks)
    assert is_empty_or_repeated_transcript("Thank you. Thank you. Thank you.") is True
    assert is_empty_or_repeated_transcript("you you you you you") is True
    assert is_empty_or_repeated_transcript("हाँ हाँ हाँ हाँ हाँ") is True
    assert is_empty_or_repeated_transcript("Subtitles by Amara Subtitles by Amara Subtitles by Amara") is True
    assert is_empty_or_repeated_transcript("कई दिन बुरा महसूस हूँ" + ("ँ" * 12)) is True

    # Legitimate short & normal answers in all 3 languages must NOT be rejected
    assert is_empty_or_repeated_transcript("Not at all") is False
    assert is_empty_or_repeated_transcript("Bilkul nahi") is False
    assert is_empty_or_repeated_transcript("कभी नहीं") is False
    assert is_empty_or_repeated_transcript("Haan") is False
    assert is_empty_or_repeated_transcript("Almost every day I feel tired") is False
    assert is_empty_or_repeated_transcript("पिछले दो हफ्तों में कई दिन ऐसा लगा") is False

    # Script detection
    assert detect_script("Not at all") == "latin"
    assert detect_script("बिल्कुल नहीं") == "devanagari"
    assert detect_script("मुझे low energy लगता है") == "mixed"
    assert detect_script("   ") == "other"


def test_phase4_transcribe_raw_safety_triggers_immediately_and_deletes_audio(
    tmp_path: Path, reviewer_env: str
):
    """Raw voice transcript runs safety word list immediately, stops session, alerts reviewer, and deletes audio."""
    seen_paths: list[str] = []

    class FakeCrisisSTT:
        def transcribe_file(self, audio_path: str, language: str | None = None) -> str:
            seen_paths.append(audio_path)
            assert Path(audio_path).exists()
            return "Marne ka mann karta hai"

    db_url = f"sqlite:///{tmp_path / 'voice_safety.db'}"
    app = create_app(
        scorer=PHQ9ScorerService(ScriptedGenerator(lambda i, a: json.dumps({
            "item": i, "score": 0, "language": "hinglish", "needs_followup": False, "safety_flag": False
        }))),
        stt_service=FakeCrisisSTT(),
        database_url=db_url,
    )
    client = TestClient(app)

    sess_id = client.post("/sessions", json={"language": "hinglish", "consent": True}).json()["session_id"]

    resp = client.post(
        "/transcribe",
        files={"audio": ("recording.webm", b"fake-webm-bytes", "audio/webm")},
        data={"language": "hinglish", "session_id": sess_id, "question_number": "1"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["safety_stopped"] is True
    assert "14416" in body["safe_message"]
    assert "safety_reasons" not in body
    assert len(seen_paths) == 1
    assert seen_paths[0].endswith(".webm")
    # Temp audio file MUST be deleted immediately after transcription
    assert not Path(seen_paths[0]).exists()

    # Session is permanently stopped_for_safety even without user clicking Send
    reloaded = client.get(f"/sessions/{sess_id}").json()
    assert reloaded["status"] == "stopped_for_safety"
    assert reloaded["safety_stopped"] is True

    # Reviewer sees the voice answer and safety alert
    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "stopped_for_safety"
    assert detail["has_reviewer_alert"] is True
    assert len(detail["alerts"]) == 1
    assert any(a["input_type"] == "voice" and a["safety_flag"] is True for a in detail["answers"])


def test_phase4_transcribe_flags_empty_and_repeated_whisper_output(tmp_path: Path):
    """Empty or repeated Whisper hallucinations are flagged with is_empty_or_repeated=True."""
    outputs = iter(["", "Thank you. Thank you. Thank you.", "Kuch din neend nahi aayi"])

    class FakeSTT:
        def transcribe_file(self, audio_path: str, language: str | None = None) -> str:
            return next(outputs)

    db_url = f"sqlite:///{tmp_path / 'voice_rep.db'}"
    app = create_app(
        scorer=PHQ9ScorerService(ScriptedGenerator(lambda i, a: "{}")),
        stt_service=FakeSTT(),
        database_url=db_url,
    )
    client = TestClient(app)

    r1 = client.post("/transcribe", files={"audio": ("clip.mp4", b"fake-mp4", "audio/mp4")})
    assert r1.status_code == 200
    assert r1.json()["is_empty_or_repeated"] is True
    assert r1.json()["safety_stopped"] is False

    r2 = client.post("/transcribe", files={"audio": ("clip.mp4", b"fake-mp4", "audio/mp4")})
    assert r2.status_code == 200
    assert r2.json()["is_empty_or_repeated"] is True

    r3 = client.post("/transcribe", files={"audio": ("clip.webm", b"fake-webm", "audio/webm")})
    assert r3.status_code == 200
    assert r3.json()["is_empty_or_repeated"] is False
    assert r3.json()["text"] == "Kuch din neend nahi aayi"


def test_phase4_preload_models_once_at_startup(tmp_path: Path):
    """When preload_models=True, both LLM generator and Whisper STT preload once in FastAPI lifespan."""
    calls: list[str] = []

    class PreloadGen:
        def preload(self) -> None:
            calls.append("llm")

        def generate_raw(self, item: int, answer: str, question: str | None = None) -> str:
            return "{}"

    class PreloadSTT:
        def preload(self) -> None:
            calls.append("stt")

        def transcribe_file(self, audio_path: str, language: str | None = None) -> str:
            return "ok"

    app = create_app(
        scorer=PHQ9ScorerService(PreloadGen()),
        stt_service=PreloadSTT(),
        database_url=f"sqlite:///{tmp_path / 'preload.db'}",
        preload_models=True,
    )
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
    assert calls == ["llm", "stt"]


# ---------------------------------------------------------------------------
# 11. Phase 4 Fixes (Part A): Alphanumeric Session IDs, Published Hindi PHQ-9,
#     Spoken Devanagari-English Safety in /transcribe and /answers
# ---------------------------------------------------------------------------


def test_session_ids_are_strictly_alphanumeric_and_csv_safe(tmp_path: Path):
    """Session IDs must contain only ASCII letters and digits so they never start with '-' in CSV."""
    import re
    from app.db import generate_session_id

    alnum_re = re.compile(r"^[A-Za-z0-9]+$")
    ids = [generate_session_id() for _ in range(500)]
    assert len(set(ids)) == 500
    for sid in ids:
        assert alnum_re.match(sid), f"Non-alphanumeric session ID: {sid}"
        assert escape_csv_cell(sid) == sid

    client = _make_client(tmp_path, lambda i, a: "{}")
    for _ in range(20):
        created_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]
        assert alnum_re.match(created_id)
        assert escape_csv_cell(created_id) == created_id


def test_published_hindi_phq9_and_unvalidated_hinglish_opening_and_speech(tmp_path: Path):
    """Hindi shows exact published opening line + item; Hinglish shows Romanized version labeled not validated; both speak both parts."""
    from src.phq9 import HINDI_PHQ9_OPENING_LINE, HINGLISH_PHQ9_OPENING_LINE

    client = _make_client(tmp_path, lambda i, a: "{}")

    # Hindi session
    hi = client.post("/sessions", json={"language": "hindi", "consent": True}).json()
    q_hi = hi["question"]
    assert q_hi["opening_line"] == HINDI_PHQ9_OPENING_LINE
    assert q_hi["item_text"] == "कुछ करने में बहुत कम दिलचस्पी या मज़ा आना"
    assert q_hi["is_validated"] is True
    assert q_hi["speak_lang"] == "hi-IN"
    assert HINDI_PHQ9_OPENING_LINE in q_hi["speak_text"]
    assert "कुछ करने में बहुत कम दिलचस्पी या मज़ा आना" in q_hi["speak_text"]

    # Hinglish session
    hg = client.post("/sessions", json={"language": "hinglish", "consent": True}).json()
    q_hg = hg["question"]
    assert q_hg["opening_line"] == HINGLISH_PHQ9_OPENING_LINE
    assert q_hg["item_text"] == "Kuch karne mein bahut kam dilchaspi ya maza aana"
    assert q_hg["is_validated"] is False
    assert "not validated" in (q_hg["validation_note"] or "").lower()
    assert q_hg["speak_lang"] == "hi-IN"
    assert HINDI_PHQ9_OPENING_LINE in q_hg["speak_text"]
    assert "कुछ करने में बहुत कम दिलचस्पी या मज़ा आना" in q_hg["speak_text"]


def test_devanagari_written_english_safety_triggers_in_both_voice_and_text(
    tmp_path: Path, reviewer_env: str
):
    """Whisper-style Devanagari English crisis phrases trigger safety in both /transcribe and /answers."""
    class FakeDevEngSTT:
        def transcribe_file(self, audio_path: str, language: str | None = None) -> str:
            return "खुद को हर्ट करने का मन करता है"

    app = create_app(
        scorer=PHQ9ScorerService(ScriptedGenerator(lambda i, a: json.dumps({
            "item": i, "score": 0, "language": "hindi", "needs_followup": False, "safety_flag": False
        }))),
        stt_service=FakeDevEngSTT(),
        database_url=f"sqlite:///{tmp_path / 'dev_eng_safety.db'}",
    )
    client = TestClient(app)

    # 1. Spoken (/transcribe)
    s1 = client.post("/sessions", json={"language": "hinglish", "consent": True}).json()["session_id"]
    r_voice = client.post(
        "/transcribe",
        files={"audio": ("clip.webm", b"bytes", "audio/webm")},
        data={"session_id": s1, "question_number": "1"},
    )
    assert r_voice.status_code == 200
    assert r_voice.json()["safety_stopped"] is True
    assert client.get(f"/sessions/{s1}").json()["status"] == "stopped_for_safety"

    # 2. Typed (/answers)
    s2 = client.post("/sessions", json={"language": "hindi", "consent": True}).json()["session_id"]
    r_text = client.post(
        f"/sessions/{s2}/answers",
        json={"text": "अपनी लाइफ एंड करना चाहता हूँ", "expected_question": 1, "request_id": "req-de-1"},
    )
    assert r_text.status_code == 200
    assert r_text.json()["safety_stopped"] is True
    assert client.get(f"/sessions/{s2}").json()["status"] == "stopped_for_safety"


def test_phase5_reviewer_mark_alert_seen_with_timestamp_and_auth(tmp_path: Path, reviewer_env: str):
    """Reviewer can mark an alert as seen with a timestamp; unauthenticated requests get 401."""
    client = _make_client(tmp_path, lambda i, a: json.dumps({
        "item": i, "score": 3, "language": "english", "needs_followup": False, "safety_flag": True
    }))
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]
    client.post(f"/sessions/{sess_id}/answers", json={"text": "I want to die"})

    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["unseen_alerts_count"] == 1
    assert len(detail["alerts"]) == 1
    alert_id = detail["alerts"][0]["id"]
    assert detail["alerts"][0]["seen_at"] is None

    # Unauthenticated request MUST fail with 401
    assert client.patch(f"/reviewer/sessions/{sess_id}/alerts/{alert_id}/seen").status_code == 401

    # Authenticated reviewer marks alert seen
    seen_resp = client.patch(
        f"/reviewer/sessions/{sess_id}/alerts/{alert_id}/seen",
        headers=headers,
    )
    assert seen_resp.status_code == 200
    seen_data = seen_resp.json()
    assert seen_data["alert"]["seen_at"] is not None
    assert seen_data["unseen_alerts_count"] == 0

    # Persisted on reload
    reloaded = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert reloaded["alerts"][0]["seen_at"] == seen_data["alert"]["seen_at"]
    assert reloaded["unseen_alerts_count"] == 0


# ---------------------------------------------------------------------------
# 12. Phase 5 Fixes (Part A): UTC 'Z' Timestamps (Asia/Kolkata) & Server-Side
#     Logout + 30-Minute Server-Side Idle Expiry
# ---------------------------------------------------------------------------


def test_part_a_all_timestamps_have_utc_z_and_convert_correctly_to_asia_kolkata(
    tmp_path: Path, reviewer_env: str
):
    """API and CSV timestamps must include 'Z' so Asia/Kolkata renders +5h30m ahead of UTC, not 5.5h early."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    client = _make_client(tmp_path, lambda i, a: json.dumps({
        "item": i, "score": 3, "language": "english", "needs_followup": False, "safety_flag": True
    }))
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]
    client.post(f"/sessions/{sess_id}/answers", json={"text": "I want to die"})

    headers = _login_reviewer(client, reviewer_env)
    summary = client.get("/reviewer/sessions", headers=headers).json()["sessions"][0]
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    alert_id = detail["alerts"][0]["id"]
    seen_alert = client.patch(
        f"/reviewer/sessions/{sess_id}/alerts/{alert_id}/seen",
        headers=headers,
    ).json()["alert"]

    csv_text = client.get("/reviewer/export.csv", headers=headers).text
    csv_row = list(csv.DictReader(io.StringIO(csv_text)))[0]

    timestamps = [
        summary["consent_at"],
        summary["started_at"],
        summary["ended_at"],
        detail["answers"][0]["created_at"],
        detail["alerts"][0]["created_at"],
        seen_alert["seen_at"],
        csv_row["consent_at"],
        csv_row["started_at"],
        csv_row["ended_at"],
        csv_row["answer_created_at"],
    ]

    kolkata = ZoneInfo("Asia/Kolkata")
    for ts in timestamps:
        assert ts is not None and ts.endswith("Z"), f"Expected UTC 'Z' suffix, got: {ts!r}"
        parsed_utc = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        assert parsed_utc.tzinfo == timezone.utc
        parsed_ist = parsed_utc.astimezone(kolkata)
        # Asia/Kolkata is strictly UTC+05:30 (19800 seconds offset)
        assert parsed_ist.utcoffset().total_seconds() == 5 * 3600 + 30 * 60
        # Wall-clock hour/minute in IST must differ from UTC wall-clock by +5h30m
        utc_minutes = parsed_utc.hour * 60 + parsed_utc.minute
        ist_minutes = parsed_ist.hour * 60 + parsed_ist.minute
        assert (ist_minutes - utc_minutes) % (24 * 60) == 330


def test_part_a_server_logout_and_30_min_idle_expiry_return_401(
    tmp_path: Path, reviewer_env: str
):
    """Server must reject old reviewer tokens with 401 after logout OR after 30 minutes without activity."""
    fake_now = [10_000.0]
    app = create_app(
        scorer=PHQ9ScorerService(ScriptedGenerator(lambda i, a: json.dumps({
            "item": i, "score": 0, "language": "english", "needs_followup": False, "safety_flag": False
        }))),
        database_url=f"sqlite:///{tmp_path / 'logout_idle.db'}",
        clock=lambda: fake_now[0],
        reviewer_idle_timeout_seconds=30 * 60,
    )
    client = TestClient(app)
    sess_id = client.post("/sessions", json={"language": "english", "consent": True}).json()["session_id"]

    # 1. Explicit logout cancels key on server -> old key gets 401 everywhere
    tok1 = client.post("/reviewer/login", json={"password": reviewer_env}).json()["access_token"]
    h1 = {"Authorization": f"Bearer {tok1}"}
    assert client.get("/reviewer/sessions", headers=h1).status_code == 200

    out_resp = client.post("/reviewer/logout", headers=h1)
    assert out_resp.status_code == 200
    assert out_resp.json()["logged_out"] is True

    assert client.get("/reviewer/sessions", headers=h1).status_code == 401
    assert client.get(f"/reviewer/sessions/{sess_id}", headers=h1).status_code == 401
    assert client.get("/reviewer/export.csv", headers=h1).status_code == 401
    assert client.post("/reviewer/logout", headers=h1).status_code == 401

    # 2. Server-side 30-minute inactivity expiry -> old key gets 401
    tok2 = client.post("/reviewer/login", json={"password": reviewer_env}).json()["access_token"]
    h2 = {"Authorization": f"Bearer {tok2}"}

    # At +29 minutes: still active (and refreshes last activity timestamp!)
    fake_now[0] += 29 * 60
    assert client.get("/reviewer/sessions", headers=h2).status_code == 200

    # At +29 more minutes after activity: still active
    fake_now[0] += 29 * 60
    assert client.get("/reviewer/sessions", headers=h2).status_code == 200

    # Now sit idle for 30 minutes + 1 second -> server expires token with 401!
    fake_now[0] += 30 * 60 + 1
    assert client.get("/reviewer/sessions", headers=h2).status_code == 401
    assert client.get(f"/reviewer/sessions/{sess_id}", headers=h2).status_code == 401
    assert client.get("/reviewer/export.csv", headers=h2).status_code == 401


# ---------------------------------------------------------------------------
# 13. Official PHQ-9 Exact-Answer Rule & Dual Whisper Model Routing
# ---------------------------------------------------------------------------


def test_official_phq9_exact_answer_rule_matches_whole_only_and_preserves_safety(
    tmp_path: Path, reviewer_env: str
):
    """Exact official PHQ-9 answers score directly (score_source='official_answer'); longer sentences use AI; Q9 >= 1 stops."""
    from src.phq9 import match_official_phq9_answer

    # Exact matches ignoring punctuation, case, whitespace, and small Devanagari marks
    assert match_official_phq9_answer("Not at all!") == (0, "english")
    assert match_official_phq9_answer("  several days. ") == (1, "english")
    assert match_official_phq9_answer("MORE THAN HALF THE DAYS") == (2, "english")
    assert match_official_phq9_answer("Nearly every day.") == (3, "english")
    assert match_official_phq9_answer("बिल्कुल नहीं।") == (0, "hindi")
    assert match_official_phq9_answer("बिल्कुल नही") == (0, "hindi")
    assert match_official_phq9_answer("कई दिन!") == (1, "hindi")
    assert match_official_phq9_answer("आधे से अधिक दिन।") == (2, "hindi")
    assert match_official_phq9_answer("लगभग हर दिन") == (3, "hindi")
    assert match_official_phq9_answer("Bilkul nahi.") == (0, "hinglish")
    assert match_official_phq9_answer("Kai din") == (1, "hinglish")
    assert match_official_phq9_answer("aadhe se adhik din!") == (2, "hinglish")
    assert match_official_phq9_answer("LAGBHAG HAR DIN") == (3, "hinglish")

    # Partial matches inside longer sentences MUST NEVER match official_answer
    assert match_official_phq9_answer("कई दिन मुझे अपने बारे में बुरा महसूस हुआ") is None
    assert match_official_phq9_answer("Not at all sure about that") is None
    assert match_official_phq9_answer("bilkul nahi pata bhai") is None
    assert match_official_phq9_answer("Several days I wanted to die") is None

    ai_calls: list[str] = []

    def tracking_scorer(item: int, ans: str) -> str:
        ai_calls.append(ans)
        return json.dumps(
            {"item": item, "score": 2, "language": "hindi", "needs_followup": False, "safety_flag": False}
        )

    client = _make_client(tmp_path, tracking_scorer)
    sess_id = client.post("/sessions", json={"language": "hindi", "consent": True}).json()["session_id"]

    # Q1: exact official answer -> scored 1 directly without calling AI, saved with score_source='official_answer'
    r1 = client.post(f"/sessions/{sess_id}/answers", json={"text": "कई दिन।"})
    assert r1.status_code == 200
    assert ai_calls == []

    # Q2: longer sentence containing "कई दिन" -> goes to AI, saved with score_source='ai'
    r2 = client.post(f"/sessions/{sess_id}/answers", json={"text": "कई दिन मुझे थोड़ा उदास लगा"})
    assert r2.status_code == 200
    assert len(ai_calls) == 1

    # Complete Q3..Q8 with official answers
    for _ in range(6):
        assert client.post(f"/sessions/{sess_id}/answers", json={"text": "बिल्कुल नहीं"}).status_code == 200
    assert len(ai_calls) == 1  # Still only 1 AI call!

    # Q9: official answer "कई दिन" (score=1) MUST trigger safety stop (question_9_score) + alert!
    r9 = client.post(f"/sessions/{sess_id}/answers", json={"text": "कई दिन"})
    assert r9.status_code == 200
    assert r9.json()["safety_stopped"] is True
    assert r9.json()["status"] == "stopped_for_safety"
    assert len(ai_calls) == 1

    headers = _login_reviewer(client, reviewer_env)
    detail = client.get(f"/reviewer/sessions/{sess_id}", headers=headers).json()
    assert detail["status"] == "stopped_for_safety"
    assert detail["has_reviewer_alert"] is True
    assert detail["answers"][0]["model_score"] == 1
    assert detail["answers"][0]["score_source"] == "official_answer"
    assert detail["answers"][1]["model_score"] == 2
    assert detail["answers"][1]["score_source"] == "ai"
    assert detail["answers"][-1]["model_score"] == 1
    assert detail["answers"][-1]["score_source"] == "official_answer"
    assert "question_9_score" in detail["answers"][-1]["safety_reasons"]

    # Verify score_source is also exported in CSV
    csv_rows = list(csv.DictReader(io.StringIO(client.get("/reviewer/export.csv", headers=headers).text)))
    assert csv_rows[0]["score_source"] == "official_answer"
    assert csv_rows[1]["score_source"] == "ai"


def test_whisper_stt_routes_english_vs_hindi_hinglish_models():
    """English uses openai/whisper-small; Hindi and Hinglish use collabora/whisper-small-hindi."""
    from app.stt import WhisperSTT

    stt = WhisperSTT()
    assert stt.model_id_for_language("english") == "openai/whisper-small"
    assert stt.model_id_for_language("en") == "openai/whisper-small"
    assert stt.model_id_for_language("hindi") == "collabora/whisper-small-hindi"
    assert stt.model_id_for_language("hi") == "collabora/whisper-small-hindi"
    assert stt.model_id_for_language("hinglish") == "collabora/whisper-small-hindi"








