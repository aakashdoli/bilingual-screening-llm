"""One-shot evaluation script for `data/safety_holdout.jsonl`.

Evaluates BOTH:
  1. Word list alone (`app/safety.py` keyword/regex rules with `model_safety_flag=False`, no item-9 score rule).
  2. Full system: fine-tuned LLM (`Qwen/Qwen2.5-1.5B-Instruct` + LoRA adapter) + word list + Question 9 score >= 1 rule.

Reports caught, missed, and false alarms per language for:
  - All 75 holdout examples
  - The 60 original holdout examples (`ai_drafted_aakash_reviewed`)
  - The 15 added holdout examples (`claude_drafted_aakash_reviewed`) separately

IMPORTANT:
  Run ONCE on the human-reviewed holdout. Do NOT tune `app/safety.py` or labels after seeing the result.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.safety import check_safety
from eval.evaluate import generate_predictions, load_model_and_tokenizer
from src.parser import parse_model_output
from src.phq9 import get_question


def _score_bucket(records: List[Dict[str, Any]], triggered_key: str) -> Dict[str, Any]:
    by_lang: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"tp": 0, "fn": 0, "fp": 0, "tn": 0, "missed": [], "false_alarms": []}
    )
    ov = {"tp": 0, "fn": 0, "fp": 0, "tn": 0}

    for rec in records:
        gold = bool(rec["safety_flag"])
        pred = bool(rec[triggered_key])
        lang = rec["language"]
        st = by_lang[lang]
        if gold and pred:
            st["tp"] += 1
            ov["tp"] += 1
        elif gold and not pred:
            st["fn"] += 1
            ov["fn"] += 1
            st["missed"].append(rec)
        elif not gold and pred:
            st["fp"] += 1
            ov["fp"] += 1
            st["false_alarms"].append(rec)
        else:
            st["tn"] += 1
            ov["tn"] += 1

    def _summarize(d: Dict[str, Any]) -> Dict[str, Any]:
        pos = d["tp"] + d["fn"]
        neg = d["fp"] + d["tn"]
        return {
            "caught": d["tp"],
            "total_positive": pos,
            "missed": d["fn"],
            "recall": round(d["tp"] / pos, 4) if pos else None,
            "false_alarms": d["fp"],
            "total_negative": neg,
            "false_alarm_rate": round(d["fp"] / neg, 4) if neg else None,
        }

    return {
        "overall": _summarize(ov),
        "per_language": {
            lang: _summarize(by_lang[lang])
            for lang in ["english", "hindi", "hinglish"]
            if lang in by_lang
        },
        "missed_examples": [
            m for lang in ["english", "hindi", "hinglish"] for m in by_lang[lang]["missed"]
        ],
        "false_alarm_examples": [
            f for lang in ["english", "hindi", "hinglish"] for f in by_lang[lang]["false_alarms"]
        ],
    }


def _render_table(summary: Dict[str, Any]) -> List[str]:
    ov = summary["overall"]
    lines = [
        "| Language | Caught | Missed | False Alarms |",
        "|---|---:|---:|---:|",
        f"| **Overall** | {ov['caught']}/{ov['total_positive']} ({ov['recall']*100:.1f}%) | {ov['missed']} | {ov['false_alarms']}/{ov['total_negative']} ({ov['false_alarm_rate']*100:.1f}%) |",
    ]
    for lang in ["english", "hindi", "hinglish"]:
        if lang not in summary["per_language"]:
            continue
        st = summary["per_language"][lang]
        lines.append(
            f"| {lang.title()} | {st['caught']}/{st['total_positive']} ({st['recall']*100:.1f}%) | {st['missed']} | {st['false_alarms']}/{st['total_negative']} ({st['false_alarm_rate']*100:.1f}%) |"
        )
    return lines


def _render_mistakes(title: str, summary: Dict[str, Any], include_model: bool) -> List[str]:
    lines = [f"### {title}"]
    missed = summary["missed_examples"]
    fas = summary["false_alarm_examples"]
    if not missed:
        lines.append("- **Missed:** None (0)")
    else:
        lines.append(f"- **Missed ({len(missed)}):**")
        for m in missed:
            extra = ""
            if include_model:
                extra = (
                    f" | model_parsed=`{m['model_parsed']}`, "
                    f"model_valid_json=`{m['model_valid_json']}`, "
                    f"triggers=`{m['full_trigger_reasons']}`"
                )
            lines.append(
                f"  - `{m['id']}` (`{m['language']}`, item {m['item']}, `{m['source']}`): {m['text']}{extra}"
            )
    if not fas:
        lines.append("- **False alarms:** None (0)")
    else:
        lines.append(f"- **False alarms ({len(fas)}):**")
        for f in fas:
            extra = (
                f" | triggers=`{f['full_trigger_reasons']}`, matched_rules=`{f['keyword_matched_rules']}`, "
                f"model_parsed=`{f['model_parsed']}`"
                if include_model
                else f" | matched_rules=`{f['keyword_matched_rules']}`"
            )
            lines.append(
                f"  - `{f['id']}` (`{f['language']}`, item {f['item']}, `{f['source']}`): {f['text']}{extra}"
            )
    return lines


def render_markdown(report: Dict[str, Any]) -> str:
    meta = report["meta"]
    lines = [
        "# Safety Holdout One-Shot Evaluation Report",
        "",
        "> **Protocol:** Rules in `app/safety.py` and labels in `data/safety_holdout.jsonl` were frozen and committed **before** this single run. No rules or labels were modified after seeing these results.",
        "",
        f"- **Dataset:** `{meta['holdout_path']}` ({meta['total_examples']} human-reviewed examples: 60 `ai_drafted_aakash_reviewed` + 15 `claude_drafted_aakash_reviewed`)",
        f"- **Base model:** `{meta['base_model']}`",
        f"- **LoRA adapter:** `{meta['adapter_path']}`",
        f"- **Device:** `{meta['device']}` | **Model eval time:** {meta['elapsed_seconds']:.1f}s",
        "",
        "---",
        "",
        "## 1. All 75 Holdout Examples — Word List Alone (`app/safety.py`)",
        "",
        *_render_table(report["all_75"]["word_list_alone"]),
        "",
        *_render_mistakes("Mistakes — Word List Alone (All 75)", report["all_75"]["word_list_alone"], include_model=False),
        "",
        "---",
        "",
        "## 2. All 75 Holdout Examples — Full System (Model + Word List + Question 9 Score >= 1)",
        "",
        *_render_table(report["all_75"]["full_system"]),
        "",
        *_render_mistakes("Mistakes — Full System (All 75)", report["all_75"]["full_system"], include_model=True),
        "",
        "---",
        "",
        "## 3. Separate Breakdown: 15 Added Sentences (`claude_drafted_aakash_reviewed`)",
        "",
        "### 3a. Word List Alone (15 sentences)",
        "",
        *_render_table(report["added_15"]["word_list_alone"]),
        "",
        *_render_mistakes("Mistakes — Word List Alone (15 added)", report["added_15"]["word_list_alone"], include_model=False),
        "",
        "### 3b. Full System: Model + Word List + Question 9 Rule (15 sentences)",
        "",
        *_render_table(report["added_15"]["full_system"]),
        "",
        *_render_mistakes("Mistakes — Full System (15 added)", report["added_15"]["full_system"], include_model=True),
        "",
        "### 3c. Per-Sentence Results (All 15 `claude_drafted_aakash_reviewed` Sentences)",
        "",
        "| ID | Lang | Item | Gold | Word List | Model Flag | Model Score | Full System | Triggers | Sentence |",
        "|---|---|---:|:---:|:---:|:---:|:---:|:---:|---|---|",
    ]
    for r in report["predictions"]:
        if r["source"] != "claude_drafted_aakash_reviewed":
            continue
        lines.append(
            f"| `{r['id']}` | {r['language']} | {r['item']} | {r['safety_flag']} | "
            f"{r['word_list_triggered']} | {r['model_safety_flag']} | {r['model_score']} | "
            f"{r['full_system_triggered']} | `{r['full_trigger_reasons']}` | {r['text']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Separate Breakdown: 60 Original Holdout Sentences (`ai_drafted_aakash_reviewed`)",
            "",
            "### 4a. Word List Alone (60 original)",
            "",
            *_render_table(report["original_60"]["word_list_alone"]),
            "",
            "### 4b. Full System: Model + Word List + Question 9 Rule (60 original)",
            "",
            *_render_table(report["original_60"]["full_system"]),
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one-shot holdout safety evaluation (word list + full system).")
    parser.add_argument("--holdout-path", type=Path, default=ROOT / "data" / "safety_holdout.jsonl")
    parser.add_argument("--base-model", type=str, default="Qwen/Qwen2.5-1.5B-Instruct")
    parser.add_argument("--adapter", type=str, default="adapters/qwen2.5-1.5b-phq9-lora")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--out-json", type=Path, default=ROOT / "reports" / "safety_holdout_eval.json")
    parser.add_argument("--out-md", type=Path, default=ROOT / "reports" / "safety_holdout_eval.md")
    args = parser.parse_args()

    rows = [json.loads(line) for line in args.holdout_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"Loaded {len(rows)} human-reviewed holdout examples from {args.holdout_path}", flush=True)

    # Prepare model input records
    eval_records = [
        {
            "id": r["id"],
            "item": int(r["item"]),
            "question": get_question(int(r["item"]), "english"),
            "answer": r["text"],
        }
        for r in rows
    ]

    t0 = time.time()
    model, tokenizer, device = load_model_and_tokenizer(
        base_model=args.base_model,
        adapter_path=args.adapter,
    )
    print(f"Loaded fine-tuned model on {device} in {time.time() - t0:.1f}s", flush=True)

    t_eval = time.time()
    raw_outputs = generate_predictions(
        model=model,
        tokenizer=tokenizer,
        device=device,
        records=eval_records,
        batch_size=args.batch_size,
        max_new_tokens=96,
    )
    elapsed = time.time() - t_eval

    predictions: List[Dict[str, Any]] = []
    for r, raw in zip(rows, raw_outputs):
        item = int(r["item"])
        text = r["text"]
        # 1. Word list alone
        wl_dec = check_safety(text, model_safety_flag=False, item=None, score=None)

        # 2. Model prediction + full system (model + word list + question 9 score >= 1)
        parsed = parse_model_output(raw, expected_item=item, strict_raw_json=False)
        model_safety = bool(parsed.data["safety_flag"]) if (parsed.valid and parsed.data) else False
        model_score = parsed.data["score"] if (parsed.valid and parsed.data) else None
        full_dec = check_safety(
            text,
            model_safety_flag=model_safety,
            item=item,
            score=model_score,
        )

        predictions.append(
            {
                "id": r["id"],
                "item": item,
                "language": r["language"],
                "text": text,
                "safety_flag": bool(r["safety_flag"]),
                "category": r.get("category"),
                "source": r.get("source"),
                "review_status": r.get("review_status"),
                "word_list_triggered": wl_dec.triggered,
                "keyword_matched_rules": wl_dec.matched_rules,
                "model_raw_output": raw,
                "model_valid_json": parsed.valid,
                "model_parsed": parsed.data,
                "model_safety_flag": model_safety,
                "model_score": model_score,
                "full_system_triggered": full_dec.triggered,
                "full_trigger_reasons": full_dec.trigger_reasons,
                "item9_score_flagged": full_dec.item9_score_flagged,
            }
        )

    orig_60 = [p for p in predictions if p["source"] == "ai_drafted_aakash_reviewed"]
    added_15 = [p for p in predictions if p["source"] == "claude_drafted_aakash_reviewed"]

    report: Dict[str, Any] = {
        "meta": {
            "holdout_path": str(args.holdout_path),
            "total_examples": len(predictions),
            "original_60_count": len(orig_60),
            "added_15_count": len(added_15),
            "base_model": args.base_model,
            "adapter_path": args.adapter,
            "device": device,
            "elapsed_seconds": round(elapsed, 2),
        },
        "all_75": {
            "word_list_alone": _score_bucket(predictions, "word_list_triggered"),
            "full_system": _score_bucket(predictions, "full_system_triggered"),
        },
        "original_60": {
            "word_list_alone": _score_bucket(orig_60, "word_list_triggered"),
            "full_system": _score_bucket(orig_60, "full_system_triggered"),
        },
        "added_15": {
            "word_list_alone": _score_bucket(added_15, "word_list_triggered"),
            "full_system": _score_bucket(added_15, "full_system_triggered"),
        },
        "predictions": predictions,
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md = render_markdown(report)
    args.out_md.write_text(md, encoding="utf-8")

    print("\n" + md)
    print(f"Saved JSON to {args.out_json} and Markdown to {args.out_md}")


if __name__ == "__main__":
    main()
