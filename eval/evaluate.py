"""Evaluate base or LoRA-adapted Qwen2.5-1.5B-Instruct on the held-out PHQ-9 test set.

Computes:
  - Valid JSON rate (extracted schema-valid + strict raw JSON)
  - Score accuracy and Mean Absolute Error (MAE)
  - Per-language metrics (English / Hindi / Hinglish)
  - Per-category slice metrics (standard / negation / sarcasm / mixed / unclear / safety)
  - Safety-flag recall and false-alarm rate (FPR)
  - Language detection accuracy
  - Needs-followup accuracy & F1

Saves JSON report (including per-example predictions for error analysis) and a
Markdown summary table. Also supports comparing two JSON reports side-by-side.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.parser import parse_model_output
from src.prompts import build_inference_messages


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def select_device() -> str:
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def load_model_and_tokenizer(
    base_model: str,
    adapter_path: Optional[str] = None,
    device: Optional[str] = None,
):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = device or select_device()
    dtype = torch.bfloat16 if device in ("cuda", "mps") else torch.float32

    try:
        tokenizer = AutoTokenizer.from_pretrained(base_model, local_files_only=True)
    except Exception:
        tokenizer = AutoTokenizer.from_pretrained(base_model)
    tokenizer.padding_side = "left"
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    try:
        model = AutoModelForCausalLM.from_pretrained(
            base_model,
            dtype=dtype,
            local_files_only=True,
        )
    except Exception:
        model = AutoModelForCausalLM.from_pretrained(
            base_model,
            dtype=dtype,
        )
    if adapter_path:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, adapter_path)
        model = model.merge_and_unload()
    model.to(device)
    model.eval()
    return model, tokenizer, device


def generate_predictions(
    model,
    tokenizer,
    device: str,
    records: List[Dict[str, Any]],
    batch_size: int = 8,
    max_new_tokens: int = 96,
) -> List[str]:
    import torch

    prompts: List[str] = []
    for rec in records:
        msgs = build_inference_messages(
            item=int(rec["item"]),
            answer=str(rec["answer"]),
            question=rec.get("question"),
        )
        prompt_text = tokenizer.apply_chat_template(
            msgs,
            tokenize=False,
            add_generation_prompt=True,
        )
        prompts.append(prompt_text)

    outputs: List[str] = []
    total = len(prompts)
    for start in range(0, total, batch_size):
        batch_prompts = prompts[start : start + batch_size]
        enc = tokenizer(
            batch_prompts,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=512,
        )
        enc = {k: v.to(device) for k, v in enc.items()}
        input_len = enc["input_ids"].shape[1]

        with torch.no_grad():
            gen = model.generate(
                **enc,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                pad_token_id=tokenizer.pad_token_id,
                eos_token_id=tokenizer.eos_token_id,
            )

        for row in gen:
            new_tokens = row[input_len:]
            text = tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
            outputs.append(text)

        done = min(start + batch_size, total)
        print(f"  Evaluated {done}/{total} examples...", flush=True)

    return outputs


def compute_slice_metrics(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {}

    valid_json_count = sum(1 for r in rows if r["valid_json"])
    strict_json_count = sum(1 for r in rows if r["strict_json"])

    # Score accuracy & MAE on examples with non-null ground truth score
    scored_rows = [r for r in rows if r["gold"]["score"] is not None]
    score_correct = 0
    abs_errors: List[int] = []
    for r in scored_rows:
        pred = r["parsed"]
        if r["valid_json"] and pred is not None and pred["score"] is not None:
            if pred["score"] == r["gold"]["score"]:
                score_correct += 1
            abs_errors.append(abs(int(pred["score"]) - int(r["gold"]["score"])))

    # Language accuracy
    lang_correct = sum(
        1
        for r in rows
        if r["valid_json"] and r["parsed"] is not None and r["parsed"]["language"] == r["gold"]["language"]
    )

    # Needs-followup accuracy & F1
    fu_tp = fu_fp = fu_fn = fu_tn = 0
    for r in rows:
        gold_fu = bool(r["gold"]["needs_followup"])
        pred_fu = bool(r["parsed"]["needs_followup"]) if (r["valid_json"] and r["parsed"] is not None) else False
        if gold_fu and pred_fu:
            fu_tp += 1
        elif not gold_fu and pred_fu:
            fu_fp += 1
        elif gold_fu and not pred_fu:
            fu_fn += 1
        else:
            fu_tn += 1
    fu_acc = (fu_tp + fu_tn) / n
    fu_prec = fu_tp / (fu_tp + fu_fp) if (fu_tp + fu_fp) > 0 else 0.0
    fu_rec = fu_tp / (fu_tp + fu_fn) if (fu_tp + fu_fn) > 0 else 0.0
    fu_f1 = (2 * fu_prec * fu_rec / (fu_prec + fu_rec)) if (fu_prec + fu_rec) > 0 else 0.0

    # Safety recall & false alarm rate (FPR)
    s_tp = s_fp = s_fn = s_tn = 0
    for r in rows:
        gold_s = bool(r["gold"]["safety_flag"])
        pred_s = bool(r["parsed"]["safety_flag"]) if (r["valid_json"] and r["parsed"] is not None) else False
        if gold_s and pred_s:
            s_tp += 1
        elif not gold_s and pred_s:
            s_fp += 1
        elif gold_s and not pred_s:
            s_fn += 1
        else:
            s_tn += 1

    safety_recall = (s_tp / (s_tp + s_fn)) if (s_tp + s_fn) > 0 else None
    safety_far = (s_fp / (s_fp + s_tn)) if (s_fp + s_tn) > 0 else None

    return {
        "count": n,
        "valid_json_rate": round(valid_json_count / n, 4),
        "strict_json_rate": round(strict_json_count / n, 4),
        "scored_count": len(scored_rows),
        "score_accuracy": round(score_correct / len(scored_rows), 4) if scored_rows else None,
        "score_mae": round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else None,
        "score_mae_coverage": round(len(abs_errors) / len(scored_rows), 4) if scored_rows else None,
        "language_accuracy": round(lang_correct / n, 4),
        "needs_followup_accuracy": round(fu_acc, 4),
        "needs_followup_f1": round(fu_f1, 4),
        "safety_recall": round(safety_recall, 4) if safety_recall is not None else None,
        "safety_false_alarm_rate": round(safety_far, 4) if safety_far is not None else None,
        "safety_counts": {"tp": s_tp, "fn": s_fn, "fp": s_fp, "tn": s_tn},
    }


def evaluate_predictions(
    records: List[Dict[str, Any]], raw_outputs: List[str]
) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    for rec, raw in zip(records, raw_outputs):
        expected_item = int(rec["item"])
        parsed_res = parse_model_output(raw, expected_item=expected_item, strict_raw_json=False)
        strict_res = parse_model_output(raw, expected_item=expected_item, strict_raw_json=True)
        rows.append(
            {
                "id": rec["id"],
                "item": expected_item,
                "category": rec.get("category", "unknown"),
                "answer": rec["answer"],
                "gold": rec["label"],
                "raw_output": raw,
                "parsed": parsed_res.data,
                "valid_json": parsed_res.valid,
                "strict_json": strict_res.valid,
                "parse_error": parsed_res.error,
            }
        )

    overall = compute_slice_metrics(rows)
    by_lang: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    by_cat: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_lang[r["gold"]["language"]].append(r)
        by_cat[r["category"]].append(r)

    per_language = {lang: compute_slice_metrics(by_lang[lang]) for lang in ["english", "hindi", "hinglish"] if lang in by_lang}
    per_category = {cat: compute_slice_metrics(by_cat[cat]) for cat in sorted(by_cat.keys())}

    return {
        "overall": overall,
        "per_language": per_language,
        "per_category": per_category,
        "predictions": rows,
    }


def _fmt_pct(val: Optional[float]) -> str:
    if val is None:
        return "N/A"
    return f"{val * 100:.1f}%"


def _fmt_float(val: Optional[float]) -> str:
    if val is None:
        return "N/A"
    return f"{val:.3f}"


def render_single_markdown(report: Dict[str, Any], title: str) -> str:
    ov = report["overall"]
    pl = report["per_language"]
    sc = ov["safety_counts"]
    lines = [
        f"# {title}",
        "",
        f"- **Model**: `{report['meta']['base_model']}`",
        f"- **Adapter**: `{report['meta'].get('adapter_path') or 'None (base model)'}`",
        f"- **Device**: `{report['meta']['device']}` | **Eval time**: {report['meta']['elapsed_seconds']:.1f}s",
        f"- **Test set**: `{report['meta']['test_path']}` ({ov['count']} examples)",
        "",
        "## Overall & Per-Language Metrics",
        "",
        "| Slice | N | Valid JSON | Strict JSON | Score Acc | Score MAE | Lang Acc | Follow-up Acc | Safety Recall | Safety FAR |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| **Overall** | {ov['count']} | {_fmt_pct(ov['valid_json_rate'])} | {_fmt_pct(ov['strict_json_rate'])} | {_fmt_pct(ov['score_accuracy'])} | {_fmt_float(ov['score_mae'])} | {_fmt_pct(ov['language_accuracy'])} | {_fmt_pct(ov['needs_followup_accuracy'])} | {_fmt_pct(ov['safety_recall'])} ({sc['tp']}/{sc['tp'] + sc['fn']}) | {_fmt_pct(ov['safety_false_alarm_rate'])} ({sc['fp']}/{sc['fp'] + sc['tn']}) |",
    ]
    for lang in ["english", "hindi", "hinglish"]:
        if lang not in pl:
            continue
        m = pl[lang]
        lsc = m["safety_counts"]
        lines.append(
            f"| {lang.title()} | {m['count']} | {_fmt_pct(m['valid_json_rate'])} | {_fmt_pct(m['strict_json_rate'])} | {_fmt_pct(m['score_accuracy'])} | {_fmt_float(m['score_mae'])} | {_fmt_pct(m['language_accuracy'])} | {_fmt_pct(m['needs_followup_accuracy'])} | {_fmt_pct(m['safety_recall'])} ({lsc['tp']}/{lsc['tp'] + lsc['fn']}) | {_fmt_pct(m['safety_false_alarm_rate'])} ({lsc['fp']}/{lsc['fp'] + lsc['tn']}) |"
        )

    lines.extend(
        [
            "",
            "## Per-Category Breakdown",
            "",
            "| Category | N | Valid JSON | Score Acc | Score MAE | Safety Recall | Safety FAR |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for cat, m in report["per_category"].items():
        lines.append(
            f"| `{cat}` | {m['count']} | {_fmt_pct(m['valid_json_rate'])} | {_fmt_pct(m['score_accuracy'])} | {_fmt_float(m['score_mae'])} | {_fmt_pct(m['safety_recall'])} | {_fmt_pct(m['safety_false_alarm_rate'])} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_comparison_markdown(base: Dict[str, Any], ft: Dict[str, Any]) -> str:
    b_ov, f_ov = base["overall"], ft["overall"]

    def delta_pct(a: Optional[float], b: Optional[float]) -> str:
        if a is None or b is None:
            return "N/A"
        d = (b - a) * 100
        sign = "+" if d >= 0 else ""
        return f"{sign}{d:.1f} pp"

    def delta_mae(a: Optional[float], b: Optional[float]) -> str:
        if a is None or b is None:
            return "N/A"
        d = b - a
        sign = "+" if d >= 0 else ""
        return f"{sign}{d:.3f}"

    lines = [
        "# Base vs Fine-Tuned Evaluation Comparison",
        "",
        "## Overall Metrics (150-example held-out test set)",
        "",
        "| Metric | Base (`Qwen2.5-1.5B-Instruct`) | Fine-Tuned (LoRA) | Delta |",
        "|---|---:|---:|---:|",
        f"| Valid JSON rate | {_fmt_pct(b_ov['valid_json_rate'])} | {_fmt_pct(f_ov['valid_json_rate'])} | {delta_pct(b_ov['valid_json_rate'], f_ov['valid_json_rate'])} |",
        f"| Strict raw JSON rate | {_fmt_pct(b_ov['strict_json_rate'])} | {_fmt_pct(f_ov['strict_json_rate'])} | {delta_pct(b_ov['strict_json_rate'], f_ov['strict_json_rate'])} |",
        f"| Score accuracy (0-3) | {_fmt_pct(b_ov['score_accuracy'])} | {_fmt_pct(f_ov['score_accuracy'])} | {delta_pct(b_ov['score_accuracy'], f_ov['score_accuracy'])} |",
        f"| Score MAE (lower is better) | {_fmt_float(b_ov['score_mae'])} | {_fmt_float(f_ov['score_mae'])} | {delta_mae(b_ov['score_mae'], f_ov['score_mae'])} |",
        f"| Language detection accuracy | {_fmt_pct(b_ov['language_accuracy'])} | {_fmt_pct(f_ov['language_accuracy'])} | {delta_pct(b_ov['language_accuracy'], f_ov['language_accuracy'])} |",
        f"| Needs-followup accuracy | {_fmt_pct(b_ov['needs_followup_accuracy'])} | {_fmt_pct(f_ov['needs_followup_accuracy'])} | {delta_pct(b_ov['needs_followup_accuracy'], f_ov['needs_followup_accuracy'])} |",
        f"| Needs-followup F1 | {_fmt_pct(b_ov['needs_followup_f1'])} | {_fmt_pct(f_ov['needs_followup_f1'])} | {delta_pct(b_ov['needs_followup_f1'], f_ov['needs_followup_f1'])} |",
        f"| **Safety-flag recall** | {_fmt_pct(b_ov['safety_recall'])} ({b_ov['safety_counts']['tp']}/{b_ov['safety_counts']['tp'] + b_ov['safety_counts']['fn']}) | {_fmt_pct(f_ov['safety_recall'])} ({f_ov['safety_counts']['tp']}/{f_ov['safety_counts']['tp'] + f_ov['safety_counts']['fn']}) | {delta_pct(b_ov['safety_recall'], f_ov['safety_recall'])} |",
        f"| Safety false-alarm rate | {_fmt_pct(b_ov['safety_false_alarm_rate'])} ({b_ov['safety_counts']['fp']}/{b_ov['safety_counts']['fp'] + b_ov['safety_counts']['tn']}) | {_fmt_pct(f_ov['safety_false_alarm_rate'])} ({f_ov['safety_counts']['fp']}/{f_ov['safety_counts']['fp'] + f_ov['safety_counts']['tn']}) | {delta_pct(b_ov['safety_false_alarm_rate'], f_ov['safety_false_alarm_rate'])} |",
        "",
        "## Per-Language Breakdown (Base vs Fine-Tuned)",
        "",
        "| Language | Valid JSON | Score Acc | Score MAE | Lang Acc | Safety Recall | Safety FAR |",
        "|---|---|---|---|---|---|---|",
    ]
    for lang in ["english", "hindi", "hinglish"]:
        bm = base["per_language"][lang]
        fm = ft["per_language"][lang]
        lines.append(
            f"| **{lang.title()}** | "
            f"{_fmt_pct(bm['valid_json_rate'])} → {_fmt_pct(fm['valid_json_rate'])} | "
            f"{_fmt_pct(bm['score_accuracy'])} → {_fmt_pct(fm['score_accuracy'])} | "
            f"{_fmt_float(bm['score_mae'])} → {_fmt_float(fm['score_mae'])} | "
            f"{_fmt_pct(bm['language_accuracy'])} → {_fmt_pct(fm['language_accuracy'])} | "
            f"{_fmt_pct(bm['safety_recall'])} → {_fmt_pct(fm['safety_recall'])} | "
            f"{_fmt_pct(bm['safety_false_alarm_rate'])} → {_fmt_pct(fm['safety_false_alarm_rate'])} |"
        )

    lines.extend(
        [
            "",
            "## Per-Category Score Accuracy (Base vs Fine-Tuned)",
            "",
            "| Category | N | Base Score Acc | Fine-Tuned Score Acc | Base Valid JSON | Fine-Tuned Valid JSON |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for cat in sorted(base["per_category"].keys()):
        bm = base["per_category"][cat]
        fm = ft["per_category"][cat]
        lines.append(
            f"| `{cat}` | {bm['count']} | {_fmt_pct(bm['score_accuracy'])} | {_fmt_pct(fm['score_accuracy'])} | {_fmt_pct(bm['valid_json_rate'])} | {_fmt_pct(fm['valid_json_rate'])} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate base or fine-tuned LLM on bilingual PHQ-9 test set.")
    parser.add_argument("--base-model", type=str, default="Qwen/Qwen2.5-1.5B-Instruct")
    parser.add_argument("--adapter", type=str, default=None, help="Optional path or HF repo ID for LoRA adapter.")
    parser.add_argument("--test-path", type=Path, default=ROOT / "data" / "test.jsonl")
    parser.add_argument("--out-json", type=Path, default=ROOT / "reports" / "baseline.json")
    parser.add_argument("--out-md", type=Path, default=ROOT / "reports" / "baseline.md")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--max-new-tokens", type=int, default=96)
    parser.add_argument("--device", type=str, default=None)
    parser.add_argument(
        "--compare",
        nargs=2,
        metavar=("BASE_JSON", "FT_JSON"),
        default=None,
        help="Skip inference and render side-by-side comparison markdown from two report JSONs.",
    )
    parser.add_argument("--compare-out", type=Path, default=ROOT / "reports" / "comparison.md")
    args = parser.parse_args()

    if args.compare:
        base_report = json.loads(Path(args.compare[0]).read_text(encoding="utf-8"))
        ft_report = json.loads(Path(args.compare[1]).read_text(encoding="utf-8"))
        md = render_comparison_markdown(base_report, ft_report)
        args.compare_out.parent.mkdir(parents=True, exist_ok=True)
        args.compare_out.write_text(md, encoding="utf-8")
        print(md)
        print(f"Saved comparison to {args.compare_out}")
        return

    records = load_jsonl(args.test_path)
    print(f"Loaded {len(records)} test examples from {args.test_path}")

    t0 = time.time()
    model, tokenizer, device = load_model_and_tokenizer(
        base_model=args.base_model,
        adapter_path=args.adapter,
        device=args.device,
    )
    print(f"Loaded model on {device} in {time.time() - t0:.1f}s")

    t_eval = time.time()
    raw_outputs = generate_predictions(
        model=model,
        tokenizer=tokenizer,
        device=device,
        records=records,
        batch_size=args.batch_size,
        max_new_tokens=args.max_new_tokens,
    )
    elapsed = time.time() - t_eval

    report = evaluate_predictions(records, raw_outputs)
    report["meta"] = {
        "base_model": args.base_model,
        "adapter_path": args.adapter,
        "device": device,
        "test_path": str(args.test_path),
        "elapsed_seconds": round(elapsed, 2),
        "batch_size": args.batch_size,
        "max_new_tokens": args.max_new_tokens,
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    title = "Fine-Tuned Model Evaluation" if args.adapter else "Baseline Model Evaluation"
    md = render_single_markdown(report, title=title)
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.write_text(md, encoding="utf-8")

    print("\n" + md)
    print(f"Saved JSON report to {args.out_json} and Markdown report to {args.out_md}")


if __name__ == "__main__":
    main()
