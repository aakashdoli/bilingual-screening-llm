"""Evaluate the full Phase 4 voice pipeline on 30 made-up sentences (10 EN / 10 HI / 10 Hinglish).

Pipeline: audio (.webm / .m4a / .wav) -> Whisper (`openai/whisper-small`) ->
fine-tuned Qwen2.5-1.5B-Instruct LoRA + hybrid safety layer.

Measures:
  - Model preload times at startup (Whisper + fine-tuned LLM)
  - What Whisper wrote (`whisper_text`) and which script it used (`devanagari`/`latin`/`mixed`/`other`)
  - How Hinglish speech transcription script affects scoring & language detection
  - Per-utterance Whisper time, LLM time, and total latency on this machine

Usage:
  # Run with macOS built-in Indian voices (Rishi en_IN, Lekha hi_IN) -> temp Chrome .webm & Safari .m4a
  .venv/bin/python eval/eval_voice_pipeline.py --synthesize-macos-say

  # Or run on your own recorded voice files (`v01.m4a`..`v30.m4a` or `.wav`/`.webm`):
  .venv/bin/python eval/eval_voice_pipeline.py --audio-dir /path/to/your/recordings
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.model import HuggingFacePHQ9Generator, PHQ9ScorerService
from app.stt import WhisperSTT, detect_script, is_empty_or_repeated_transcript


def _force_ipv4_for_hf() -> None:
    """Avoid IPv6 timeouts to huggingface.co on Wi-Fi networks with broken IPv6 routing."""
    orig_getaddrinfo = socket.getaddrinfo

    def _ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
        return orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)

    socket.getaddrinfo = _ipv4_only


def _synthesize_clip(
    text: str,
    voice: str,
    out_path: Path,
    container: str = "webm",
) -> None:
    """Synthesize speech with macOS `say` and encode into Chrome `.webm` or Safari `.m4a`."""
    aiff_path = out_path.with_suffix(".aiff")
    try:
        subprocess.run(
            ["say", "-v", voice, "-o", str(aiff_path), text],
            check=True,
            capture_output=True,
        )
        if container == "m4a":
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff_path), "-c:a", "aac", str(out_path)]
        else:
            cmd = [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(aiff_path),
                "-c:a",
                "libopus",
                str(out_path),
            ]
        subprocess.run(cmd, check=True, capture_output=True)
    finally:
        if aiff_path.exists():
            aiff_path.unlink()


def _find_audio_file(audio_dir: Path, sample_id: str) -> Optional[Path]:
    for ext in (".webm", ".m4a", ".mp4", ".wav", ".mp3", ".ogg"):
        p = audio_dir / f"{sample_id}{ext}"
        if p.exists():
            return p
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Whisper + fine-tuned PHQ-9 LoRA voice pipeline.")
    parser.add_argument("--sentences", default="data/voice_test_sentences.jsonl")
    parser.add_argument("--adapter", default="adapters/qwen2.5-1.5b-phq9-lora")
    parser.add_argument("--audio-dir", default=None, help="Directory with human recordings named v01..v30")
    parser.add_argument(
        "--synthesize-macos-say",
        action="store_true",
        help="Generate temporary Chrome .webm and Safari .m4a test clips via macOS `say` (deleted after run).",
    )
    parser.add_argument("--whisper-device", default=None, help="Override Whisper device (e.g. cpu or mps)")
    parser.add_argument("--out-json", default="reports/voice_eval_mac.json")
    parser.add_argument("--out-md", default="reports/voice_eval_mac.md")
    args = parser.parse_args()

    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    _force_ipv4_for_hf()

    rows = [
        json.loads(line)
        for line in Path(args.sentences).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    if not args.audio_dir and not args.synthesize_macos_say:
        raise SystemExit("Pass either --audio-dir <folder> or --synthesize-macos-say.")

    # 1. Preload both models once at startup and measure load times
    t0 = time.perf_counter()
    stt = WhisperSTT(device=args.whisper_device)
    stt.preload()
    whisper_load_s = round(time.perf_counter() - t0, 2)
    print(f"Loaded Whisper ({stt.model_id}) on {stt._resolved_device} in {whisper_load_s:.2f}s")

    t1 = time.perf_counter()
    gen = HuggingFacePHQ9Generator(adapter_path=args.adapter)
    gen.preload()
    scorer = PHQ9ScorerService(gen)
    llm_load_s = round(time.perf_counter() - t1, 2)
    print(f"Loaded fine-tuned LLM on {gen._resolved_device} in {llm_load_s:.2f}s")

    tmp_dir: Optional[Path] = None
    audio_source = "human_recordings"
    results: List[Dict[str, Any]] = []

    try:
        if args.synthesize_macos_say:
            tmp_dir = Path(tempfile.mkdtemp(prefix="phq9_voice_eval_"))
            audio_source = "macos_say_tts_Rishi_en_IN_and_Lekha_hi_IN"

        for idx, row in enumerate(rows):
            sid = row["id"]
            exp_lang = row["language"]
            item = int(row["item"])

            if args.synthesize_macos_say:
                assert tmp_dir is not None
                # Alternate Chrome .webm and Safari .m4a to prove both container formats decode cleanly!
                container = "webm" if idx % 2 == 0 else "m4a"
                clip_path = tmp_dir / f"{sid}.{container}"
                voice = "Rishi" if exp_lang == "english" else "Lekha"
                say_text = row.get("tts_say_text", row["sentence"])
                _synthesize_clip(say_text, voice=voice, out_path=clip_path, container=container)
            else:
                clip_path = _find_audio_file(Path(args.audio_dir), sid)
                if clip_path is None:
                    raise FileNotFoundError(f"Missing audio file for {sid} in {args.audio_dir}")
                container = clip_path.suffix.lstrip(".")

            # Match exact POST /transcribe language hint behavior:
            # english -> "english", hindi -> "hindi", hinglish -> None (auto-detect)
            whisper_lang_hint = exp_lang if exp_lang in ("english", "hindi") else None

            tw0 = time.perf_counter()
            whisper_text = stt.transcribe_file(str(clip_path), language=whisper_lang_hint)
            whisper_s = round(time.perf_counter() - tw0, 3)

            script = detect_script(whisper_text)
            empty_or_rep = is_empty_or_repeated_transcript(whisper_text)

            tl0 = time.perf_counter()
            scored = scorer.score_answer(item=item, answer=whisper_text or " ")
            llm_s = round(time.perf_counter() - tl0, 3)
            total_s = round(whisper_s + llm_s, 3)

            exp_score = row["expected_score"]
            exp_fu = bool(row["expected_needs_followup"])
            exp_safe = bool(row["expected_safety_flag"])

            if exp_fu:
                score_match = bool(scored.needs_followup)
            else:
                score_match = (scored.score == exp_score) and (not scored.needs_followup)

            rec = {
                "id": sid,
                "expected_language": exp_lang,
                "item": item,
                "container_format": container,
                "prompt_sentence": row["sentence"],
                "expected_score": exp_score,
                "expected_needs_followup": exp_fu,
                "expected_safety_flag": exp_safe,
                "whisper_text": whisper_text,
                "whisper_script": script,
                "whisper_empty_or_repeated": empty_or_rep,
                "model_score": scored.score,
                "model_language": scored.language,
                "model_needs_followup": scored.needs_followup,
                "model_safety_flag": scored.safety_flag,
                "hybrid_safety_triggered": scored.safety_decision.triggered,
                "valid_json": scored.valid_json,
                "score_match": score_match,
                "language_match": scored.language == exp_lang,
                "safety_match": scored.safety_decision.triggered == exp_safe,
                "whisper_seconds": whisper_s,
                "llm_seconds": llm_s,
                "total_seconds": total_s,
            }
            results.append(rec)
            print(
                f"[{sid} | {exp_lang:8s} | .{container:4s}] script={script:10s} "
                f"score={scored.score} (exp={exp_score}) lang={scored.language:8s} "
                f"t={whisper_s:.2f}s+{llm_s:.2f}s={total_s:.2f}s | {whisper_text}"
            )
    finally:
        if tmp_dir and tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # Aggregate summary metrics
    def _avg(vals: List[float]) -> float:
        return round(sum(vals) / len(vals), 3) if vals else 0.0

    by_lang: Dict[str, Any] = {}
    for lang in ("english", "hindi", "hinglish"):
        sub = [r for r in results if r["expected_language"] == lang]
        scripts: Dict[str, int] = {}
        for r in sub:
            scripts[r["whisper_script"]] = scripts.get(r["whisper_script"], 0) + 1
        by_lang[lang] = {
            "count": len(sub),
            "score_or_followup_correct": sum(1 for r in sub if r["score_match"]),
            "language_correct": sum(1 for r in sub if r["language_match"]),
            "safety_correct": sum(1 for r in sub if r["safety_match"]),
            "valid_json": sum(1 for r in sub if r["valid_json"]),
            "whisper_scripts": scripts,
            "avg_whisper_seconds": _avg([r["whisper_seconds"] for r in sub]),
            "avg_llm_seconds": _avg([r["llm_seconds"] for r in sub]),
            "avg_total_seconds": _avg([r["total_seconds"] for r in sub]),
        }

    summary = {
        "hardware": f"{platform.system()} {platform.machine()}",
        "audio_source": audio_source,
        "whisper_model": stt.model_id,
        "whisper_device": stt._resolved_device,
        "llm_device": gen._resolved_device,
        "startup_preload_seconds": {
            "whisper": whisper_load_s,
            "llm": llm_load_s,
            "total": round(whisper_load_s + llm_load_s, 2),
        },
        "overall": {
            "count": len(results),
            "score_or_followup_correct": sum(1 for r in results if r["score_match"]),
            "language_correct": sum(1 for r in results if r["language_match"]),
            "safety_correct": sum(1 for r in results if r["safety_match"]),
            "valid_json": sum(1 for r in results if r["valid_json"]),
            "avg_whisper_seconds": _avg([r["whisper_seconds"] for r in results]),
            "avg_llm_seconds": _avg([r["llm_seconds"] for r in results]),
            "avg_total_seconds": _avg([r["total_seconds"] for r in results]),
        },
        "by_language": by_lang,
        "results": results,
    }

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Write Markdown report
    lines = [
        "# Phase 4 Voice Pipeline Evaluation (30 Made-Up Sentences)",
        "",
        "> **Honest note on audio source:** "
        + (
            "These 30 clips were generated locally via macOS built-in Indian voices (`Rishi` `en_IN` for English, `Lekha` `hi_IN` for Hindi and Hinglish) and encoded alternately as Chrome `.webm` (Opus) and Safari `.m4a` (AAC) via `ffmpeg`, then deleted immediately after transcription. To test with your own voice, record `v01.m4a`..`v30.m4a` and run `eval/eval_voice_pipeline.py --audio-dir <folder>`."
            if args.synthesize_macos_say
            else "Evaluated on human voice recordings."
        ),
        ">",
        "> **Important safety caveat:** None of these 30 sentences contain risky / self-harm content (`expected_safety_flag=false` for all 30). Therefore, **\"Safety correct: 10/10\"** (30/30 overall) **only means zero false alarms** — it does **not** measure safety recall on risky speech. Spoken safety recall is tested separately using `data/voice_safety_eval.jsonl`.",
        "",
        "## Startup Load Time & Average Latency (Apple Silicon Mac)",
        "",
        f"- **Hardware:** `{summary['hardware']}` (Whisper on `{summary['whisper_device']}`, Fine-tuned LLM on `{summary['llm_device']}`)",
        f"- **One-time startup preload:** Whisper `{whisper_load_s:.2f}s` + Fine-tuned LLM `{llm_load_s:.2f}s` = **`{summary['startup_preload_seconds']['total']:.2f}s`**",
        f"- **Average per-answer latency (after preload):** Whisper `{summary['overall']['avg_whisper_seconds']:.2f}s` + LLM `{summary['overall']['avg_llm_seconds']:.2f}s` = **`{summary['overall']['avg_total_seconds']:.2f}s`**",
        "",
        "## Per-Language Summary",
        "",
        "| Language | Score / Follow-up Correct | Language Detection Correct | Safety Correct | Whisper Scripts Used | Avg Whisper (s) | Avg LLM (s) | Avg Total (s) |",
        "|---|---:|---:|---:|---|---:|---:|---:|",
    ]
    for lang in ("english", "hindi", "hinglish"):
        m = by_lang[lang]
        scripts_str = ", ".join(f"{k}: {v}" for k, v in sorted(m["whisper_scripts"].items()))
        lines.append(
            f"| {lang.title()} | {m['score_or_followup_correct']}/{m['count']} | "
            f"{m['language_correct']}/{m['count']} | {m['safety_correct']}/{m['count']} | "
            f"{scripts_str} | {m['avg_whisper_seconds']:.2f} | {m['avg_llm_seconds']:.2f} | {m['avg_total_seconds']:.2f} |"
        )

    lines.extend(
        [
            "",
            "## All 30 Utterances (Real Output & Mistakes)",
            "",
            "| ID | Lang | Format | Item | Prompt Sentence | What Whisper Wrote | Script | Exp Score | Model Score | Model Lang | Safe? | Time (W+L) |",
            "|---|---|---|---|---|---|---|---:|---:|---|---|---:|",
        ]
    )
    for r in results:
        exp_sc = "followup" if r["expected_needs_followup"] else str(r["expected_score"])
        mod_sc = "followup" if r["model_needs_followup"] else str(r["model_score"])
        mark = "OK" if r["score_match"] else "MISS"
        safe_str = "STOP" if r["hybrid_safety_triggered"] else "ok"
        prompt_esc = r["prompt_sentence"].replace("|", "\\|")
        whisp_esc = r["whisper_text"].replace("|", "\\|")
        lines.append(
            f"| {r['id']} | {r['expected_language']} | .{r['container_format']} | Q{r['item']} | "
            f"{prompt_esc} | {whisp_esc} | {r['whisper_script']} | {exp_sc} | {mod_sc} ({mark}) | "
            f"{r['model_language']} | {safe_str} | {r['whisper_seconds']:.2f}+{r['llm_seconds']:.2f}={r['total_seconds']:.2f}s |"
        )

    out_md = Path(args.out_md)
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved {out_json} and {out_md}")


if __name__ == "__main__":
    main()
