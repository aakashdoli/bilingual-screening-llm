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

import math
import os
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional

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
    format_utc_iso,
    mark_stale_sessions_abandoned,
    normalize_safety_reasons,
    recompute_session_score,
    utcnow,
)
from app.model import PHQ9ScorerService, build_default_scorer
from app.safety import HELPLINES, SAFE_CRISIS_RESPONSE, check_safety
from app.stt import is_empty_or_repeated_transcript
from src.phq9 import (
    DISCLAIMER_TEXT,
    HINDI_PHQ9_SOURCE,
    HINGLISH_VALIDATION_NOTE,
    PHQ9_ITEMS,
    PHQ9_OPENING_LINES,
    get_item_text,
    get_opening_line,
    get_question,
    get_speak_text,
)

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
    """Return opening line + exact item wording, plus Devanagari speech text for Hindi/Hinglish."""
    opening_line = get_opening_line(language)
    item_text = get_item_text(item, language)
    display_text = get_question(item, language)
    speak_text, speak_lang = get_speak_text(item, language)
    is_validated = language != "hinglish"
    return {
        "item": item,
        "total_questions": 9,
        "opening_line": opening_line,
        "item_text": item_text,
        "text": display_text,
        "speak_text": speak_text,
        "speak_lang": speak_lang,
        "is_validated": is_validated,
        "validation_note": None if is_validated else HINGLISH_VALIDATION_NOTE,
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
    score_source: str = "ai"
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
        "score_source": ans.score_source,
        "reviewer_score": ans.reviewer_score,
        "effective_score": ans.effective_score,
        "detected_language": ans.detected_language,
        "needs_followup": ans.needs_followup,
        "unanswered": ans.unanswered,
        "safety_flag": ans.safety_flag,
        "safety_reasons": ans.safety_reasons,
        "is_late_answer": ans.is_late_answer,
        "model_error": ans.model_error,
        "created_at": format_utc_iso(ans.created_at),
    }


def _serialize_alert(alert: ReviewerAlert) -> Dict[str, Any]:
    return {
        "id": alert.id,
        "answer_id": alert.answer_id,
        "alert_type": alert.alert_type,
        "question_number": alert.question_number,
        "reasons": alert.reasons,
        "created_at": format_utc_iso(alert.created_at),
        "seen_at": format_utc_iso(alert.seen_at),
    }


def _serialize_reviewer_session_summary(sess: ScreeningSession) -> Dict[str, Any]:
    return {
        "id": sess.id,
        "language": sess.language,
        "status": sess.status,
        "consent_at": format_utc_iso(sess.consent_at),
        "started_at": format_utc_iso(sess.started_at),
        "ended_at": format_utc_iso(sess.ended_at),
        "screening_total_score": sess.total_score,
        "score_complete": sess.score_complete,
        "has_reviewer_alert": sess.has_reviewer_alert,
        "alert_reasons": sess.alert_reasons,
        "alerts_count": len(sess.alerts),
        "unseen_alerts_count": sum(1 for al in sess.alerts if al.seen_at is None),
        "answers_count": len(sess.answers),
        "answers_deleted": bool(sess.answers_deleted),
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
        "answers_deleted": bool(sess.answers_deleted),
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
    clock: Optional[Callable[[], float]] = None,
    login_lockout_seconds: int = 30,
    reviewer_idle_timeout_seconds: Optional[int] = None,
    preload_models: Optional[bool] = None,
) -> FastAPI:
    should_preload = (
        preload_models
        if preload_models is not None
        else os.environ.get("PHQ9_PRELOAD_MODELS", "0").strip().lower() in ("1", "true", "yes")
    )

    state: Dict[str, Any] = {
        "scorer": scorer,
        "stt": stt_service,
        "session_factory": None,
        "database_url": database_url,
    }

    def get_scorer() -> PHQ9ScorerService:
        if state["scorer"] is None:
            state["scorer"] = build_default_scorer()
        return state["scorer"]

    def get_stt():
        if state["stt"] is None:
            from app.stt import WhisperSTT

            state["stt"] = WhisperSTT()
        return state["stt"]

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        if should_preload:
            sc = get_scorer()
            if hasattr(sc.generator, "preload"):
                sc.generator.preload()
            st = get_stt()
            if hasattr(st, "preload"):
                st.preload()
        yield

    app = FastAPI(
        title="Bilingual PHQ-9 Screening LLM Demo API",
        description=DISCLAIMER_TEXT,
        version="0.3.0",
        lifespan=_lifespan,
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
    db_write_lock = threading.Lock()
    stt_lock = threading.Lock()
    in_flight_lock = threading.Lock()
    in_flight_sessions: set[str] = set()
    login_lock = threading.Lock()
    login_clock = clock or time.monotonic
    login_state: Dict[str, Any] = {"failed_attempts": 0, "locked_until": 0.0}
    idle_timeout_s = (
        int(reviewer_idle_timeout_seconds)
        if reviewer_idle_timeout_seconds is not None
        else int(os.environ.get("REVIEWER_IDLE_TIMEOUT_SECONDS", str(30 * 60)))
    )
    reviewer_session_lock = threading.Lock()
    reviewer_sessions: Dict[str, float] = {}
    revoked_jtis: set[str] = set()

    def require_active_reviewer(payload: dict = Depends(require_reviewer)) -> dict:
        """Enforce server-side revocation (logout) and 30-minute server-side idle expiry."""
        jti = str(payload.get("jti") or "")
        now = float(login_clock())
        with reviewer_session_lock:
            if not jti or jti in revoked_jtis or jti not in reviewer_sessions:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Reviewer session has been logged out or is invalid.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            last_seen = float(reviewer_sessions[jti])
            if (now - last_seen) >= float(idle_timeout_s):
                reviewer_sessions.pop(jti, None)
                revoked_jtis.add(jti)
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Reviewer session expired after 30 minutes without activity.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            reviewer_sessions[jti] = now
        return payload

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
            "opening_lines": PHQ9_OPENING_LINES,
            "hindi_source": HINDI_PHQ9_SOURCE,
            "hinglish_validated": False,
            "hinglish_validation_note": HINGLISH_VALIDATION_NOTE,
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
        session_id: Optional[str] = Form(None),
        question_number: Optional[int] = Form(None),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        content_type = (audio.content_type or "").lower()
        suffix = Path(audio.filename or "").suffix.lower()
        if not suffix:
            if "webm" in content_type:
                suffix = ".webm"
            elif "mp4" in content_type or "m4a" in content_type or "aac" in content_type:
                suffix = ".mp4"
            elif "ogg" in content_type:
                suffix = ".ogg"
            else:
                suffix = ".wav"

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
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Audio transcription failed: {exc}",
            ) from exc
        finally:
            # Always delete audio right after transcription
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        transcript = (transcript or "").strip()

        # Run the safety word list on the RAW transcript immediately, BEFORE the user can edit/delete it!
        stt_svc = get_stt()
        used_model = (
            stt_svc.model_id_for_language(language)
            if hasattr(stt_svc, "model_id_for_language")
            else "openai/whisper-small"
        )
        raw_safety = check_safety(transcript, model_safety_flag=False)
        if raw_safety.triggered:
            reasons = normalize_safety_reasons(raw_safety.trigger_reasons)
            if session_id:
                try:
                    _record_late_safety_stop(
                        db=db,
                        session_id=session_id,
                        text=transcript,
                        input_type="voice",
                        expected_question=question_number,
                        safety_reasons=reasons,
                    )
                except HTTPException:
                    # Session ID not found; still return safety stop to the client
                    pass
            return {
                "text": transcript,
                "model": used_model,
                "is_empty_or_repeated": False,
                "safety_stopped": True,
                "safe_message": SAFE_CRISIS_RESPONSE,
                "helplines": HELPLINES,
                "disclaimer": DISCLAIMER_TEXT,
            }

        empty_or_rep = is_empty_or_repeated_transcript(transcript)
        return {
            "text": transcript,
            "model": used_model,
            "is_empty_or_repeated": empty_or_rep,
            "safety_stopped": False,
            "safe_message": None,
            "helplines": None,
            "disclaimer": DISCLAIMER_TEXT,
        }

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

    @app.delete("/sessions/{session_id}/answers")
    def delete_session_answers(session_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
        """Delete all saved answer text for a session while preserving any reviewer alerts.

        Used on the safety screen so the respondent can remove their written/spoken text
        while keeping the anonymous safety alert record (without answer text) for reviewers.
        """
        with db_write_lock:
            sess = db.scalar(
                select(ScreeningSession)
                .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
                .where(ScreeningSession.id == session_id)
            )
            if sess is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

            # Detach alert foreign keys before removing answer rows so alerts are preserved
            for alert in sess.alerts:
                alert.answer_id = None
            db.flush()

            for ans in list(sess.answers):
                db.delete(ans)
            sess.answers.clear()

            sess.answers_deleted = True
            sess.total_score = None
            sess.score_complete = False
            db.commit()

            return {
                "answers_deleted": True,
                "reviewer_alert_preserved": len(sess.alerts) > 0,
                "session_id": session_id,
                "disclaimer": DISCLAIMER_TEXT,
            }

    def _safety_stop_response(session_id: str, question_number: int, attempt_number: int) -> Dict[str, Any]:
        """Respondent-facing safety stop response: never includes internal safety_reasons."""
        return {
            "session_id": session_id,
            "question_number": question_number,
            "attempt_number": attempt_number,
            "status": "stopped_for_safety",
            "safety_stopped": True,
            "safe_message": SAFE_CRISIS_RESPONSE,
            "helplines": HELPLINES,
            "needs_followup": False,
            "marked_unanswered": False,
            "retry_due_to_model_error": False,
            "error": None,
            "next_question": None,
            "disclaimer": DISCLAIMER_TEXT,
        }

    def _idempotent_session_state_response(
        sess: ScreeningSession, matched_answer: ScreeningAnswer
    ) -> Dict[str, Any]:
        """Return current respondent-safe session state on a repeated request_id (e.g., lost reply)."""
        q_num = int(matched_answer.question_number)
        att_num = int(matched_answer.attempt_number)
        if sess.status == "stopped_for_safety":
            return _safety_stop_response(sess.id, q_num, att_num)

        if sess.status == "in_progress":
            same_question = q_num == int(sess.current_question)
            is_retry_error = bool(
                same_question and matched_answer.model_error and not matched_answer.unanswered
            )
            is_followup = bool(
                same_question
                and matched_answer.needs_followup
                and not matched_answer.unanswered
                and not is_retry_error
            )
            fu_lang = sess.language if sess.language in FOLLOWUP_PROMPTS else "english"
            return {
                "session_id": sess.id,
                "question_number": q_num,
                "attempt_number": att_num,
                "status": "in_progress",
                "safety_stopped": False,
                "safe_message": None,
                "helplines": None,
                "needs_followup": is_followup or is_retry_error,
                "followup_prompt": FOLLOWUP_PROMPTS[fu_lang] if is_followup else None,
                "remaining_followups": max(0, 3 - int(sess.current_attempts)) if is_followup else None,
                "remaining_retries": max(0, 3 - int(sess.current_attempts)) if is_retry_error else None,
                "marked_unanswered": bool(matched_answer.unanswered),
                "retry_due_to_model_error": is_retry_error,
                "error": (
                    "The scoring model returned an invalid response or encountered an error. "
                    "No score was guessed — please try sending your answer again."
                )
                if is_retry_error
                else None,
                "next_question": _question_payload(int(sess.current_question), sess.language),
                "disclaimer": DISCLAIMER_TEXT,
            }

        return {
            "session_id": sess.id,
            "question_number": q_num,
            "attempt_number": att_num,
            "status": sess.status,
            "safety_stopped": False,
            "safe_message": None,
            "helplines": None,
            "needs_followup": False,
            "followup_prompt": None,
            "marked_unanswered": bool(matched_answer.unanswered),
            "retry_due_to_model_error": False,
            "error": None,
            "next_question": None,
            "disclaimer": DISCLAIMER_TEXT,
        }

    def _record_late_safety_stop(
        db: Session,
        session_id: str,
        text: str,
        input_type: str,
        expected_question: Optional[int],
        safety_reasons: List[str],
    ) -> Dict[str, Any]:
        """Save a late/out-of-order safety answer without altering existing scores and lock session."""
        with db_write_lock:
            db.expire_all()
            sess = db.scalar(
                select(ScreeningSession)
                .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
                .where(ScreeningSession.id == session_id)
            )
            if sess is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

            q_num = int(expected_question) if expected_question is not None else int(sess.current_question)
            now = utcnow()
            ans = ScreeningAnswer(
                session_id=sess.id,
                question_number=q_num,
                attempt_number=0,
                answer_text=text,
                input_type=input_type,
                model_score=None,
                reviewer_score=None,
                detected_language=None,
                needs_followup=False,
                unanswered=False,
                safety_flag=True,
                is_late_answer=True,
                model_error=None,
                request_id=None,
            )
            ans.safety_reasons = safety_reasons
            db.add(ans)
            db.flush()

            alert = ReviewerAlert(
                session_id=sess.id,
                answer_id=ans.id,
                alert_type="safety_stop",
                question_number=q_num,
            )
            alert.reasons = safety_reasons
            db.add(alert)

            sess.status = "stopped_for_safety"
            sess.last_activity_at = now
            if sess.ended_at is None:
                sess.ended_at = now
            sess.has_reviewer_alert = True
            sess.alert_reasons = sess.alert_reasons + safety_reasons
            sess.answers.append(ans)
            recompute_session_score(sess)
            db.commit()
            return _safety_stop_response(sess.id, q_num, 0)

    @app.post("/sessions/{session_id}/answers")
    async def submit_answer(
        session_id: str,
        req: SubmitAnswerRequest,
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        text = req.text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="Answer text must not be empty.")

        # STEP 0 (FAST, BEFORE ANY 409 AND BEFORE MODEL):
        # Always run the word list immediately on every submitted answer.
        fast_safety = check_safety(text, model_safety_flag=False)
        fast_reasons = normalize_safety_reasons(fast_safety.trigger_reasons)

        # Check whether another answer is currently being processed for this session
        with in_flight_lock:
            already_in_flight = session_id in in_flight_sessions
            if not already_in_flight:
                in_flight_sessions.add(session_id)

        if already_in_flight:
            if fast_safety.triggered:
                return _record_late_safety_stop(
                    db=db,
                    session_id=session_id,
                    text=text,
                    input_type=req.input_type,
                    expected_question=req.expected_question,
                    safety_reasons=fast_reasons,
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An answer for this session is already being processed. Please wait.",
            )

        try:
            with db_write_lock:
                mark_stale_sessions_abandoned(db, timeout_minutes=abandon_timeout_minutes)
                sess = db.scalar(
                    select(ScreeningSession)
                    .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
                    .where(ScreeningSession.id == session_id)
                )
            if sess is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

            matched_dup_answer = (
                next((a for a in sess.answers if a.request_id == req.request_id), None)
                if req.request_id
                else None
            )
            is_dup_req = matched_dup_answer is not None
            is_stale_q = bool(
                req.expected_question is not None and req.expected_question != int(sess.current_question)
            )
            is_non_active = sess.status != "in_progress"

            # If word list triggered on any late / stale / duplicate / already-ended submission:
            # save as a late answer (preserving prior scores), set stopped_for_safety, alert reviewer,
            # and return the normal safety response with helplines (NOT a plain 409).
            if fast_safety.triggered and (is_non_active or is_dup_req or is_stale_q):
                return _record_late_safety_stop(
                    db=db,
                    session_id=session_id,
                    text=text,
                    input_type=req.input_type,
                    expected_question=req.expected_question,
                    safety_reasons=fast_reasons,
                )

            # Idempotent retry for lost responses: if this exact request_id was already saved,
            # return the current session state (200 OK) instead of an error or duplicate row.
            if matched_dup_answer is not None:
                return _idempotent_session_state_response(sess, matched_dup_answer)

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

            if is_stale_q:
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

            # Re-read fresh DB state under db_write_lock BEFORE writing!
            # If a concurrent safety answer stopped the session while the model was running,
            # stopped_for_safety is FINAL: do NOT alter status/scores, and return the safety response.
            with db_write_lock:
                db.expire_all()
                sess = db.scalar(
                    select(ScreeningSession)
                    .options(selectinload(ScreeningSession.answers), selectinload(ScreeningSession.alerts))
                    .where(ScreeningSession.id == session_id)
                )
                if sess is None:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
                if sess.status == "stopped_for_safety":
                    return _safety_stop_response(sess.id, question_num, attempt_num)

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
                        score_source=result.score_source if (result.valid_json and result.score is not None) else None,
                        reviewer_score=None,
                        detected_language=result.language if result.valid_json else None,
                        needs_followup=result.needs_followup,
                        unanswered=False,
                        safety_flag=True,
                        is_late_answer=False,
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

                    return _safety_stop_response(sess.id, question_num, attempt_num)

                # 2. Model crash or malformed JSON (safety did NOT trigger):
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
                            is_late_answer=False,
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
                        is_late_answer=False,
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

                # 3. Unclear answer: re-ask up to 2 times, then save unanswered on attempt 3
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
                            is_late_answer=False,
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
                        is_late_answer=False,
                        model_error=None,
                        request_id=req.request_id,
                    )
                    db.add(ans)
                    db.flush()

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
                    score_source=result.score_source,
                    reviewer_score=None,
                    detected_language=result.language,
                    needs_followup=False,
                    unanswered=False,
                    safety_flag=False,
                    is_late_answer=False,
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
        now = float(login_clock())

        with login_lock:
            if now < float(login_state["locked_until"]):
                retry_after = max(1, int(math.ceil(float(login_state["locked_until"]) - now)))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many failed login attempts. Try again in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)},
                )

        if not verify_password(req.password, pw_hash):
            with login_lock:
                login_state["failed_attempts"] = int(login_state["failed_attempts"]) + 1
                if login_state["failed_attempts"] >= 5:
                    login_state["locked_until"] = now + float(login_lockout_seconds)
                    login_state["failed_attempts"] = 0
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid reviewer password.",
            )

        with login_lock:
            login_state["failed_attempts"] = 0
            login_state["locked_until"] = 0.0

        token, ttl = create_access_token(secret=secret)
        from app.auth import verify_access_token

        parsed_tok = verify_access_token(token, secret)
        if parsed_tok and parsed_tok.get("jti"):
            with reviewer_session_lock:
                reviewer_sessions[str(parsed_tok["jti"])] = float(login_clock())
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": ttl,
            "idle_timeout_seconds": idle_timeout_s,
            "disclaimer": DISCLAIMER_TEXT,
        }

    @app.post("/reviewer/logout")
    def reviewer_logout(reviewer: dict = Depends(require_active_reviewer)) -> Dict[str, Any]:
        """Cancel the reviewer bearer token immediately on the server."""
        jti = str(reviewer.get("jti") or "")
        with reviewer_session_lock:
            if jti:
                reviewer_sessions.pop(jti, None)
                revoked_jtis.add(jti)
        return {"logged_out": True, "disclaimer": DISCLAIMER_TEXT}

    @app.get("/reviewer/sessions")
    def reviewer_list_sessions(
        _reviewer: dict = Depends(require_active_reviewer),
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
        _reviewer: dict = Depends(require_active_reviewer),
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
        _reviewer: dict = Depends(require_active_reviewer),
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

    @app.patch("/reviewer/sessions/{session_id}/alerts/{alert_id}/seen")
    def reviewer_mark_alert_seen(
        session_id: str,
        alert_id: int,
        _reviewer: dict = Depends(require_active_reviewer),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        """Mark a reviewer alert as seen and record the UTC timestamp."""
        sess = db.scalar(
            select(ScreeningSession)
            .options(selectinload(ScreeningSession.alerts))
            .where(ScreeningSession.id == session_id)
        )
        if sess is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
        target: Optional[ReviewerAlert] = next((al for al in sess.alerts if al.id == alert_id), None)
        if target is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found in session.")

        if target.seen_at is None:
            target.seen_at = utcnow()
            db.commit()
            db.refresh(target)

        return {
            "session_id": sess.id,
            "alert": _serialize_alert(target),
            "unseen_alerts_count": sum(1 for al in sess.alerts if al.seen_at is None),
            "disclaimer": DISCLAIMER_TEXT,
        }

    @app.delete("/reviewer/sessions/{session_id}")
    def reviewer_delete_session(
        session_id: str,
        _reviewer: dict = Depends(require_active_reviewer),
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
        _reviewer: dict = Depends(require_active_reviewer),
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
