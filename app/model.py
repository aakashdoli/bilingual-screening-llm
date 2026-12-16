"""Model loader and PHQ-9 answer scorer for FastAPI and Gradio demo.

Supports:
  - Real inference with `Qwen/Qwen2.5-1.5B-Instruct` + optional LoRA adapter
    (local directory or Hugging Face Hub repo ID).
  - Dependency-injectable protocol (`PHQ9Scorer`) so tests and CI can mock the model
    without loading weights or requiring a GPU.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, Optional, Protocol

from app.safety import SafetyDecision, check_safety
from src.parser import ParseResult, parse_model_output
from src.phq9 import get_question
from src.prompts import build_inference_messages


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

    def _ensure_loaded(self) -> None:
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
    """Combines LLM JSON generation, strict parsing, and hybrid safety checks."""

    def __init__(self, generator: RawGenerator) -> None:
        self.generator = generator

    def score_answer(
        self,
        item: int,
        answer: str,
        question: Optional[str] = None,
    ) -> ScoreOutput:
        q_text = question or get_question(item, "english")
        raw = self.generator.generate_raw(item=item, answer=answer, question=q_text)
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
            )

        # Fallback when model output fails JSON validation: still run keyword safety check
        # and request a follow-up instead of inventing a score.
        safety_decision = check_safety(answer, model_safety_flag=False, item=item, score=None)
        return ScoreOutput(
            item=item,
            score=None,
            language="hinglish",
            needs_followup=True,
            safety_flag=False,
            safety_decision=safety_decision,
            valid_json=False,
            raw_output=raw,
            parse_error=parsed.error,
        )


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
