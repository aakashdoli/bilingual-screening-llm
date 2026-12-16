"""SQLite + SQLAlchemy persistence layer for screening sessions, answers, and reviewer alerts.

Design rules:
  - No PII collected (no names, phone numbers, or emails).
  - Never count unanswered questions as 0; mark `score_complete = False` if any item lacks a score.
  - Always preserve `model_score` when a reviewer sets `reviewer_score`.
  - Record exact safety trigger reasons (`model`, `word_list`, `question_9_score`, or several).
  - Escape CSV formula-injection characters (`=`, `+`, `-`, `@`, tab, CR) on export.
"""

from __future__ import annotations

import csv
import io
import json
import os
import secrets
import string
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)


_SESSION_ID_ALPHABET = string.ascii_letters + string.digits


def generate_session_id(length: int = 22) -> str:
    """Generate a cryptographically random alphanumeric session ID (letters + digits only).

    Avoids '-' and other symbols so session IDs are URL-safe and never trigger CSV formula escaping.
    """
    return "".join(secrets.choice(_SESSION_ID_ALPHABET) for _ in range(length))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def format_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    """Format a datetime (naive-from-SQLite or tz-aware) as explicit UTC ISO-8601 ending in 'Z'."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt_utc = dt.replace(tzinfo=timezone.utc)
    else:
        dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.isoformat().replace("+00:00", "Z")


class Base(DeclarativeBase):
    pass


class ScreeningSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_session_id)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    consent_given: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Allowed values: in_progress, completed, stopped_for_safety, abandoned
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="in_progress")
    current_question: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    current_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    score_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_reviewer_alert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    alert_reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    answers_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    answers: Mapped[List["ScreeningAnswer"]] = relationship(
        "ScreeningAnswer",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ScreeningAnswer.id",
    )
    alerts: Mapped[List["ReviewerAlert"]] = relationship(
        "ReviewerAlert",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ReviewerAlert.id",
    )

    @property
    def alert_reasons(self) -> List[str]:
        try:
            return list(json.loads(self.alert_reasons_json or "[]"))
        except Exception:
            return []

    @alert_reasons.setter
    def alert_reasons(self, reasons: List[str]) -> None:
        unique = list(dict.fromkeys(str(r) for r in reasons if r))
        self.alert_reasons_json = json.dumps(unique, ensure_ascii=False)


class ScreeningAnswer(Base):
    __tablename__ = "answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_number: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    input_type: Mapped[str] = mapped_column(String(16), nullable=False, default="text")
    model_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    score_source: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    reviewer_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    detected_language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    needs_followup: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    unanswered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    safety_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    safety_reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    is_late_answer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    model_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    session: Mapped[ScreeningSession] = relationship("ScreeningSession", back_populates="answers")

    @property
    def safety_reasons(self) -> List[str]:
        try:
            return list(json.loads(self.safety_reasons_json or "[]"))
        except Exception:
            return []

    @safety_reasons.setter
    def safety_reasons(self, reasons: List[str]) -> None:
        unique = list(dict.fromkeys(str(r) for r in reasons if r))
        self.safety_reasons_json = json.dumps(unique, ensure_ascii=False)

    @property
    def effective_score(self) -> Optional[int]:
        if self.reviewer_score is not None:
            return int(self.reviewer_score)
        if self.model_score is not None:
            return int(self.model_score)
        return None


class ReviewerAlert(Base):
    __tablename__ = "reviewer_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    answer_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("answers.id", ondelete="SET NULL"), nullable=True
    )
    # Allowed values: safety_stop, item9_unanswered
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    question_number: Mapped[int] = mapped_column(Integer, nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    session: Mapped[ScreeningSession] = relationship("ScreeningSession", back_populates="alerts")

    @property
    def reasons(self) -> List[str]:
        try:
            return list(json.loads(self.reasons_json or "[]"))
        except Exception:
            return []

    @reasons.setter
    def reasons(self, reasons: List[str]) -> None:
        unique = list(dict.fromkeys(str(r) for r in reasons if r))
        self.reasons_json = json.dumps(unique, ensure_ascii=False)


def normalize_safety_reasons(raw_reasons: List[str]) -> List[str]:
    """Map internal safety trigger codes to clear human/reviewer labels.

    Labels: `model`, `word_list`, `question_9_score`.
    """
    mapping = {
        "model_safety_flag": "model",
        "keyword_rule": "word_list",
        "item9_score_ge_1": "question_9_score",
    }
    out: List[str] = []
    for r in raw_reasons:
        label = mapping.get(r, r)
        if label not in out:
            out.append(label)
    return out


def recompute_session_score(session_obj: ScreeningSession) -> Tuple[Optional[int], bool]:
    """Recalculate total screening score and completeness from latest final answer per item.

    Rules:
      - Reviewer score overrides model score for total calculation, while `model_score`
        remains preserved on the answer row.
      - Unanswered items are NEVER counted as 0.
      - `score_complete` is True ONLY if all 9 PHQ-9 items have a numeric effective score
        and the session was not stopped for safety.
    """
    latest_by_item: Dict[int, ScreeningAnswer] = {}
    for ans in sorted(session_obj.answers, key=lambda a: (a.question_number, a.attempt_number, a.id or 0)):
        if ans.is_late_answer:
            continue
        latest_by_item[ans.question_number] = ans

    scores: List[int] = []
    for item_num in range(1, 10):
        ans = latest_by_item.get(item_num)
        if ans is not None and ans.effective_score is not None:
            scores.append(int(ans.effective_score))

    total = sum(scores) if scores else None
    complete = (len(scores) == 9) and (session_obj.status != "stopped_for_safety")
    session_obj.total_score = total
    session_obj.score_complete = complete
    return total, complete


def _ensure_sqlite_columns(engine) -> None:
    """Safely add newly introduced columns to an existing local SQLite DB if missing."""
    with engine.begin() as conn:
        sess_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(sessions)").fetchall()}
        if sess_cols and "last_activity_at" not in sess_cols:
            conn.exec_driver_sql("ALTER TABLE sessions ADD COLUMN last_activity_at DATETIME")
            conn.exec_driver_sql("UPDATE sessions SET last_activity_at = started_at WHERE last_activity_at IS NULL")
        if sess_cols and "answers_deleted" not in sess_cols:
            conn.exec_driver_sql("ALTER TABLE sessions ADD COLUMN answers_deleted BOOLEAN NOT NULL DEFAULT 0")
        ans_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(answers)").fetchall()}
        if ans_cols and "request_id" not in ans_cols:
            conn.exec_driver_sql("ALTER TABLE answers ADD COLUMN request_id VARCHAR(64)")
        if ans_cols and "is_late_answer" not in ans_cols:
            conn.exec_driver_sql("ALTER TABLE answers ADD COLUMN is_late_answer BOOLEAN NOT NULL DEFAULT 0")
        if ans_cols and "score_source" not in ans_cols:
            conn.exec_driver_sql("ALTER TABLE answers ADD COLUMN score_source VARCHAR(24)")
        alert_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(reviewer_alerts)").fetchall()}
        if alert_cols and "seen_at" not in alert_cols:
            conn.exec_driver_sql("ALTER TABLE reviewer_alerts ADD COLUMN seen_at DATETIME")


def mark_stale_sessions_abandoned(
    db: Session,
    timeout_minutes: Optional[int] = None,
    now: Optional[datetime] = None,
) -> int:
    """Mark `in_progress` sessions with no activity beyond `timeout_minutes` as `abandoned`.

    Terminal statuses (`completed`, `stopped_for_safety`, `abandoned`) are NEVER modified.
    """
    from datetime import timedelta
    from sqlalchemy import select

    minutes = (
        timeout_minutes
        if timeout_minutes is not None
        else int(os.environ.get("SESSION_ABANDON_TIMEOUT_MINUTES", "30"))
    )
    if minutes <= 0:
        return 0

    current_time = now or utcnow()
    cutoff = current_time - timedelta(minutes=minutes)

    in_progress = db.scalars(
        select(ScreeningSession).where(ScreeningSession.status == "in_progress")
    ).all()
    updated = 0
    for sess in in_progress:
        last_ts = sess.last_activity_at or sess.started_at
        if last_ts.tzinfo is None:
            last_ts = last_ts.replace(tzinfo=timezone.utc)
        if last_ts <= cutoff:
            sess.status = "abandoned"
            sess.ended_at = current_time
            sess.score_complete = False
            updated += 1
    if updated:
        db.commit()
    return updated


def create_db_sessionmaker(database_url: Optional[str] = None) -> sessionmaker[Session]:
    url = database_url or os.environ.get("DATABASE_URL", "sqlite:///./screening.db")
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args, future=True)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    Base.metadata.create_all(bind=engine)
    if url.startswith("sqlite"):
        _ensure_sqlite_columns(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def escape_csv_cell(value: Any) -> str:
    """Prevent CSV formula injection by prefixing risky leading characters with `'`.

    Also handles strings with leading whitespace before a formula trigger character.
    """
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip(" ")
    if text[0] in _CSV_FORMULA_PREFIXES or (stripped and stripped[0] in _CSV_FORMULA_PREFIXES):
        return "'" + text
    return text


def export_sessions_csv(sessions: List[ScreeningSession]) -> str:
    """Render sessions and answers as a formula-safe UTF-8 CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = [
        "session_id",
        "session_language",
        "session_status",
        "consent_at",
        "started_at",
        "ended_at",
        "screening_total_score",
        "score_complete",
        "has_reviewer_alert",
        "session_alert_reasons",
        "answer_id",
        "question_number",
        "attempt_number",
        "input_type",
        "answer_text",
        "model_score",
        "score_source",
        "reviewer_score",
        "effective_score",
        "detected_language",
        "needs_followup",
        "unanswered",
        "safety_flag",
        "safety_reasons",
        "is_late_answer",
        "model_error",
        "answer_created_at",
    ]
    writer.writerow(header)

    def _iso(dt: Optional[datetime]) -> str:
        return format_utc_iso(dt) or ""

    for sess in sessions:
        base_cols = [
            sess.id,
            sess.language,
            sess.status,
            _iso(sess.consent_at),
            _iso(sess.started_at),
            _iso(sess.ended_at),
            "" if sess.total_score is None else sess.total_score,
            sess.score_complete,
            sess.has_reviewer_alert,
            ";".join(sess.alert_reasons),
        ]
        if not sess.answers:
            writer.writerow([escape_csv_cell(c) for c in base_cols + [""] * 17])
            continue
        for ans in sess.answers:
            ans_cols = [
                ans.id,
                ans.question_number,
                ans.attempt_number,
                ans.input_type,
                ans.answer_text,
                "" if ans.model_score is None else ans.model_score,
                ans.score_source or "",
                "" if ans.reviewer_score is None else ans.reviewer_score,
                "" if ans.effective_score is None else ans.effective_score,
                ans.detected_language or "",
                ans.needs_followup,
                ans.unanswered,
                ans.safety_flag,
                ";".join(ans.safety_reasons),
                ans.is_late_answer,
                ans.model_error or "",
                _iso(ans.created_at),
            ]
            writer.writerow([escape_csv_cell(c) for c in base_cols + ans_cols])

    return buf.getvalue()
