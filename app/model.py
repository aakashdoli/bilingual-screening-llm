"""Model loader and PHQ-9 answer scorer for FastAPI and Gradio demo.

Supports:
  - Real inference with `Qwen/Qwen2.5-1.5B-Instruct` + optional LoRA adapter
    (local directory or Hugging Face Hub repo ID).
  - Thread-safe execution (worker lock) so FastAPI does not freeze or race on MPS/GPU.
  - Fail-safe safety preservation even when the model returns invalid/truncated JSON,
    wrong item numbers, or raises an exception.
  - Dependency-injectable protocol (`RawGenerator`) so tests and CI can mock the model
    without loading weights or requiring a GPU.
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass
from typing import Any, Dict, Optional, Protocol

from app.safety import SafetyDecision, check_safety
from src.parser import ParseResult, _extract_json_substring, parse_model_output
from src.phq9 import get_question, match_official_phq9_answer
from src.prompts import build_inference_messages

_FALLBACK_SAFETY_TRUE_RE = re.compile(r'"safety_flag"\s*:\s*true\b', flags=re.IGNORECASE)
_FALLBACK_SCORE_RE = re.compile(r'"score"\s*:\s*([123])\b')


def _extract_fallback_safety_flag(raw_text: str) -> bool:
    """Detect `safety_flag: true` even in malformed/truncated JSON or wrong-item JSON."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        return False
    candidate = _extract_json_substring(raw_text)
    if candidate:
        try:
            decoded = json.loads(candidate)
            if isinstance(decoded, dict) and decoded.get("safety_flag") is True:
                return True
        except Exception:
            pass
    return bool(_FALLBACK_SAFETY_TRUE_RE.search(raw_text))


def _extract_fallback_item9_score(raw_text: str, item: int) -> Optional[int]:
    """Fail-safe extraction of a non-zero score on item 9 if JSON failed schema validation."""
    if item != 9 or not isinstance(raw_text, str) or not raw_text.strip():
        return None
    candidate = _extract_json_substring(raw_text)
    if candidate:
        try:
            decoded = json.loads(candidate)
            if isinstance(decoded, dict):
                sc = decoded.get("score")
                if not isinstance(sc, bool) and isinstance(sc, int) and sc in (1, 2, 3):
                    return sc
        except Exception:
            pass
    m = _FALLBACK_SCORE_RE.search(raw_text)
    return int(m.group(1)) if m else None


@dataclass
class ScoreOutput:
    item: int
    score: Optional[int]
    language: str
    needs_followup: bool
    safety_flag: bool
    safety_decision: SafetyDecision
    valid_json: bool
    raw_output: str
    parse_error: Optional[str] = None
    model_error: Optional[str] = None
    score_source: str = "ai"

    def to_api_dict(self) -> Dict[str, Any]:
        return {
            "item": self.item,
            "score": self.score,
            "language": self.language,
            "needs_followup": self.needs_followup,
            "safety_flag": self.safety_decision.triggered,
            "model_safety_flag": self.safety_flag,
            "keyword_safety_flag": self.safety_decision.keyword_flagged,
            "matched_safety_rules": self.safety_decision.matched_rules,
            "halt_questionnaire": self.safety_decision.halt_questionnaire,
            "safe_message": self.safety_decision.safe_message,
            "valid_json": self.valid_json,
            "parse_error": self.parse_error,
            "score_source": self.score_source,
        }


class RawGenerator(Protocol):
    def generate_raw(self, item: int, answer: str, question: Optional[str] = None) -> str:
        ...


class HuggingFacePHQ9Generator:
    """Lazy-loading Hugging Face + PEFT LoRA generator."""

    def __init__(
        self,
        base_model: str = "Qwen/Qwen2.5-1.5B-Instruct",
        adapter_path: Optional[str] = None,
        device: Optional[str] = None,
        max_new_tokens: int = 96,
    ) -> None:
        self.base_model = base_model
        self.adapter_path = adapter_path
        self.device = device
        self.max_new_tokens = max_new_tokens
        self._model = None
        self._tokenizer = None
        self._resolved_device: Optional[str] = None
        self._load_lock = threading.Lock()

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            if self.device:
                device = self.device
            elif torch.cuda.is_available():
                device = "cuda"
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                device = "mps"
            else:
                device = "cpu"

            dtype = torch.bfloat16 if device in ("cuda", "mps") else torch.float32
            try:
                tokenizer = AutoTokenizer.from_pretrained(self.base_model, local_files_only=True)
            except Exception:
                tokenizer = AutoTokenizer.from_pretrained(self.base_model)
            if tokenizer.pad_token is None:
                tokenizer.pad_token = tokenizer.eos_token

            try:
                model = AutoModelForCausalLM.from_pretrained(
                    self.base_model, dtype=dtype, local_files_only=True
                )
            except Exception:
                model = AutoModelForCausalLM.from_pretrained(self.base_model, dtype=dtype)
            if self.adapter_path:
                from peft import PeftModel

                model = PeftModel.from_pretrained(model, self.adapter_path)
                model = model.merge_and_unload()

            model.to(device)
            model.eval()
            self._model = model
            self._tokenizer = tokenizer
            self._resolved_device = device

    def preload(self) -> None:
        """Eagerly load the model and tokenizer (used at server startup)."""
        self._ensure_loaded()

    def generate_raw(self, item: int, answer: str, question: Optional[str] = None) -> str:
        import torch

        self._ensure_loaded()
        assert self._model is not None and self._tokenizer is not None and self._resolved_device is not None

        msgs = build_inference_messages(item=item, answer=answer, question=question)
        prompt = self._tokenizer.apply_chat_template(
            msgs,
            tokenize=False,
            add_generation_prompt=True,
        )
        enc = self._tokenizer(prompt, return_tensors="pt").to(self._resolved_device)
        input_len = enc["input_ids"].shape[1]

        with torch.no_grad():
            out = self._model.generate(
                **enc,
                max_new_tokens=self.max_new_tokens,
                do_sample=False,
                pad_token_id=self._tokenizer.pad_token_id,
                eos_token_id=self._tokenizer.eos_token_id,
            )

        new_tokens = out[0][input_len:]
        return self._tokenizer.decode(new_tokens, skip_special_tokens=True).strip()


class PHQ9ScorerService:
    """Combines LLM JSON generation, strict parsing, thread-locking, and hybrid safety checks."""

    def __init__(self, generator: RawGenerator) -> None:
        self.generator = generator
        self._inference_lock = threading.Lock()

    def score_answer(
        self,
        item: int,
        answer: str,
        question: Optional[str] = None,
    ) -> ScoreOutput:
        # Exact whole-answer official PHQ-9 option rule (English, Hindi, Romanized Hinglish):
        # scores directly as 0..3 while STILL running safety checks (including Q9 score >= 1).
        official_match = match_official_phq9_answer(answer)
        if official_match is not None:
            official_score, official_lang = official_match
            safety_decision = check_safety(
                answer,
                model_safety_flag=False,
                item=item,
                score=official_score,
            )
            return ScoreOutput(
                item=item,
                score=official_score,
                language=official_lang,
                needs_followup=False,
                safety_flag=False,
                safety_decision=safety_decision,
                valid_json=True,
                raw_output="",
                parse_error=None,
                model_error=None,
                score_source="official_answer",
            )

        q_text = question or get_question(item, "english")
        try:
            with self._inference_lock:
                raw = self.generator.generate_raw(item=item, answer=answer, question=q_text)
        except Exception as exc:
            # Model crashed: NEVER invent a score, but ALWAYS run the word-list safety check.
            safety_decision = check_safety(answer, model_safety_flag=False, item=item, score=None)
            return ScoreOutput(
                item=item,
                score=None,
                language="hinglish",
                needs_followup=True,
                safety_flag=False,
                safety_decision=safety_decision,
                valid_json=False,
                raw_output="",
                parse_error=None,
                model_error=f"Model inference failed: {exc}",
            )

        parsed: ParseResult = parse_model_output(raw, expected_item=item, strict_raw_json=False)

        if parsed.valid and parsed.data is not None:
            data = parsed.data
            model_safety = bool(data["safety_flag"])
            safety_decision = check_safety(
                answer,
                model_safety_flag=model_safety,
                item=int(data["item"]),
                score=data["score"],
            )
            return ScoreOutput(
                item=int(data["item"]),
                score=data["score"],
                language=str(data["language"]),
                needs_followup=bool(data["needs_followup"]),
                safety_flag=model_safety,
                safety_decision=safety_decision,
                valid_json=True,
                raw_output=raw,
                parse_error=None,
                model_error=None,
            )

        # Fallback when model output fails JSON validation (broken JSON or wrong item number):
        # Preserve any `safety_flag: true` (and item-9 non-zero score) so warnings are NEVER ignored,
        # always run the word list, and never guess a PHQ-9 score.
        fallback_safety = _extract_fallback_safety_flag(raw)
        fallback_item9_score = _extract_fallback_item9_score(raw, item=item)
        safety_decision = check_safety(
            answer,
            model_safety_flag=fallback_safety,
            item=item,
            score=fallback_item9_score,
        )
        return ScoreOutput(
            item=item,
            score=None,
            language="hinglish",
            needs_followup=True,
            safety_flag=fallback_safety,
            safety_decision=safety_decision,
            valid_json=False,
            raw_output=raw,
            parse_error=parsed.error,
            model_error=f"Invalid model output: {parsed.error}",
        )

    async def score_answer_async(
        self,
        item: int,
        answer: str,
        question: Optional[str] = None,
    ) -> ScoreOutput:
        """Run blocking model inference inside a worker thread so FastAPI never freezes."""
        import anyio

        return await anyio.to_thread.run_sync(self.score_answer, item, answer, question)


def build_default_scorer() -> PHQ9ScorerService:
    base_model = os.environ.get("PHQ9_BASE_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")
    adapter = os.environ.get("PHQ9_ADAPTER_PATH", "adapters/qwen2.5-1.5b-phq9-lora")
    if adapter and not os.path.exists(adapter) and "/" not in adapter:
        adapter = None
    elif adapter == "adapters/qwen2.5-1.5b-phq9-lora" and not os.path.exists(adapter):
        adapter = None
    return PHQ9ScorerService(
        HuggingFacePHQ9Generator(base_model=base_model, adapter_path=adapter)
    )
