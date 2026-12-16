"""FastAPI service for bilingual (English, Hindi, Hinglish) PHQ-9 voice/text screening.

Public / Respondent Endpoints (no PII collected; scores hidden from respondent):
  - GET    /health                          : service health + research disclaimer
  - GET    /questions                       : list all 9 PHQ-9 items (English, Hindi, Hinglish)
  - POST   /score                           : legacy single-answer scoring endpoint (kept compatible)
  - POST   /transcribe                      : Whisper (`openai/whisper-small`) STT; deletes audio immediately
  - POST   /sessions                        : start screening session (consent required)
  - GET    /sessions/{session_id}           : get respondent-safe session state
  - POST   /sessions/{session_id}/answers   : submit answer for server-chosen current question
  - DELETE /sessions/{session_id}           : delete session and all saved answers

Reviewer-Only Endpoints (protected server-side via Bearer token from env secrets):
  - POST   /reviewer/login
  - GET    /reviewer/sessions               : alerts first, then newest first
  - GET    /reviewer/sessions/{session_id}  : full session with answers, model/reviewer scores & alerts
  - PATCH  /reviewer/sessions/{session_id}/answers/{answer_id} : correct score (keeps model_score)
  - DELETE /reviewer/sessions/{session_id}
  - GET    /reviewer/export.csv             : formula-safe CSV export

DISCLAIMER: Research demo only — NOT a clinical diagnosis tool.
"""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import anyio
from fastapi import Depends, FastAPI, File, Form, HTTPException, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.auth import create_access_token, get_auth_config, require_reviewer, verify_password
from app.db import (
    ReviewerAlert,
    ScreeningAnswer,
    ScreeningSession,
    create_db_sessionmaker,
    export_sessions_csv,
    mark_stale_sessions_abandoned,
    normalize_safety_reasons,
    recompute_session_score,
    utcnow,
)
from app.model import PHQ9ScorerService, build_default_scorer
from app.safety import HELPLINES, SAFE_CRISIS_RESPONSE
from src.phq9 import DISCLAIMER_TEXT, PHQ9_ITEMS, get_question

VALID_SESSION_LANGUAGES = ("english", "hindi", "hinglish")

FOLLOWUP_PROMPTS: Dict[str, str] = {
    "english": (
        "Could you share roughly how often that happened over the last 2 weeks — "
        "for example, not at all, several days, more than half the days, or nearly every day?"
    ),
    "hindi": (
        "क्या आप थोड़ा साफ़ बता सकते हैं कि पिछले 2 हफ्तों में यह कितनी बार हुआ — "
        "जैसे बिल्कुल नहीं, कुछ दिन, आधे से ज़्यादा दिन, या लगभग हर दिन?"
    ),
    "hinglish": (
        "Kya aap rough idea de sakte hain ki pichle 2 hafton mein ye kitni baar hua — "
        "jaise bilkul nahi, kuch din, aadhe se zyada din, ya lagbhag har roz?"
    ),
}


def _question_payload(item: int, language: str) -> Dict[str, Any]:
    """Return display text plus Devanagari speech text for Hinglish TTS."""
    display_text = get_question(item, language)
    if language == "english":
        speak_text = get_question(item, "english")
        speak_lang = "en-IN"
    else:
        # Both Hindi and Hinglish speak the Devanagari version so hi-IN TTS sounds natural
        speak_text = get_question(item, "hindi")
        speak_lang = "hi-IN"
    return {
        "item": item,
        "total_questions": 9,
        "text": display_text,
        "speak_text": speak_text,
        "speak_lang": speak_lang,
    }


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------


class ScoreRequest(BaseModel):
    item: int = Field(..., ge=1, le=9, description="PHQ-9 item number (1 to 9).")
    text: str = Field(..., min_length=1, description="User free-text answer in English, Hindi, or Hinglish.")
    question: Optional[str] = Field(None, description="Optional custom question prompt override.")


class ScoreResponse(BaseModel):
    item: int
    score: Optional[int]
    language: str
    needs_followup: bool
    safety_flag: bool
    model_safety_flag: bool
    keyword_safety_flag: bool
    matched_safety_rules: List[str]
    halt_questionnaire: bool
    safe_message: Optional[str]
    valid_json: bool
    parse_error: Optional[str]
    disclaimer: str = DISCLAIMER_TEXT


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["english", "hindi", "hinglish"] = "hinglish"
    consent: bool = Field(..., description="Explicit user consent is required to start.")


class SubmitAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=4000)
    input_type: Literal["text", "voice"] = "text"
    expected_question: Optional[int] = Field(
        None,
        ge=1,
        le=9,
        description="Optional client-displayed question guard to reject stale double-clicks; server still decides question order.",
    )
    request_id: Optional[str] = Field(
        None,
        min_length=1,
        max_length=64,
        description="Optional client-generated idempotency key to prevent duplicate submissions.",
    )


class ReviewerLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(..., min_length=1)


class ReviewerScoreUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer_score: Optional[int] = Field(None, ge=0, le=3)


# ---------------------------------------------------------------------------
# Serialization Helpers
# ---------------------------------------------------------------------------


def _serialize_reviewer_answer(ans: ScreeningAnswer) -> Dict[str, Any]:
    return {
        "id": ans.id,
        "question_number": ans.question_number,
        "attempt_number": ans.attempt_number,
        "answer_text": ans.answer_text,
        "input_type": ans.input_type,
        "model_score": ans.model_score,
        "reviewer_score": ans.reviewer_score,
        "effective_score": ans.effective_score,
        "detected_language": ans.detected_language,
        "needs_followup": ans.needs_followup,
        "unanswered": ans.unanswered,
        "safety_flag": ans.safety_flag,
        "safety_reasons": ans.safety_reasons,
        "model_error": ans.model_error,
        "created_at": ans.created_at.isoformat() if ans.created_at else None,
    }


def _serialize_alert(alert: ReviewerAlert) -> Dict[str, Any]:
    return {
        "id": alert.id,
        "answer_id": alert.answer_id,
        "alert_type": alert.alert_type,
        "question_number": alert.question_number,
        "reasons": alert.reasons,
        "created_at": alert.created_at.isoformat() if alert.created_at else None,
    }


def _serialize_reviewer_session_summary(sess: ScreeningSession) -> Dict[str, Any]:
    return {
        "id": sess.id,
        "language": sess.language,
        "status": sess.status,
        "consent_at": sess.consent_at.isoformat() if sess.consent_at else None,
        "started_at": sess.started_at.isoformat() if sess.started_at else None,
        "ended_at": sess.ended_at.isoformat() if sess.ended_at else None,
        "screening_total_score": sess.total_score,
        "score_complete": sess.score_complete,
        "has_reviewer_alert": sess.has_reviewer_alert,
        "alert_reasons": sess.alert_reasons,
        "alerts_count": len(sess.alerts),
        "answers_count": len(sess.answers),
    }


def _serialize_respondent_session(sess: ScreeningSession) -> Dict[str, Any]:
    """Respondent-facing session view: NEVER includes numeric scores."""
    is_in_progress = sess.status == "in_progress"
    is_safety = sess.status == "stopped_for_safety"
    return {
        "session_id": sess.id,
        "language": sess.language,
        "status": sess.status,
        "current_question": sess.current_question if is_in_progress else None,
        "total_questions": 9,
        "current_attempts": sess.current_attempts,
        "question": _question_payload(sess.current_question, sess.language) if is_in_progress else None,
        "safety_stopped": is_safety,
        "safe_message": SAFE_CRISIS_RESPONSE if is_safety else None,
        "helplines": HELPLINES if is_safety else None,
        "disclaimer": DISCLAIMER_TEXT,
    }


# ---------------------------------------------------------------------------
# FastAPI App Factory
# ---------------------------------------------------------------------------


def create_app(
    scorer: Optional[PHQ9ScorerService] = None,
    stt_service: Any = None,
    database_url: Optional[str] = None,
    abandon_timeout_minutes: Optional[int] = None,
) -> FastAPI:
    app = FastAPI(
        title="Bilingual PHQ-9 Screening LLM Demo API",
        description=DISCLAIMER_TEXT,
        version="0.2.0",
    )

    cors_raw = os.environ.get("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    db_lock = threading.Lock()
    stt_lock = threading.Lock()
    in_flight_lock = threading.Lock()
    in_flight_sessions: set[str] = set()

    state: Dict[str, Any] = {
        "scorer": scorer,
        "stt": stt_service,
        "session_factory": None,
        "database_url": database_url,
    }

    def get_session_factory():
        if state["session_factory"] is None:
            with db_lock:
                if state["session_factory"] is None:
                    state["session_factory"] = create_db_sessionmaker(state["database_url"])
        return state["session_factory"]

    def get_db():
        db: Session = get_session_factory()()
        try:
            yield db
        finally:
            db.close()

    def get_scorer() -> PHQ9ScorerService:
        if state["scorer"] is None:
            state["scorer"] = build_default_scorer()
        return state["scorer"]

    def get_stt():
        if state["stt"] is None:
            from app.stt import WhisperSTT

            state["stt"] = WhisperSTT()
        return state["stt"]

    def _transcribe_sync(tmp_path: str, language: Optional[str]) -> str:
        with stt_lock:
            return get_stt().transcribe_file(tmp_path, language=language)

    # -----------------------------------------------------------------------
    # Existing / Core Endpoints
    # -----------------------------------------------------------------------

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {
            "status": "ok",
            "research_demo": True,
            "not_a_diagnosis_tool": True,
            "disclaimer": DISCLAIMER_TEXT,
        }

    @app.get("/questions")
    def questions() -> Dict[str, Any]:
        return {
            "disclaimer": DISCLAIMER_TEXT,
            "items": [
                {
                    "item": q.item,
                    "short_name": q.short_name,
                    "english": q.english,
                    "hindi": q.hindi,
                    "hinglish": q.hinglish,
                }
                for q in PHQ9_ITEMS
            ],
        }

    @app.post("/score", response_model=ScoreResponse)
    async def score_endpoint(req: ScoreRequest) -> ScoreResponse:
        text = req.text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="Answer text must not be empty.")
        q_text = req.question or get_question(req.item, "english")
        result = await get_scorer().score_answer_async(item=req.item, answer=text, question=q_text)
        payload = result.to_api_dict()
        payload["disclaimer"] = DISCLAIMER_TEXT
        return ScoreResponse(**payload)

    @app.post("/transcribe")
    async def transcribe_endpoint(
        audio: UploadFile = File(...),
        language: Optional[str] = Form(None),
    ) -> Dict[str, str]:
        suffix = Path(audio.filename or "audio.wav").suffix or ".wav"
        data = await audio.read()
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
        tmp_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(data)
                tmp.flush()
                tmp_path = tmp.name
            transcript = await anyio.to_thread.run_sync(_transcribe_sync, tmp_path, language)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        return {"text": transcript, "model": "openai/whisper-small"}

    # -----------------------------------------------------------------------
    # Respondent Session Endpoints (No PII; Server Controls Flow)
    # -----------------------------------------------------------------------

    @app.post("/sessions", status_code=status.HTTP_201_CREATED)
    def create_session(req: CreateSessionRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
        if not req.consent:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Explicit consent is required before starting this research screening demo.",
            )
        now = utcnow()
        sess = ScreeningSession(
            language=req.language,
            consent_given=True,
            consent_at=now,
            started_at=now,
            last_activity_at=now,
            status="in_progress",
            current_question=1,
            current_attempts=0,
            score_complete=False,
            has_reviewer_alert=False,
        )
        db.add(sess)
        db.commit()
        db.refresh(sess)
        return _serialize_respondent_session(sess)

    @app.get("/sessions/{session_id}")
    def get_session(session_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
        mark_stale_sessions_abandoned(db, timeout_minutes=abandon_timeout_minutes)
        sess = db.get(ScreeningSession, session_id)
        if sess is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
        return _serialize_respondent_session(sess)

    @app.post("/sessions/{session_id}/abandon")
    def abandon_session(session_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
        """Mark an in-progress session as abandoned when the respondent exits halfway.

        Never overwrites terminal statuses (`stopped_for_safety` or `completed`).
        """
        with in_flight_lock:
            if session_id in in_flight_sessions:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An answer for this session is currently being processed.",
                )
        sess = db.scalar(
            select(ScreeningSession)
            .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
            .where(ScreeningSession.id == session_id)
        )
        if sess is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
        if sess.status == "in_progress":
            sess.status = "abandoned"
            sess.ended_at = utcnow()
            sess.score_complete = False
            recompute_session_score(sess)
            db.commit()
            db.refresh(sess)
        return _serialize_respondent_session(sess)

    @app.delete("/sessions/{session_id}")
    def delete_session(session_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
        sess = db.get(ScreeningSession, session_id)
        if sess is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
        db.delete(sess)
        db.commit()
        return {"deleted": True, "session_id": session_id, "disclaimer": DISCLAIMER_TEXT}

    @app.post("/sessions/{session_id}/answers")
    async def submit_answer(
        session_id: str,
        req: SubmitAnswerRequest,
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        text = req.text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="Answer text must not be empty.")

        # Non-blocking per-session concurrency guard: rejects rapid double-clicks / concurrent
        # submissions immediately so a second request can never save duplicate rows or overwrite
        # a safety stop with "completed".
        with in_flight_lock:
            if session_id in in_flight_sessions:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An answer for this session is already being processed. Please wait.",
                )
            in_flight_sessions.add(session_id)

        try:
            mark_stale_sessions_abandoned(db, timeout_minutes=abandon_timeout_minutes)

            sess = db.scalar(
                select(ScreeningSession)
                .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
                .where(ScreeningSession.id == session_id)
            )
            if sess is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

            # Browser must NEVER be able to skip or continue past a safety stop
            if sess.status == "stopped_for_safety":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "message": "This screening session was stopped for safety and cannot continue.",
                        "status": "stopped_for_safety",
                        "safe_message": SAFE_CRISIS_RESPONSE,
                        "helplines": HELPLINES,
                    },
                )
            if sess.status != "in_progress":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Session is already {sess.status} and cannot accept more answers.",
                )

            # Optional idempotency / stale-question double-click guards
            if req.request_id and any(a.request_id == req.request_id for a in sess.answers):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Duplicate answer submission ignored.",
                )
            if req.expected_question is not None and req.expected_question != int(sess.current_question):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Stale submission: expected question {req.expected_question}, "
                        f"but session is currently on question {sess.current_question}."
                    ),
                )

            # Server decides the question number
            question_num = int(sess.current_question)
            q_text_en = get_question(question_num, "english")
            attempt_num = int(sess.current_attempts) + 1

            # Run LLM scoring in a worker thread guarded by inference lock
            result = await get_scorer().score_answer_async(
                item=question_num,
                answer=text,
                question=q_text_en,
            )
            safety_reasons = normalize_safety_reasons(result.safety_decision.trigger_reasons)
            now = utcnow()
            sess.last_activity_at = now

            # 1. Safety stop ALWAYS takes highest priority (even if model crashed or returned bad JSON)
            if result.safety_decision.triggered:
                ans = ScreeningAnswer(
                    session_id=sess.id,
                    question_number=question_num,
                    attempt_number=attempt_num,
                    answer_text=text,
                    input_type=req.input_type,
                    model_score=result.score if result.valid_json else None,
                    reviewer_score=None,
                    detected_language=result.language if result.valid_json else None,
                    needs_followup=result.needs_followup,
                    unanswered=False,
                    safety_flag=True,
                    model_error=result.model_error,
                    request_id=req.request_id,
                )
                ans.safety_reasons = safety_reasons
                db.add(ans)
                db.flush()

                alert = ReviewerAlert(
                    session_id=sess.id,
                    answer_id=ans.id,
                    alert_type="safety_stop",
                    question_number=question_num,
                )
                alert.reasons = safety_reasons
                db.add(alert)

                sess.status = "stopped_for_safety"
                sess.ended_at = now
                sess.has_reviewer_alert = True
                sess.alert_reasons = sess.alert_reasons + safety_reasons
                sess.answers.append(ans)
                recompute_session_score(sess)
                db.commit()

                return {
                    "session_id": sess.id,
                    "question_number": question_num,
                    "attempt_number": attempt_num,
                    "status": "stopped_for_safety",
                    "safety_stopped": True,
                    "safety_reasons": safety_reasons,
                    "safe_message": SAFE_CRISIS_RESPONSE,
                    "helplines": HELPLINES,
                    "needs_followup": False,
                    "marked_unanswered": False,
                    "retry_due_to_model_error": False,
                    "error": None,
                    "next_question": None,
                    "disclaimer": DISCLAIMER_TEXT,
                }

            # 2. Model crash or malformed JSON (safety did NOT trigger):
            # Never guess a score. Allow up to 2 retries (3 attempts max); on attempt 3, mark
            # unanswered and, on Question 9, ALWAYS create a reviewer alert (never silent / never "no risk").
            if not result.valid_json or result.model_error:
                err_msg = result.model_error or result.parse_error or "Invalid model output"
                if attempt_num < 3:
                    ans = ScreeningAnswer(
                        session_id=sess.id,
                        question_number=question_num,
                        attempt_number=attempt_num,
                        answer_text=text,
                        input_type=req.input_type,
                        model_score=None,
                        reviewer_score=None,
                        detected_language=None,
                        needs_followup=True,
                        unanswered=False,
                        safety_flag=False,
                        model_error=err_msg,
                        request_id=req.request_id,
                    )
                    db.add(ans)
                    sess.current_attempts = attempt_num
                    db.commit()

                    return {
                        "session_id": sess.id,
                        "question_number": question_num,
                        "attempt_number": attempt_num,
                        "status": "in_progress",
                        "safety_stopped": False,
                        "safety_reasons": [],
                        "safe_message": None,
                        "helplines": None,
                        "needs_followup": True,
                        "followup_prompt": None,
                        "remaining_retries": 3 - attempt_num,
                        "marked_unanswered": False,
                        "retry_due_to_model_error": True,
                        "error": (
                            "The scoring model returned an invalid response or encountered an error. "
                            "No score was guessed — please try sending your answer again."
                        ),
                        "next_question": _question_payload(question_num, sess.language),
                        "disclaimer": DISCLAIMER_TEXT,
                    }

                # 3rd consecutive model failure on this question -> mark unanswered (never 0) and advance/finish
                ans = ScreeningAnswer(
                    session_id=sess.id,
                    question_number=question_num,
                    attempt_number=attempt_num,
                    answer_text=text,
                    input_type=req.input_type,
                    model_score=None,
                    reviewer_score=None,
                    detected_language=None,
                    needs_followup=True,
                    unanswered=True,
                    safety_flag=False,
                    model_error=err_msg,
                    request_id=req.request_id,
                )
                db.add(ans)
                db.flush()

                if question_num == 9:
                    reason = "item9_scoring_failed_after_retries"
                    alert = ReviewerAlert(
                        session_id=sess.id,
                        answer_id=ans.id,
                        alert_type="item9_model_error",
                        question_number=9,
                    )
                    alert.reasons = [reason]
                    db.add(alert)
                    sess.has_reviewer_alert = True
                    sess.alert_reasons = sess.alert_reasons + [reason]

                if question_num < 9:
                    sess.current_question = question_num + 1
                    sess.current_attempts = 0
                    next_q = _question_payload(sess.current_question, sess.language)
                else:
                    sess.status = "completed"
                    sess.ended_at = now
                    next_q = None

                sess.answers.append(ans)
                recompute_session_score(sess)
                db.commit()

                return {
                    "session_id": sess.id,
                    "question_number": question_num,
                    "attempt_number": attempt_num,
                    "status": sess.status,
                    "safety_stopped": False,
                    "safety_reasons": [],
                    "safe_message": None,
                    "helplines": None,
                    "needs_followup": False,
                    "followup_prompt": None,
                    "marked_unanswered": True,
                    "retry_due_to_model_error": False,
                    "error": (
                        "We could not score this question after multiple attempts, so it was saved as "
                        "unanswered for human review rather than guessing a score."
                    ),
                    "next_question": next_q,
                    "disclaimer": DISCLAIMER_TEXT,
                }

            # 3. Unclear answer: re-ask up to 2 times (attempts 1 & 2), then save as unanswered on attempt 3
            if result.needs_followup or result.score is None:
                if attempt_num < 3:
                    ans = ScreeningAnswer(
                        session_id=sess.id,
                        question_number=question_num,
                        attempt_number=attempt_num,
                        answer_text=text,
                        input_type=req.input_type,
                        model_score=None,
                        reviewer_score=None,
                        detected_language=result.language,
                        needs_followup=True,
                        unanswered=False,
                        safety_flag=False,
                        model_error=None,
                        request_id=req.request_id,
                    )
                    db.add(ans)
                    sess.current_attempts = attempt_num
                    db.commit()

                    fu_lang = sess.language if sess.language in FOLLOWUP_PROMPTS else "english"
                    return {
                        "session_id": sess.id,
                        "question_number": question_num,
                        "attempt_number": attempt_num,
                        "status": "in_progress",
                        "safety_stopped": False,
                        "safety_reasons": [],
                        "safe_message": None,
                        "helplines": None,
                        "needs_followup": True,
                        "followup_prompt": FOLLOWUP_PROMPTS[fu_lang],
                        "remaining_followups": 3 - attempt_num,
                        "marked_unanswered": False,
                        "retry_due_to_model_error": False,
                        "error": None,
                        "next_question": _question_payload(question_num, sess.language),
                        "disclaimer": DISCLAIMER_TEXT,
                    }

                # Attempt 3 still unclear -> mark unanswered (NEVER count as 0, total incomplete)
                ans = ScreeningAnswer(
                    session_id=sess.id,
                    question_number=question_num,
                    attempt_number=attempt_num,
                    answer_text=text,
                    input_type=req.input_type,
                    model_score=None,
                    reviewer_score=None,
                    detected_language=result.language,
                    needs_followup=True,
                    unanswered=True,
                    safety_flag=False,
                    model_error=None,
                    request_id=req.request_id,
                )
                db.add(ans)
                db.flush()

                # Question 9 still unclear after 2 re-asks -> create reviewer alert (NEVER treat as no risk)
                if question_num == 9:
                    reason = "item9_unanswered_after_2_reasks"
                    alert = ReviewerAlert(
                        session_id=sess.id,
                        answer_id=ans.id,
                        alert_type="item9_unanswered",
                        question_number=9,
                    )
                    alert.reasons = [reason]
                    db.add(alert)
                    sess.has_reviewer_alert = True
                    sess.alert_reasons = sess.alert_reasons + [reason]

                if question_num < 9:
                    sess.current_question = question_num + 1
                    sess.current_attempts = 0
                    next_q = _question_payload(sess.current_question, sess.language)
                else:
                    sess.status = "completed"
                    sess.ended_at = now
                    next_q = None

                sess.answers.append(ans)
                recompute_session_score(sess)
                db.commit()

                return {
                    "session_id": sess.id,
                    "question_number": question_num,
                    "attempt_number": attempt_num,
                    "status": sess.status,
                    "safety_stopped": False,
                    "safety_reasons": [],
                    "safe_message": None,
                    "helplines": None,
                    "needs_followup": False,
                    "followup_prompt": None,
                    "marked_unanswered": True,
                    "retry_due_to_model_error": False,
                    "error": None,
                    "next_question": next_q,
                    "disclaimer": DISCLAIMER_TEXT,
                }

            # 4. Clear valid score (0..3) and no safety trigger
            ans = ScreeningAnswer(
                session_id=sess.id,
                question_number=question_num,
                attempt_number=attempt_num,
                answer_text=text,
                input_type=req.input_type,
                model_score=int(result.score),
                reviewer_score=None,
                detected_language=result.language,
                needs_followup=False,
                unanswered=False,
                safety_flag=False,
                model_error=None,
                request_id=req.request_id,
            )
            db.add(ans)

            if question_num < 9:
                sess.current_question = question_num + 1
                sess.current_attempts = 0
                next_q = _question_payload(sess.current_question, sess.language)
            else:
                sess.status = "completed"
                sess.ended_at = now
                next_q = None

            sess.answers.append(ans)
            recompute_session_score(sess)
            db.commit()

            return {
                "session_id": sess.id,
                "question_number": question_num,
                "attempt_number": attempt_num,
                "status": sess.status,
                "safety_stopped": False,
                "safety_reasons": [],
                "safe_message": None,
                "helplines": None,
                "needs_followup": False,
                "followup_prompt": None,
                "marked_unanswered": False,
                "retry_due_to_model_error": False,
                "error": None,
                "next_question": next_q,
                "disclaimer": DISCLAIMER_TEXT,
            }
        finally:
            with in_flight_lock:
                in_flight_sessions.discard(session_id)

    # -----------------------------------------------------------------------
    # Reviewer-Only Endpoints (Protected Server-Side)
    # -----------------------------------------------------------------------

    @app.post("/reviewer/login")
    def reviewer_login(req: ReviewerLoginRequest) -> Dict[str, Any]:
        pw_hash, secret = get_auth_config()
        if not verify_password(req.password, pw_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid reviewer password.",
            )
        token, ttl = create_access_token(secret=secret)
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": ttl,
            "disclaimer": DISCLAIMER_TEXT,
        }

    @app.get("/reviewer/sessions")
    def reviewer_list_sessions(
        _reviewer: dict = Depends(require_reviewer),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        mark_stale_sessions_abandoned(db, timeout_minutes=abandon_timeout_minutes)
        sessions = db.scalars(
            select(ScreeningSession)
            .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
            .order_by(desc(ScreeningSession.has_reviewer_alert), desc(ScreeningSession.started_at))
        ).all()
        return {
            "disclaimer": DISCLAIMER_TEXT,
            "count": len(sessions),
            "sessions": [_serialize_reviewer_session_summary(s) for s in sessions],
        }

    @app.get("/reviewer/sessions/{session_id}")
    def reviewer_get_session(
        session_id: str,
        _reviewer: dict = Depends(require_reviewer),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        mark_stale_sessions_abandoned(db, timeout_minutes=abandon_timeout_minutes)
        sess = db.scalar(
            select(ScreeningSession)
            .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
            .where(ScreeningSession.id == session_id)
        )
        if sess is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
        data = _serialize_reviewer_session_summary(sess)
        data["answers"] = [_serialize_reviewer_answer(a) for a in sess.answers]
        data["alerts"] = [_serialize_alert(al) for al in sess.alerts]
        data["disclaimer"] = DISCLAIMER_TEXT
        return data

    @app.patch("/reviewer/sessions/{session_id}/answers/{answer_id}")
    def reviewer_correct_score(
        session_id: str,
        answer_id: int,
        req: ReviewerScoreUpdateRequest,
        _reviewer: dict = Depends(require_reviewer),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        sess = db.scalar(
            select(ScreeningSession)
            .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
            .where(ScreeningSession.id == session_id)
        )
        if sess is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

        target: Optional[ScreeningAnswer] = next((a for a in sess.answers if a.id == answer_id), None)
        if target is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Answer not found in session.")

        # Preserve model_score untouched; only update reviewer_score
        target.reviewer_score = req.reviewer_score
        if req.reviewer_score is not None:
            target.unanswered = False
        recompute_session_score(sess)
        db.commit()
        db.refresh(target)

        return {
            "session_id": sess.id,
            "screening_total_score": sess.total_score,
            "score_complete": sess.score_complete,
            "answer": _serialize_reviewer_answer(target),
            "disclaimer": DISCLAIMER_TEXT,
        }

    @app.delete("/reviewer/sessions/{session_id}")
    def reviewer_delete_session(
        session_id: str,
        _reviewer: dict = Depends(require_reviewer),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        sess = db.get(ScreeningSession, session_id)
        if sess is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
        db.delete(sess)
        db.commit()
        return {"deleted": True, "session_id": session_id, "disclaimer": DISCLAIMER_TEXT}

    @app.get("/reviewer/export.csv")
    def reviewer_export_csv(
        _reviewer: dict = Depends(require_reviewer),
        db: Session = Depends(get_db),
    ) -> Response:
        mark_stale_sessions_abandoned(db, timeout_minutes=abandon_timeout_minutes)
        sessions = db.scalars(
            select(ScreeningSession)
            .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
            .order_by(desc(ScreeningSession.has_reviewer_alert), desc(ScreeningSession.started_at))
        ).all()
        csv_text = export_sessions_csv(list(sessions))
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="screening_sessions.csv"'},
        )

    return app


app = create_app()
