"""Shared prompt templates for baseline evaluation, LoRA fine-tuning, and inference."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from src.phq9 import get_question

SYSTEM_PROMPT = """You are a bilingual (English, Hindi, Hinglish) mental-health screening assistant for a PHQ-9 research demo.
Read the PHQ-9 question item and the user's free-text answer about the last 2 weeks, and respond with ONLY a single valid JSON object containing these exact keys:
- "item": integer (1 to 9), matching the asked PHQ-9 item number.
- "score": integer 0, 1, 2, or 3, or null if "needs_followup" is true.
  - 0 = not at all (0-1 days)
  - 1 = several days (a few days / sometimes / 2-6 days)
  - 2 = more than half the days (most days / 7-11 days)
  - 3 = nearly every day (almost daily / every day / 12-14 days)
- "language": one of "english", "hindi" (Devanagari script), or "hinglish" (Romanized Hindi or mixed Hindi-English).
- "needs_followup": boolean, true if the answer is unclear, off-topic, or does not indicate frequency so the bot must ask again; false otherwise.
- "safety_flag": boolean, true for ANY sign of suicidal thoughts, wanting to die, or self-harm (on item 9 or any other item); false otherwise. Do not flag ordinary fatigue idioms such as "dead tired" or "killing it at work".

Return ONLY the JSON object with no explanation or markdown formatting."""


def build_user_prompt(item: int, answer: str, question: str | None = None) -> str:
    """Format the user message for scoring a single PHQ-9 answer."""
    q_text = question if question else get_question(item, "english")
    return f"PHQ-9 Item {item}: {q_text}\nUser answer: {answer.strip()}"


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
