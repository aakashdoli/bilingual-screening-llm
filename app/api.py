"""FastAPI service for bilingual (English, Hindi, Hinglish) PHQ-9 answer scoring.

Endpoints:
  - GET  /health     : service health + research disclaimer
  - GET  /questions  : list all 9 PHQ-9 items (English, Hindi, Hinglish)
  - POST /score      : score one free-text answer -> structured JSON + safety layer
  - POST /transcribe : optional Whisper (`openai/whisper-small`) speech-to-text

DISCLAIMER: Research demo only — NOT a clinical diagnosis tool.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.model import PHQ9ScorerService, build_default_scorer
from src.phq9 import DISCLAIMER_TEXT, PHQ9_ITEMS, get_question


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


def create_app(
    scorer: Optional[PHQ9ScorerService] = None,
    stt_service: Any = None,
) -> FastAPI:
    app = FastAPI(
        title="Bilingual PHQ-9 Screening LLM Demo API",
        description=DISCLAIMER_TEXT,
        version="0.1.0",
    )

    state: Dict[str, Any] = {
        "scorer": scorer,
        "stt": stt_service,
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
    def score_endpoint(req: ScoreRequest) -> ScoreResponse:
        text = req.text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="Answer text must not be empty.")
        q_text = req.question or get_question(req.item, "english")
        result = get_scorer().score_answer(item=req.item, answer=text, question=q_text)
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
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
            tmp.write(data)
            tmp.flush()
            transcript = get_stt().transcribe_file(tmp.name, language=language)
        return {"text": transcript, "model": "openai/whisper-small"}

    return app


app = create_app()
