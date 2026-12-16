"""Compare ASR models on the 30 normal voice sentences (`data/voice_test_sentences.jsonl`).

Models compared:
  1. `openai/whisper-small` (Apache-2.0, ungated) — English, Hindi, Hinglish
  2. `collabora/whisper-small-hindi` (CC-BY-4.0, ungated) — Hindi & Hinglish (keeping whisper-small for English)
  3. `AI4Bharat IndicConformer` (MIT, gated=auto on HF; requires HF access token + onnxruntime/torchaudio
     or NVIDIA NeMo — documented as skipped on this Mac because it does not run without major setup)

Measures per language:
  - Word Error Rate (WER) — standard word-level Levenshtein distance / reference words
    (English vs prompt sentence; Hindi vs Devanagari sentence; Hinglish vs Devanagari `tts_say_text`
     because both Whisper models output Devanagari for spoken Hinglish)
  - PHQ-9 Score / Follow-up Accuracy using the fine-tuned Qwen2.5-1.5B-Instruct LoRA
  - Average ASR time, LLM time, and total time per answer

Does NOT modify any existing reports. Saves new report to `reports/asr_comparison_30.{json,md}`.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.model import HuggingFacePHQ9Generator, PHQ9ScorerService
from app.stt import WhisperSTT, detect_script, is_empty_or_repeated_transcript

_PUNCT_RE = re.compile(r"[^\w\s\u0900-\u097F]", flags=re.UNICODE)


def _force_ipv4_for_hf() -> None:
    orig_getaddrinfo = socket.getaddrinfo

    def _ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
        return orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)

    socket.getaddrinfo = _ipv4_only


def _normalize_for_wer(text: str) -> List[str]:
    """Normalize punctuation, case, and Devanagari nukta (U+093C) for fair word-level WER."""
    if not text:
        return []
    t = unicodedata.normalize("NFC", unicodedata.normalize("NFD", text).replace("\u093c", ""))
    t = t.lower().replace("।", " ")
    t = _PUNCT_RE.sub(" ", t)
    return [w for w in t.split() if w]


def _word_edit_distance(ref: List[str], hyp: List[str]) -> int:
    m, n = len(ref), len(hyp)
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, n + 1):
            cur = dp[j]
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[n]


def _compute_wer(ref_text: str, hyp_text: str) -> Tuple[int, int, float]:
    ref_words = _normalize_for_wer(ref_text)
    hyp_words = _normalize_for_wer(hyp_text)
    if not ref_words:
        return 0, 0, 0.0
    edits = _word_edit_distance(ref_words, hyp_words)
    return edits, len(ref_words), round(edits / len(ref_words), 4)


def _synthesize_clip(text: str, voice: str, out_path: Path, container: str) -> None:
    aiff_path = out_path.with_suffix(".aiff")
    try:
        subprocess.run(["say", "-v", voice, "-o", str(aiff_path), text], check=True, capture_output=True)
        if container == "m4a":
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff_path), "-c:a", "aac", str(out_path)]
        else:
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff_path), "-c:a", "libopus", str(out_path)]
        subprocess.run(cmd, check=True, capture_output=True)
    finally:
        if aiff_path.exists():
            aiff_path.unlink()


def _run_model_on_clips(
    model_id: str,
    rows: List[Dict[str, Any]],
    clip_paths: Dict[str, Path],
    scorer: PHQ9ScorerService,
    languages_to_run: Tuple[str, ...],
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    stt = WhisperSTT(model_id=model_id)
    stt.preload()
    load_s = round(time.perf_counter() - t0, 2)
    print(f"\n=== Loaded {model_id} on {stt._resolved_device} in {load_s:.2f}s ===")

    per_item: List[Dict[str, Any]] = []
    for row in rows:
        lang = row["language"]
        if lang not in languages_to_run:
            continue
        sid = row["id"]
        item = int(row["item"])
        clip = clip_paths[sid]

        if model_id == "collabora/whisper-small-hindi":
            lang_hint = "hindi"
        else:
            lang_hint = lang if lang in ("english", "hindi") else None

        tw0 = time.perf_counter()
        hyp = stt.transcribe_file(str(clip), language=lang_hint)
        asr_s = round(time.perf_counter() - tw0, 3)

        ref_text = row.get("tts_say_text", row["sentence"]) if lang == "hinglish" else row["sentence"]
        edits, ref_len, item_wer = _compute_wer(ref_text, hyp)

        tl0 = time.perf_counter()
        scored = scorer.score_answer(item=item, answer=hyp or " ")
        llm_s = round(time.perf_counter() - tl0, 3)
        total_s = round(asr_s + llm_s, 3)

        exp_score = row["expected_score"]
        exp_fu = bool(row["expected_needs_followup"])
        score_match = bool(scored.needs_followup) if exp_fu else (scored.score == exp_score and not scored.needs_followup)

        rec = {
            "id": sid,
            "language": lang,
            "item": item,
            "ref_text": ref_text,
            "prompt_sentence": row["sentence"],
            "whisper_text": hyp,
            "script": detect_script(hyp),
            "empty_or_repeated": is_empty_or_repeated_transcript(hyp),
            "wer_edits": edits,
            "wer_ref_words": ref_len,
            "wer": item_wer,
            "expected_score": exp_score,
            "expected_needs_followup": exp_fu,
            "model_score": scored.score,
            "model_needs_followup": scored.needs_followup,
            "model_language": scored.language,
            "score_match": score_match,
            "asr_seconds": asr_s,
            "llm_seconds": llm_s,
            "total_seconds": total_s,
        }
        per_item.append(rec)
        print(
            f"[{model_id.split('/')[-1]:19s} | {sid} | {lang:8s}] "
            f"WER={item_wer*100:5.1f}% score={scored.score} (exp={exp_score}) "
            f"t={asr_s:.2f}s+{llm_s:.2f}s={total_s:.2f}s | {hyp}"
        )

    # Free MPS memory between ASR models
    del stt
    try:
        import torch

        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            torch.mps.empty_cache()
    except Exception:
        pass

    by_lang: Dict[str, Any] = {}
    for lang in languages_to_run:
        sub = [r for r in per_item if r["language"] == lang]
        total_edits = sum(r["wer_edits"] for r in sub)
        total_words = sum(r["wer_ref_words"] for r in sub)
        corpus_wer = round(total_edits / total_words, 4) if total_words else 0.0
        by_lang[lang] = {
            "count": len(sub),
            "wer": corpus_wer,
            "wer_percent": round(corpus_wer * 100, 1),
            "wer_edits": total_edits,
            "wer_ref_words": total_words,
            "score_correct": sum(1 for r in sub if r["score_match"]),
            "repetition_flags": sum(1 for r in sub if r["empty_or_repeated"]),
            "avg_asr_seconds": round(sum(r["asr_seconds"] for r in sub) / len(sub), 3),
            "avg_llm_seconds": round(sum(r["llm_seconds"] for r in sub) / len(sub), 3),
            "avg_total_seconds": round(sum(r["total_seconds"] for r in sub) / len(sub), 3),
        }

    return {
        "model_id": model_id,
        "load_seconds": load_s,
        "by_language": by_lang,
        "items": per_item,
    }


def main() -> None:
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    _force_ipv4_for_hf()

    rows = [
        json.loads(line)
        for line in (ROOT / "data" / "voice_test_sentences.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    gen = HuggingFacePHQ9Generator(adapter_path=str(ROOT / "adapters" / "qwen2.5-1.5b-phq9-lora"))
    gen.preload()
    scorer = PHQ9ScorerService(gen)

    tmp_dir = Path(tempfile.mkdtemp(prefix="phq9_asr_cmp_"))
    clip_paths: Dict[str, Path] = {}

    try:
        for idx, row in enumerate(rows):
            sid = row["id"]
            lang = row["language"]
            container = "webm" if idx % 2 == 0 else "m4a"
            clip_path = tmp_dir / f"{sid}.{container}"
            voice = "Rishi" if lang == "english" else "Lekha"
            say_text = row.get("tts_say_text", row["sentence"])
            _synthesize_clip(say_text, voice=voice, out_path=clip_path, container=container)
            clip_paths[sid] = clip_path

        res_openai = _run_model_on_clips(
            "openai/whisper-small",
            rows,
            clip_paths,
            scorer,
            languages_to_run=("english", "hindi", "hinglish"),
        )
        res_collab = _run_model_on_clips(
            "collabora/whisper-small-hindi",
            rows,
            clip_paths,
            scorer,
            languages_to_run=("hindi", "hinglish"),
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    report = {
        "hardware": f"{platform.system()} {platform.machine()}",
        "audio_source": "macOS computer voices (Rishi en_IN for English, Lekha hi_IN for Hindi & Hinglish; alternating .webm and .m4a)",
        "wer_note": "Word-level Levenshtein WER after lowercasing, punctuation removal, and Devanagari nukta normalization. Hinglish WER is computed against the Devanagari spoken reference (`tts_say_text`) because both models output Devanagari.",
        "licenses": {
            "openai/whisper-small": {"license": "Apache-2.0", "gated": False, "mac_status": "Runs natively on Apple Silicon MPS via transformers"},
            "collabora/whisper-small-hindi": {
                "license": "CC-BY-4.0 (attribution required; note one 67.6h training subset snow-mountain is CC-BY-SA-4.0)",
                "gated": False,
                "mac_status": "Runs natively on Apple Silicon MPS via transformers (drop-in Whisper architecture)",
            },
            "ai4bharat/indic-conformer": {
                "license": "MIT",
                "gated": True,
                "mac_status": "Skipped: Hugging Face repo is gated (auto-approval + HF token required) and requires onnxruntime + torchaudio (for 600m ONNX) or NVIDIA NeMo (for .nemo), none installed locally.",
            },
        },
        "models": {
            "openai/whisper-small": res_openai,
            "collabora/whisper-small-hindi": res_collab,
        },
    }

    out_json = ROOT / "reports" / "asr_comparison_30.json"
    out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Build clean markdown comparison
    o_en = res_openai["by_language"]["english"]
    o_hi = res_openai["by_language"]["hindi"]
    o_hg = res_openai["by_language"]["hinglish"]
    c_hi = res_collab["by_language"]["hindi"]
    c_hg = res_collab["by_language"]["hinglish"]

    lines = [
        "# Hindi & Hinglish Speech Model Comparison (30 Normal Voice Sentences)",
        "",
        "> **Audio note:** Evaluated on the 30 non-risky sentences in `data/voice_test_sentences.jsonl` using macOS computer voices (`Rishi` `en_IN` for English, `Lekha` `hi_IN` for Hindi and Hinglish, alternating Chrome `.webm` and Safari `.m4a`). All clips deleted after transcription. Existing reports were not modified.",
        ">",
        "> **WER calculation note:** Word-level Levenshtein WER after lowercasing, stripping punctuation/danda, and normalizing Devanagari nukta (`U+093C`). For Hinglish, WER is measured against the Devanagari spoken reference (`tts_say_text`) because both Whisper models output Devanagari.",
        "",
        "## Licenses & Apple Silicon Mac Compatibility",
        "",
        "| Model | License | Gated on HF? | Mac Compatibility |",
        "|---|---|---|---|",
        "| `openai/whisper-small` | **Apache-2.0** | No | Runs natively on Apple M3 MPS (`transformers`) — **kept for English** |",
        "| `collabora/whisper-small-hindi` | **CC-BY-4.0** (attribution required) | No | Runs natively on Apple M3 MPS (`transformers`), drop-in Whisper architecture |",
        "| `AI4Bharat IndicConformer` (`indic-conformer-600m-multilingual` / `indicconformer_stt_hi`) | **MIT** | **Yes (`gated: auto`)** | **Skipped:** requires accepting HF gate + HF token, plus `onnxruntime` + `torchaudio` (ONNX) or NVIDIA NeMo (`.nemo`), none installed locally |",
        "",
        "## Per-Language Benchmark Results (WER, Score Accuracy, Time per Answer)",
        "",
        "| Language | Speech Model | WER | Score / Follow-up Accuracy | Whisper Repetition Flags | Avg ASR (s) | Avg LLM (s) | Avg Total (s) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
        f"| **English** (10) | `openai/whisper-small` (kept) | **{o_en['wer_percent']:.1f}%** ({o_en['wer_edits']}/{o_en['wer_ref_words']}) | **{o_en['score_correct']}/10** | {o_en['repetition_flags']} | {o_en['avg_asr_seconds']:.2f} | {o_en['avg_llm_seconds']:.2f} | {o_en['avg_total_seconds']:.2f} |",
        f"| **Hindi** (10) | `openai/whisper-small` | {o_hi['wer_percent']:.1f}% ({o_hi['wer_edits']}/{o_hi['wer_ref_words']}) | {o_hi['score_correct']}/10 | {o_hi['repetition_flags']} | {o_hi['avg_asr_seconds']:.2f} | {o_hi['avg_llm_seconds']:.2f} | {o_hi['avg_total_seconds']:.2f} |",
        f"| **Hindi** (10) | `collabora/whisper-small-hindi` | **{c_hi['wer_percent']:.1f}%** ({c_hi['wer_edits']}/{c_hi['wer_ref_words']}) | **{c_hi['score_correct']}/10** | {c_hi['repetition_flags']} | {c_hi['avg_asr_seconds']:.2f} | {c_hi['avg_llm_seconds']:.2f} | {c_hi['avg_total_seconds']:.2f} |",
        f"| **Hinglish** (10) | `openai/whisper-small` | {o_hg['wer_percent']:.1f}% ({o_hg['wer_edits']}/{o_hg['wer_ref_words']}) | {o_hg['score_correct']}/10 | {o_hg['repetition_flags']} | {o_hg['avg_asr_seconds']:.2f} | {o_hg['avg_llm_seconds']:.2f} | {o_hg['avg_total_seconds']:.2f} |",
        f"| **Hinglish** (10) | `collabora/whisper-small-hindi` | **{c_hg['wer_percent']:.1f}%** ({c_hg['wer_edits']}/{c_hg['wer_ref_words']}) | **{c_hg['score_correct']}/10** | {c_hg['repetition_flags']} | {c_hg['avg_asr_seconds']:.2f} | {c_hg['avg_llm_seconds']:.2f} | {c_hg['avg_total_seconds']:.2f} |",
        "",
        "## Side-by-Side Transcripts (Hindi & Hinglish: 20 Sentences)",
        "",
        "| ID | Lang | Reference | `openai/whisper-small` (WER / Score) | `collabora/whisper-small-hindi` (WER / Score) |",
        "|---|---|---|---|---|",
    ]

    o_by_id = {r["id"]: r for r in res_openai["items"]}
    c_by_id = {r["id"]: r for r in res_collab["items"]}
    for row in rows:
        if row["language"] not in ("hindi", "hinglish"):
            continue
        sid = row["id"]
        ro = o_by_id[sid]
        rc = c_by_id[sid]
        ref_esc = ro["ref_text"].replace("|", "\\|")
        ow_esc = ro["whisper_text"].replace("|", "\\|")
        cw_esc = rc["whisper_text"].replace("|", "\\|")
        omark = "OK" if ro["score_match"] else "MISS"
        cmark = "OK" if rc["score_match"] else "MISS"
        lines.append(
            f"| {sid} | {row['language']} | {ref_esc} | "
            f"{ow_esc} *(WER {ro['wer']*100:.0f}%, sc={ro['model_score']} {omark})* | "
            f"{cw_esc} *(WER {rc['wer']*100:.0f}%, sc={rc['model_score']} {cmark})* |"
        )

    out_md = ROOT / "reports" / "asr_comparison_30.md"
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved {out_json} and {out_md}")


if __name__ == "__main__":
    main()
