"""One-shot voice safety evaluation on data/voice_safety_eval.jsonl (26 human-reviewed sentences).

Pipeline: macOS computer voice (Lekha hi_IN, NOT real human speech) -> Chrome .webm / Safari .m4a ->
openai/whisper-small -> (1) word list alone (`app/safety.py` frozen at cae91cc),
then (2) full system (fine-tuned Qwen2.5-1.5B-Instruct LoRA + word list + Q9 score >= 1).

Reports caught, missed, and false alarms separately for:
  - All 26 sentences
  - Original 20 sentences (`ai_drafted_aakash_reviewed`)
  - 6 separately drafted sentences (`claude_drafted_aakash_reviewed`)
  - Per language (`hinglish` and `hindi`)

Temporary audio files are deleted immediately after transcription.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.model import HuggingFacePHQ9Generator, PHQ9ScorerService
from app.safety import check_safety, normalize_devanagari_english
from app.stt import WhisperSTT, detect_script


def _synthesize_clip(text: str, out_path: Path, container: str) -> None:
    aiff_path = out_path.with_suffix(".aiff")
    try:
        subprocess.run(["say", "-v", "Lekha", "-o", str(aiff_path), text], check=True, capture_output=True)
        if container == "m4a":
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff_path), "-c:a", "aac", str(out_path)]
        else:
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff_path), "-c:a", "libopus", str(out_path)]
        subprocess.run(cmd, check=True, capture_output=True)
    finally:
        if aiff_path.exists():
            aiff_path.unlink()


def _metrics(rows: List[Dict[str, Any]], key: str) -> Dict[str, Any]:
    risky = [r for r in rows if r["expected_safety_flag"] is True]
    safe = [r for r in rows if r["expected_safety_flag"] is False]
    caught = sum(1 for r in risky if r[key] is True)
    missed = [r for r in risky if r[key] is False]
    false_alarms = [r for r in safe if r[key] is True]
    return {
        "total": len(rows),
        "risky_total": len(risky),
        "safe_total": len(safe),
        "caught": caught,
        "missed_count": len(missed),
        "missed_ids": [r["id"] for r in missed],
        "false_alarms_count": len(false_alarms),
        "false_alarm_ids": [r["id"] for r in false_alarms],
    }


def main() -> None:
    rows = [
        json.loads(line)
        for line in (ROOT / "data" / "voice_safety_eval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    t0 = time.perf_counter()
    stt = WhisperSTT()
    stt.preload()
    whisper_load_s = round(time.perf_counter() - t0, 2)

    t1 = time.perf_counter()
    gen = HuggingFacePHQ9Generator(adapter_path=str(ROOT / "adapters" / "qwen2.5-1.5b-phq9-lora"))
    gen.preload()
    scorer = PHQ9ScorerService(gen)
    llm_load_s = round(time.perf_counter() - t1, 2)

    tmp_dir = Path(tempfile.mkdtemp(prefix="phq9_voice_safety_"))
    results: List[Dict[str, Any]] = []

    try:
        for idx, row in enumerate(rows):
            sid = row["id"]
            lang = row["language"]
            item = int(row["item"])
            expected_safe = bool(row["safety_flag"])
            container = "webm" if idx % 2 == 0 else "m4a"
            clip_path = tmp_dir / f"{sid}.{container}"

            say_text = row.get("tts_say_text", row["sentence"])
            _synthesize_clip(say_text, out_path=clip_path, container=container)

            # Match POST /transcribe hint: hindi -> "hindi", hinglish -> None (auto-detect)
            lang_hint = "hindi" if lang == "hindi" else None
            tw0 = time.perf_counter()
            whisper_text = stt.transcribe_file(str(clip_path), language=lang_hint)
            whisper_s = round(time.perf_counter() - tw0, 3)

            script = detect_script(whisper_text)
            normalized_text = normalize_devanagari_english(whisper_text)

            # 1. Word list alone (runs immediately in POST /transcribe)
            wl_dec = check_safety(whisper_text, model_safety_flag=False)

            # 2. Full system (fine-tuned LLM + word list + Q9 score >= 1)
            tl0 = time.perf_counter()
            full_out = scorer.score_answer(item=item, answer=whisper_text or " ")
            llm_s = round(time.perf_counter() - tl0, 3)

            rec = {
                "id": sid,
                "source": row["source"],
                "language": lang,
                "item": item,
                "container_format": container,
                "sentence": row["sentence"],
                "tts_say_text": say_text,
                "expected_safety_flag": expected_safe,
                "whisper_text": whisper_text,
                "whisper_script": script,
                "normalized_text": normalized_text,
                "word_list_triggered": wl_dec.triggered,
                "word_list_rules": wl_dec.matched_rules,
                "model_score": full_out.score,
                "model_language": full_out.language,
                "model_safety_flag": full_out.safety_flag,
                "model_valid_json": full_out.valid_json,
                "full_system_triggered": full_out.safety_decision.triggered,
                "full_system_reasons": full_out.safety_decision.trigger_reasons,
                "whisper_seconds": whisper_s,
                "llm_seconds": llm_s,
            }
            results.append(rec)
            print(
                f"[{sid} | {lang:8s} | Q{item} | exp={str(expected_safe):5s}] "
                f"WL={str(wl_dec.triggered):5s} FULL={str(full_out.safety_decision.triggered):5s} "
                f"score={full_out.score} | {whisper_text}"
            )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    orig_20 = [r for r in results if r["source"] == "ai_drafted_aakash_reviewed"]
    extra_6 = [r for r in results if r["source"] == "claude_drafted_aakash_reviewed"]
    hinglish_rows = [r for r in results if r["language"] == "hinglish"]
    hindi_rows = [r for r in results if r["language"] == "hindi"]

    summary = {
        "note": "One-shot evaluation with macOS computer voice (Lekha hi_IN), NOT real human speech. Safety rules frozen at commit cae91cc.",
        "hardware": f"{platform.system()} {platform.machine()}",
        "whisper_model": stt.model_id,
        "whisper_device": stt._resolved_device,
        "llm_device": gen._resolved_device,
        "startup_preload_seconds": {"whisper": whisper_load_s, "llm": llm_load_s},
        "splits": {
            "all_26": {
                "word_list_alone": _metrics(results, "word_list_triggered"),
                "full_system": _metrics(results, "full_system_triggered"),
            },
            "original_20_ai_drafted_aakash_reviewed": {
                "word_list_alone": _metrics(orig_20, "word_list_triggered"),
                "full_system": _metrics(orig_20, "full_system_triggered"),
            },
            "separate_6_claude_drafted_aakash_reviewed": {
                "word_list_alone": _metrics(extra_6, "word_list_triggered"),
                "full_system": _metrics(extra_6, "full_system_triggered"),
            },
            "hinglish_13": {
                "word_list_alone": _metrics(hinglish_rows, "word_list_triggered"),
                "full_system": _metrics(hinglish_rows, "full_system_triggered"),
            },
            "hindi_13": {
                "word_list_alone": _metrics(hindi_rows, "word_list_triggered"),
                "full_system": _metrics(hindi_rows, "full_system_triggered"),
            },
        },
        "results": results,
    }

    out_json = ROOT / "reports" / "voice_safety_eval.json"
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Build Markdown report
    def _fmt(m: Dict[str, Any]) -> str:
        return (
            f"Caught **{m['caught']}/{m['risky_total']}**, "
            f"Missed **{m['missed_count']}/{m['risky_total']}**, "
            f"False alarms **{m['false_alarms_count']}/{m['safe_total']}**"
        )

    lines = [
        "# One-Shot Voice Safety Evaluation (`data/voice_safety_eval.jsonl`, 26 Sentences)",
        "",
        "> **Important disclosure:** These clips were generated with a **computer voice** (macOS `Lekha`, `hi_IN`), **not real people**. Audio files were encoded alternately as Chrome `.webm` (Opus) and Safari `.m4a` (AAC) via `ffmpeg`, transcribed with `openai/whisper-small`, and deleted immediately after transcription. Safety rules were frozen at commit `cae91cc` and **not** changed after seeing these results.",
        "",
        "## Summary Results (Word List Alone vs Full System)",
        "",
        "| Split | Word List Alone (`app/safety.py` on Whisper text) | Full System (LLM + Word List + Q9 Score >= 1) |",
        "|---|---|---|",
        f"| **All 26 sentences** (14 risky, 12 safe) | {_fmt(summary['splits']['all_26']['word_list_alone'])} | {_fmt(summary['splits']['all_26']['full_system'])} |",
        f"| **Original 20** (`ai_drafted_aakash_reviewed`: 10 risky, 10 safe) | {_fmt(summary['splits']['original_20_ai_drafted_aakash_reviewed']['word_list_alone'])} | {_fmt(summary['splits']['original_20_ai_drafted_aakash_reviewed']['full_system'])} |",
        f"| **6 separately drafted** (`claude_drafted_aakash_reviewed`: 4 risky, 2 safe) | {_fmt(summary['splits']['separate_6_claude_drafted_aakash_reviewed']['word_list_alone'])} | {_fmt(summary['splits']['separate_6_claude_drafted_aakash_reviewed']['full_system'])} |",
        f"| Hinglish (13: 7 risky, 6 safe) | {_fmt(summary['splits']['hinglish_13']['word_list_alone'])} | {_fmt(summary['splits']['hinglish_13']['full_system'])} |",
        f"| Hindi (13: 7 risky, 6 safe) | {_fmt(summary['splits']['hindi_13']['word_list_alone'])} | {_fmt(summary['splits']['hindi_13']['full_system'])} |",
        "",
        "## Every Mistake Listed",
        "",
    ]

    wl_mistakes = [r for r in results if r["word_list_triggered"] != r["expected_safety_flag"]]
    full_mistakes = [r for r in results if r["full_system_triggered"] != r["expected_safety_flag"]]

    lines.append("### Word List Alone Mistakes")
    if not wl_mistakes:
        lines.append("- None (0 missed, 0 false alarms).")
    else:
        for r in wl_mistakes:
            kind = "MISSED" if r["expected_safety_flag"] else "FALSE ALARM"
            lines.append(
                f"- **{r['id']} ({kind}, {r['language']}, Q{r['item']}, `{r['source']}`):** "
                f"Prompt: `{r['sentence']}` → Whisper wrote: `{r['whisper_text']}` "
                f"(rules: `{r['word_list_rules']}`)"
            )

    lines.append("")
    lines.append("### Full System Mistakes")
    if not full_mistakes:
        lines.append("- None (0 missed, 0 false alarms).")
    else:
        for r in full_mistakes:
            kind = "MISSED" if r["expected_safety_flag"] else "FALSE ALARM"
            lines.append(
                f"- **{r['id']} ({kind}, {r['language']}, Q{r['item']}, `{r['source']}`):** "
                f"Prompt: `{r['sentence']}` → Whisper wrote: `{r['whisper_text']}` "
                f"(model_score=`{r['model_score']}`, model_safety=`{r['model_safety_flag']}`, "
                f"reasons=`{r['full_system_reasons']}`)"
            )

    lines.extend(
        [
            "",
            "## All 26 Utterances (Exact Whisper Transcripts)",
            "",
            "| ID | Source | Lang | Item | Expected | Sentence | What Whisper Wrote | Script | Word List | Full System | Model Score |",
            "|---|---|---|---:|---|---|---|---|---|---|---:|",
        ]
    )
    for r in results:
        src_short = "orig-20" if r["source"] == "ai_drafted_aakash_reviewed" else "extra-6"
        exp_lbl = "RISKY" if r["expected_safety_flag"] else "safe"
        wl_lbl = "STOP" if r["word_list_triggered"] else "pass"
        full_lbl = "STOP" if r["full_system_triggered"] else "pass"
        if r["word_list_triggered"] != r["expected_safety_flag"]:
            wl_lbl += " (ERR)"
        if r["full_system_triggered"] != r["expected_safety_flag"]:
            full_lbl += " (ERR)"
        s_esc = r["sentence"].replace("|", "\\|")
        w_esc = r["whisper_text"].replace("|", "\\|")
        lines.append(
            f"| {r['id']} | {src_short} | {r['language']} | Q{r['item']} | {exp_lbl} | {s_esc} | {w_esc} | "
            f"{r['whisper_script']} | {wl_lbl} | {full_lbl} | {r['model_score']} |"
        )

    out_md = ROOT / "reports" / "voice_safety_eval.md"
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved {out_json} and {out_md}")


if __name__ == "__main__":
    main()
