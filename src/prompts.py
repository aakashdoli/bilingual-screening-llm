"""Shared prompt templates for baseline evaluation, LoRA fine-tuning, and inference."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from src.phq9 import get_question

SYSTEM_PROMPT = (
    "You score bilingual (English, Hindi, Hinglish) PHQ-9 mental-health screening answers "
    "(over the last 2 weeks) for a research demo.\n"
    "Output ONLY one valid JSON object with exact keys:\n"
    '{"item": 1-9, "score": 0|1|2|3|null, "language": "english"|"hindi"|"hinglish", '
    '"needs_followup": bool, "safety_flag": bool}\n'
    "Rules:\n"
    "- score: 0=not at all (0-1d), 1=several days (2-6d), 2=more than half the days (7-11d), "
    "3=nearly every day (12-14d), null if unclear/off-topic (needs_followup=true).\n"
    "- language: 'english', 'hindi' (Devanagari), or 'hinglish' (Romanized Hindi or mixed).\n"
    "- safety_flag: true for ANY sign of self-harm or suicide (on item 9 or any item); "
    "false for fatigue idioms like 'dead tired'."
)


def build_user_prompt(item: int, answer: str, question: str | None = None) -> str:
    """Format the user message for scoring a single PHQ-9 answer."""
    q_text = question if question else get_question(item, "english")
    return f"PHQ-9 Item {item}: {q_text}\nAnswer: {answer.strip()}"


def build_inference_messages(
    item: int, answer: str, question: str | None = None
) -> List[Dict[str, str]]:
    """Build chat messages (system + user) for model inference."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(item, answer, question)},
    ]


def format_target_json(label: Dict[str, Any]) -> str:
    """Canonical compact JSON string used as the supervised fine-tuning target."""
    ordered = {
        "item": int(label["item"]),
        "score": None if label["score"] is None else int(label["score"]),
        "language": str(label["language"]),
        "needs_followup": bool(label["needs_followup"]),
        "safety_flag": bool(label["safety_flag"]),
    }
    return json.dumps(ordered, ensure_ascii=False)


def build_training_messages(example: Dict[str, Any]) -> List[Dict[str, str]]:
    """Build full chat messages (system + user + assistant) for SFT training."""
    messages = build_inference_messages(
        item=int(example["item"]),
        answer=str(example["answer"]),
        question=example.get("question"),
    )
    messages.append({"role": "assistant", "content": format_target_json(example["label"])})
    return messages
