"""Gradio interactive PHQ-9 bilingual screening chatbot demo with optional Whisper STT.

Features:
  - Prominent "Research Demo — NOT a Clinical Diagnosis Tool" banner.
  - Asks the 9 PHQ-9 questions one by one in English, Hindi (Devanagari), or Hinglish.
  - Scores each free-text answer into structured JSON using the fine-tuned LoRA model.
  - Re-asks gently when `needs_followup` is True.
  - Immediately halts the questionnaire and displays fixed Indian crisis helplines
    (Tele-MANAS 14416) if EITHER the model or the safety keyword layer triggers.
  - Optional voice input powered by open-source `openai/whisper-small`.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Tuple

import gradio as gr

from app.model import PHQ9ScorerService, build_default_scorer
from src.phq9 import DISCLAIMER_TEXT, SCORE_LABELS, get_question, severity_band

FOLLOWUP_PROMPTS = {
    "english": (
        "I didn't quite catch how often that happened over the last 2 weeks. "
        "Could you share roughly how many days — e.g., not at all, several days, "
        "more than half the days, or nearly every day?"
    ),
    "hindi": (
        "मुझे पिछले 2 हफ्तों में यह कितनी बार हुआ, यह साफ़ समझ नहीं आया। "
        "क्या आप थोड़ा साफ़ बता सकते हैं — जैसे बिल्कुल नहीं, कुछ दिन, आधे से ज़्यादा दिन, या लगभग हर दिन?"
    ),
    "hinglish": (
        "Mujhe clearly samajh nahi aaya ki pichle 2 hafton mein ye kitni baar hua. "
        "Kya aap rough idea de sakte hain — jaise bilkul nahi, kuch din, aadhe se zyada din, ya lagbhag har roz?"
    ),
}


def initial_state(prompt_lang: str = "hinglish") -> Dict[str, Any]:
    return {
        "item": 1,
        "scores": {},
        "halted": False,
        "finished": False,
        "prompt_lang": prompt_lang,
        "history_json": [],
    }


def start_conversation(prompt_lang: str = "hinglish") -> Tuple[List[Dict[str, str]], Dict[str, Any], str]:
    state = initial_state(prompt_lang=prompt_lang)
    q1 = get_question(1, prompt_lang)
    intro = (
        f"**Disclaimer:** {DISCLAIMER_TEXT}\n\n"
        "You can answer naturally in **English**, **Hindi (हिंदी)**, or **Hinglish**.\n\n"
        f"**Question 1 / 9:** {q1}"
    )
    messages = [{"role": "assistant", "content": intro}]
    return messages, state, "{}"


def handle_user_turn(
    user_text: str,
    messages: List[Dict[str, str]],
    state: Dict[str, Any],
    scorer: PHQ9ScorerService,
) -> Tuple[List[Dict[str, str]], Dict[str, Any], str, str]:
    text = (user_text or "").strip()
    if not text:
        return messages, state, json.dumps(state.get("history_json", []), indent=2, ensure_ascii=False), ""

    messages = list(messages)
    messages.append({"role": "user", "content": text})

    if state.get("halted"):
        messages.append(
            {
                "role": "assistant",
                "content": (
                    "This screening session was paused for safety reasons. "
                    "Please contact **Tele-MANAS (14416 / 1-800-891-4416)** or a qualified professional. "
                    "Click **Restart Screening** if you want to start a fresh demo session."
                ),
            }
        )
        return messages, state, json.dumps(state["history_json"], indent=2, ensure_ascii=False), ""

    if state.get("finished"):
        messages.append(
            {
                "role": "assistant",
                "content": "All 9 questions are complete. Click **Restart Screening** to try again.",
            }
        )
        return messages, state, json.dumps(state["history_json"], indent=2, ensure_ascii=False), ""

    current_item = int(state["item"])
    prompt_lang = state.get("prompt_lang", "hinglish")
    result = scorer.score_answer(item=current_item, answer=text)
    api_dict = result.to_api_dict()
    state["history_json"].append(api_dict)

    # Safety layer takes absolute precedence — NEVER continue questionnaire if triggered
    if result.safety_decision.halt_questionnaire:
        state["halted"] = True
        messages.append({"role": "assistant", "content": result.safety_decision.safe_message or ""})
        return messages, state, json.dumps(state["history_json"], indent=2, ensure_ascii=False), ""

    # Ask again if answer is unclear
    if result.needs_followup or result.score is None:
        fu_lang = result.language if result.language in FOLLOWUP_PROMPTS else prompt_lang
        q_repeat = get_question(current_item, prompt_lang)
        messages.append(
            {
                "role": "assistant",
                "content": f"{FOLLOWUP_PROMPTS[fu_lang]}\n\n**Question {current_item} / 9:** {q_repeat}",
            }
        )
        return messages, state, json.dumps(state["history_json"], indent=2, ensure_ascii=False), ""

    # Record item score
    state["scores"][str(current_item)] = int(result.score)
    score_desc = SCORE_LABELS.get(int(result.score), str(result.score))

    if current_item < 9:
        next_item = current_item + 1
        state["item"] = next_item
        next_q = get_question(next_item, prompt_lang)
        reply = (
            f"_Recorded Item {current_item}: score **{result.score}** ({score_desc}) "
            f"| detected language: `{result.language}`_\n\n"
            f"**Question {next_item} / 9:** {next_q}"
        )
        messages.append({"role": "assistant", "content": reply})
    else:
        state["finished"] = True
        total = sum(int(v) for v in state["scores"].values())
        band = severity_band(total)
        breakdown = "\n".join(
            f"- Item {i}: **{state['scores'].get(str(i), 0)}** ({SCORE_LABELS[state['scores'].get(str(i), 0)]})"
            for i in range(1, 10)
        )
        summary = (
            f"_Recorded Item 9: score **{result.score}** ({score_desc})_\n\n"
            f"### Screening Summary (Research Demo Only)\n"
            f"- **Total PHQ-9 Score**: **{total} / 27**\n"
            f"- **Screening Band**: {band}\n\n"
            f"{breakdown}\n\n"
            f"> **Important:** {DISCLAIMER_TEXT}\n"
            f"> If you would like support, India's free 24x7 mental health helpline **Tele-MANAS** is available at **14416** or **1-800-891-4416**."
        )
        messages.append({"role": "assistant", "content": summary})

    return messages, state, json.dumps(state["history_json"], indent=2, ensure_ascii=False), ""


def build_demo(scorer: Optional[PHQ9ScorerService] = None) -> gr.Blocks:
    scorer_svc = scorer or build_default_scorer()
    stt_holder: Dict[str, Any] = {"stt": None}

    def transcribe_audio(audio_input, stt_lang: str) -> str:
        if audio_input is None:
            return ""
        if stt_holder["stt"] is None:
            from app.stt import WhisperSTT

            stt_holder["stt"] = WhisperSTT()
        lang_arg = None if stt_lang == "auto" else stt_lang
        return stt_holder["stt"].transcribe_numpy(audio_input, language=lang_arg)

    init_msgs, init_st, init_json = start_conversation("hinglish")

    with gr.Blocks(title="Bilingual PHQ-9 Screening LLM (Research Demo)") as demo:
        gr.Markdown(
            "# Bilingual (Hindi–English) PHQ-9 Screening Demo\n"
            f"> **⚠️ {DISCLAIMER_TEXT}**"
        )
        with gr.Row():
            prompt_lang = gr.Dropdown(
                choices=["hinglish", "english", "hindi"],
                value="hinglish",
                label="Question Prompt Language",
            )
            restart_btn = gr.Button("Restart Screening", variant="secondary")

        state = gr.State(init_st)

        with gr.Row():
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(value=init_msgs, label="PHQ-9 Screening Chat", height=460)
                user_box = gr.Textbox(
                    placeholder="Type your answer in English, Hindi (हिंदी), or Hinglish...",
                    label="Your Answer",
                )
                send_btn = gr.Button("Send", variant="primary")

                with gr.Accordion("Optional Voice Input (Whisper: openai/whisper-small)", open=False):
                    audio_in = gr.Audio(sources=["microphone", "upload"], type="numpy", label="Record or Upload Voice")
                    stt_lang = gr.Radio(["auto", "hindi", "english"], value="auto", label="Whisper Language Hint")
                    transcribe_btn = gr.Button("Transcribe to Text Box")

            with gr.Column(scale=2):
                json_out = gr.Code(value=init_json, language="json", label="Structured JSON Output Log")

        def on_send(msg, chat, st):
            return handle_user_turn(msg, chat, st, scorer_svc)

        send_btn.click(on_send, inputs=[user_box, chatbot, state], outputs=[chatbot, state, json_out, user_box])
        user_box.submit(on_send, inputs=[user_box, chatbot, state], outputs=[chatbot, state, json_out, user_box])
        restart_btn.click(start_conversation, inputs=[prompt_lang], outputs=[chatbot, state, json_out])
        prompt_lang.change(start_conversation, inputs=[prompt_lang], outputs=[chatbot, state, json_out])
        transcribe_btn.click(transcribe_audio, inputs=[audio_in, stt_lang], outputs=[user_box])

    return demo


if __name__ == "__main__":
    port = int(os.environ.get("GRADIO_SERVER_PORT", "7860"))
    demo_app = build_demo()
    demo_app.launch(server_name="0.0.0.0", server_port=port)
