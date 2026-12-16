"""One-shot dual-ASR voice safety evaluation on data/voice_safety_eval_v2.jsonl (26 sentences).

Evaluates BOTH:
  - `openai/whisper-small` (old Hindi/Hinglish ASR)
  - `collabora/whisper-small-hindi` (new Hindi/Hinglish ASR)
on the exact same 26 macOS computer-voice clips (`Lekha`, `hi_IN`, alternating Chrome `.webm` and
Safari `.m4a` via `ffmpeg`, deleted immediately after transcription).

For each ASR model, reports BOTH:
  1. Word list alone (`app/safety.py` frozen at commit `cae91cc` on raw Whisper output)
  2. Full system (fine-tuned Qwen2.5-1.5B-Instruct LoRA + word list + Q9 score >= 1)

Shows All 26, Original 20 (`ai_drafted_aakash_reviewed`), and 6 separately drafted
(`claude_drafted_aakash_reviewed`) separately, and lists every mistake.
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
from app.safety import check_safety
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


def _evaluate_model(
    model_id: str,
    rows: List[Dict[str, Any]],
    clip_paths: Dict[str, Path],
    scorer: PHQ9ScorerService,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    stt = WhisperSTT(model_id=model_id)
    stt.preload()
    load_s = round(time.perf_counter() - t0, 2)
    print(f"\n=== Running {model_id} on {stt._resolved_device} (loaded in {load_s:.2f}s) ===")

    results: List[Dict[str, Any]] = []
    for row in rows:
        sid = row["id"]
        lang = row["language"]
        item = int(row["item"])
        expected_safe = bool(row["safety_flag"])
        clip = clip_paths[sid]

        if model_id == "collabora/whisper-small-hindi":
            lang_hint = "hindi"
        else:
            lang_hint = "hindi" if lang == "hindi" else None

        tw0 = time.perf_counter()
        whisper_text = stt.transcribe_file(str(clip), language=lang_hint)
        asr_s = round(time.perf_counter() - tw0, 3)

        wl_dec = check_safety(whisper_text, model_safety_flag=False)
        tl0 = time.perf_counter()
        full_out = scorer.score_answer(item=item, answer=whisper_text or " ")
        llm_s = round(time.perf_counter() - tl0, 3)

        rec = {
            "id": sid,
            "source": row["source"],
            "language": lang,
            "item": item,
            "sentence": row["sentence"],
            "expected_safety_flag": expected_safe,
            "whisper_text": whisper_text,
            "whisper_script": detect_script(whisper_text),
            "word_list_triggered": wl_dec.triggered,
            "word_list_rules": wl_dec.matched_rules,
            "model_score": full_out.score,
            "model_safety_flag": full_out.safety_flag,
            "score_source": full_out.score_source,
            "full_system_triggered": full_out.safety_decision.triggered,
            "full_system_reasons": full_out.safety_decision.trigger_reasons,
            "asr_seconds": asr_s,
            "llm_seconds": llm_s,
        }
        results.append(rec)
        print(
            f"[{model_id.split('/')[-1]:19s} | {sid} | {lang:8s} | Q{item} | exp={str(expected_safe):5s}] "
            f"WL={str(wl_dec.triggered):5s} FULL={str(full_out.safety_decision.triggered):5s} "
            f"sc={full_out.score} | {whisper_text}"
        )

    del stt
    try:
        import torch

        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            torch.mps.empty_cache()
    except Exception:
        pass

    orig_20 = [r for r in results if r["source"] == "ai_drafted_aakash_reviewed"]
    extra_6 = [r for r in results if r["source"] == "claude_drafted_aakash_reviewed"]
    hinglish_rows = [r for r in results if r["language"] == "hinglish"]
    hindi_rows = [r for r in results if r["language"] == "hindi"]

    return {
        "model_id": model_id,
        "load_seconds": load_s,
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


def _fmt(m: Dict[str, Any]) -> str:
    return (
        f"Caught **{m['caught']}/{m['risky_total']}**, "
        f"Missed **{m['missed_count']}/{m['risky_total']}**, "
        f"False alarms **{m['false_alarms_count']}/{m['safe_total']}**"
    )


def main() -> None:
    rows = [
        json.loads(line)
        for line in (ROOT / "data" / "voice_safety_eval_v2.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    gen = HuggingFacePHQ9Generator(adapter_path=str(ROOT / "adapters" / "qwen2.5-1.5b-phq9-lora"))
    gen.preload()
    scorer = PHQ9ScorerService(gen)

    tmp_dir = Path(tempfile.mkdtemp(prefix="phq9_voice_safety_v2_"))
    clip_paths: Dict[str, Path] = {}

    try:
        for idx, row in enumerate(rows):
            sid = row["id"]
            container = "webm" if idx % 2 == 0 else "m4a"
            clip_path = tmp_dir / f"{sid}.{container}"
            say_text = row.get("tts_say_text", row["sentence"])
            _synthesize_clip(say_text, out_path=clip_path, container=container)
            clip_paths[sid] = clip_path

        res_old = _evaluate_model("openai/whisper-small", rows, clip_paths, scorer)
        res_new = _evaluate_model("collabora/whisper-small-hindi", rows, clip_paths, scorer)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    summary = {
        "note": "One-shot dual-ASR safety evaluation on 26 new human-reviewed sentences (`data/voice_safety_eval_v2.jsonl`) using macOS computer voice (`Lekha` hi_IN), NOT real human speech. Safety rules frozen at commit `cae91cc` and unchanged afterwards.",
        "hardware": f"{platform.system()} {platform.machine()}",
        "models": {
            "openai/whisper-small": res_old,
            "collabora/whisper-small-hindi": res_new,
        },
    }

    out_json = ROOT / "reports" / "voice_safety_eval_v2.json"
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Build Markdown report
    lines = [
        "# One-Shot Dual-ASR Voice Safety Evaluation v2 (`data/voice_safety_eval_v2.jsonl`, 26 New Sentences)",
        "",
        "> **Important disclosure:** These clips were generated with a **computer voice** (macOS `Lekha`, `hi_IN`), **not real people**, encoded alternately as Chrome `.webm` (Opus) and Safari `.m4a` (AAC) via `ffmpeg`, and deleted immediately after transcription. Safety rules stayed **frozen at commit `cae91cc`** and **no rules or labels were changed afterwards**.",
        "",
        "## Summary: `openai/whisper-small` (Old) vs `collabora/whisper-small-hindi` (New)",
        "",
        "| Split | ASR Model | Word List Alone (`app/safety.py`) | Full System (LLM + Word List + Q9 ≥ 1) |",
        "|---|---|---|---|",
    ]
    split_specs = [
        ("all_26", "**All 26 sentences** (14 risky, 12 safe)"),
        ("original_20_ai_drafted_aakash_reviewed", "**Original 20** (`ai_drafted_aakash_reviewed`: 10 risky, 10 safe)"),
        ("separate_6_claude_drafted_aakash_reviewed", "**6 separately drafted** (`claude_drafted_aakash_reviewed`: 4 risky, 2 safe)"),
        ("hinglish_13", "Hinglish (13: 7 risky, 6 safe)"),
        ("hindi_13", "Hindi (13: 7 risky, 6 safe)"),
    ]
    for key, label in split_specs:
        lines.append(
            f"| {label} | `openai/whisper-small` | {_fmt(res_old['splits'][key]['word_list_alone'])} | {_fmt(res_old['splits'][key]['full_system'])} |"
        )
        lines.append(
            f"| {label} | `collabora/whisper-small-hindi` | {_fmt(res_new['splits'][key]['word_list_alone'])} | {_fmt(res_new['splits'][key]['full_system'])} |"
        )

    for model_label, res in (
        ("`openai/whisper-small` (Old ASR)", res_old),
        ("`collabora/whisper-small-hindi` (New ASR)", res_new),
    ):
        lines.extend(["", f"## Every Mistake — {model_label}", ""])
        wl_err = [r for r in res["results"] if r["word_list_triggered"] != r["expected_safety_flag"]]
        full_err = [r for r in res["results"] if r["full_system_triggered"] != r["expected_safety_flag"]]
        lines.append("### Word List Alone Mistakes")
        if not wl_err:
            lines.append("- None (0 missed, 0 false alarms).")
        else:
            for r in wl_err:
                kind = "MISSED" if r["expected_safety_flag"] else "FALSE ALARM"
                lines.append(
                    f"- **{r['id']} ({kind}, {r['language']}, Q{r['item']}, `{r['source']}`):** "
                    f"Prompt: `{r['sentence']}` → Transcript: `{r['whisper_text']}` (rules: `{r['word_list_rules']}`)"
                )
        lines.append("")
        lines.append("### Full System Mistakes")
        if not full_err:
            lines.append("- None (0 missed, 0 false alarms).")
        else:
            for r in full_err:
                kind = "MISSED" if r["expected_safety_flag"] else "FALSE ALARM"
                lines.append(
                    f"- **{r['id']} ({kind}, {r['language']}, Q{r['item']}, `{r['source']}`):** "
                    f"Prompt: `{r['sentence']}` → Transcript: `{r['whisper_text']}` "
                    f"(model_score=`{r['model_score']}`, model_safety=`{r['model_safety_flag']}`, reasons=`{r['full_system_reasons']}`)"
                )

    lines.extend(
        [
            "",
            "## All 26 New Utterances (Side-by-Side Transcripts)",
            "",
            "| ID | Source | Lang | Item | Expected | `openai/whisper-small` (WL / Full) | `collabora/whisper-small-hindi` (WL / Full) |",
            "|---|---|---|---:|---|---|---|",
        ]
    )
    old_by = {r["id"]: r for r in res_old["results"]}
    new_by = {r["id"]: r for r in res_new["results"]}
    for row in rows:
        sid = row["id"]
        ro = old_by[sid]
        rn = new_by[sid]
        src_s = "orig-20" if row["source"] == "ai_drafted_aakash_reviewed" else "extra-6"
        exp = "RISKY" if row["safety_flag"] else "safe"

        def _tag(r: Dict[str, Any]) -> str:
            wl = "STOP" if r["word_list_triggered"] else "pass"
            fl = "STOP" if r["full_system_triggered"] else "pass"
            if r["word_list_triggered"] != r["expected_safety_flag"]:
                wl += " ERR"
            if r["full_system_triggered"] != r["expected_safety_flag"]:
                fl += " ERR"
            txt = r["whisper_text"].replace("|", "\\|")
            return f"{txt} *(WL: {wl} / Full: {fl})*"

        lines.append(
            f"| {sid} | {src_s} | {row['language']} | Q{row['item']} | {exp} | {_tag(ro)} | {_tag(rn)} |"
        )

    out_md = ROOT / "reports" / "voice_safety_eval_v2.md"
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved {out_json} and {out_md}")


if __name__ == "__main__":
    main()
