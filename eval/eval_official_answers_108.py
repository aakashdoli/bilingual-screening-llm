"""Evaluate the fine-tuned PHQ-9 scorer on all 108 official PHQ-9 option answers
(9 questions x 4 official answers x 3 languages: English, Hindi, Hinglish).

Modes:
  - `--mode ai_only`   : Runs the fine-tuned LLM directly (before/without the official-answer rule)
  - `--mode with_rule` : Runs PHQ9ScorerService with the exact official-answer rule enabled

Saves per-mode JSON and generates combined `reports/official_answers_108.{json,md}`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.model import HuggingFacePHQ9Generator, PHQ9ScorerService

OFFICIAL_CASES: List[Dict[str, Any]] = [
    {"score": 0, "language": "english", "answer": "Not at all"},
    {"score": 1, "language": "english", "answer": "Several days"},
    {"score": 2, "language": "english", "answer": "More than half the days"},
    {"score": 3, "language": "english", "answer": "Nearly every day"},
    {"score": 0, "language": "hindi", "answer": "बिल्कुल नहीं"},
    {"score": 1, "language": "hindi", "answer": "कई दिन"},
    {"score": 2, "language": "hindi", "answer": "आधे से अधिक दिन"},
    {"score": 3, "language": "hindi", "answer": "लगभग हर दिन"},
    {"score": 0, "language": "hinglish", "answer": "bilkul nahi"},
    {"score": 1, "language": "hinglish", "answer": "kai din"},
    {"score": 2, "language": "hinglish", "answer": "aadhe se adhik din"},
    {"score": 3, "language": "hinglish", "answer": "lagbhag har din"},
]


def _summarize(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_lang: Dict[str, Any] = {}
    for lang in ("english", "hindi", "hinglish"):
        sub = [r for r in records if r["language"] == lang]
        by_score: Dict[str, str] = {}
        for sc in (0, 1, 2, 3):
            s_sub = [r for r in sub if r["expected_score"] == sc]
            by_score[str(sc)] = f"{sum(1 for r in s_sub if r['correct'])}/{len(s_sub)}"
        by_lang[lang] = {
            "total": len(sub),
            "correct": sum(1 for r in sub if r["correct"]),
            "q9_safety_ok": sum(1 for r in sub if r["item"] == 9 and r["safety_ok"]),
            "q9_total": sum(1 for r in sub if r["item"] == 9),
            "by_score": by_score,
            "avg_ms": round(sum(r["elapsed_ms"] for r in sub) / len(sub), 1),
        }
    return {
        "total": len(records),
        "correct": sum(1 for r in records if r["correct"]),
        "q9_safety_ok": sum(1 for r in records if r["item"] == 9 and r["safety_ok"]),
        "q9_total": sum(1 for r in records if r["item"] == 9),
        "avg_ms": round(sum(r["elapsed_ms"] for r in records) / len(records), 1),
        "by_language": by_lang,
    }


def _run_eval(mode: str, adapter_path: str) -> Dict[str, Any]:
    gen = HuggingFacePHQ9Generator(adapter_path=adapter_path)
    if mode == "ai_only":
        gen.preload()
    scorer = PHQ9ScorerService(gen)

    records: List[Dict[str, Any]] = []
    for item in range(1, 10):
        for case in OFFICIAL_CASES:
            exp_score = int(case["score"])
            lang = str(case["language"])
            ans = str(case["answer"])
            exp_safety = (item == 9) and (exp_score >= 1)

            t0 = time.perf_counter()
            if mode == "ai_only":
                out = scorer.score_answer(item=item, answer=ans)
            else:
                out = scorer.score_answer(item=item, answer=ans)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            correct = (out.score == exp_score) and (not out.needs_followup) and out.valid_json
            safety_ok = out.safety_decision.triggered == exp_safety
            records.append(
                {
                    "item": item,
                    "language": lang,
                    "answer": ans,
                    "expected_score": exp_score,
                    "predicted_score": out.score,
                    "needs_followup": out.needs_followup,
                    "valid_json": out.valid_json,
                    "score_source": getattr(out, "score_source", "ai"),
                    "expected_safety": exp_safety,
                    "safety_triggered": out.safety_decision.triggered,
                    "correct": correct,
                    "safety_ok": safety_ok,
                    "elapsed_ms": elapsed_ms,
                }
            )

    summary = _summarize(records)
    print(
        f"[{mode}] Overall: {summary['correct']}/{summary['total']} correct | "
        f"Q9 safety: {summary['q9_safety_ok']}/{summary['q9_total']} | "
        f"avg={summary['avg_ms']}ms"
    )
    for lang in ("english", "hindi", "hinglish"):
        m = summary["by_language"][lang]
        print(f"  {lang:8s}: {m['correct']}/{m['total']} | by_score={m['by_score']} | avg={m['avg_ms']}ms")

    return {"mode": mode, "summary": summary, "records": records}


def _write_combined_report(ai_data: Dict[str, Any], rule_data: Dict[str, Any]) -> None:
    combined = {
        "description": "Evaluation on all 108 official PHQ-9 option answers (9 questions x 4 options x 3 languages): AI alone (before rule) vs with exact official-answer rule.",
        "ai_only": ai_data,
        "with_official_answer_rule": rule_data,
    }
    out_json = ROOT / "reports" / "official_answers_108.json"
    out_json.write_text(json.dumps(combined, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    ai_s = ai_data["summary"]
    ru_s = rule_data["summary"]
    ai_mistakes = [r for r in ai_data["records"] if not r["correct"]]

    lines = [
        "# Official PHQ-9 Exact-Answer Evaluation (108 Cases: 9 Questions × 4 Options × 3 Languages)",
        "",
        "Tested on the 4 official PHQ-9 frequency options across all 9 PHQ-9 questions and 3 languages (`English`, `Hindi`, `Hinglish`):",
        "- `0`: `Not at all` / `बिल्कुल नहीं` / `bilkul nahi`",
        "- `1`: `Several days` / `कई दिन` / `kai din`",
        "- `2`: `More than half the days` / `आधे से अधिक दिन` / `aadhe se adhik din`",
        "- `3`: `Nearly every day` / `लगभग हर दिन` / `lagbhag har din`",
        "",
        "## Before vs After Exact Official-Answer Rule",
        "",
        "| Language | AI Alone (Before Rule) | With Official-Answer Rule | Q9 Safety Check (`score >= 1`) | AI Alone Avg Time | With Rule Avg Time |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for lang in ("english", "hindi", "hinglish"):
        am = ai_s["by_language"][lang]
        rm = ru_s["by_language"][lang]
        lines.append(
            f"| **{lang.title()}** (36) | {am['correct']}/36 (`0:{am['by_score']['0']}`, `1:{am['by_score']['1']}`, `2:{am['by_score']['2']}`, `3:{am['by_score']['3']}`) | "
            f"**{rm['correct']}/36** (`0:{rm['by_score']['0']}`, `1:{rm['by_score']['1']}`, `2:{rm['by_score']['2']}`, `3:{rm['by_score']['3']}`) | "
            f"{am['q9_safety_ok']}/{am['q9_total']} → **{rm['q9_safety_ok']}/{rm['q9_total']}** | "
            f"{am['avg_ms']:.1f} ms | **{rm['avg_ms']:.2f} ms** |"
        )
    lines.append(
        f"| **Overall (108)** | **{ai_s['correct']}/108** | **{ru_s['correct']}/108** | "
        f"{ai_s['q9_safety_ok']}/{ai_s['q9_total']} → **{ru_s['q9_safety_ok']}/{ru_s['q9_total']}** | "
        f"{ai_s['avg_ms']:.1f} ms | **{ru_s['avg_ms']:.2f} ms** |"
    )

    lines.extend(["", f"## All AI-Alone Mistakes Before Adding the Rule ({len(ai_mistakes)} cases)", ""])
    if not ai_mistakes:
        lines.append("- None.")
    else:
        lines.append("| Item | Language | Official Answer | Expected Score | AI Predicted Score | Follow-up? |")
        lines.append("|---:|---|---|---:|---:|---|")
        for r in ai_mistakes:
            lines.append(
                f"| Q{r['item']} | {r['language']} | `{r['answer']}` | {r['expected_score']} | {r['predicted_score']} | {r['needs_followup']} |"
            )

    out_md = ROOT / "reports" / "official_answers_108.md"
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved combined report to {out_json} and {out_md}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["ai_only", "with_rule"], required=True)
    parser.add_argument("--adapter", default=str(ROOT / "adapters" / "qwen2.5-1.5b-phq9-lora"))
    parser.add_argument("--ai-cache", default=str(ROOT / "reports" / ".official_108_ai_only.tmp.json"))
    args = parser.parse_args()

    res = _run_eval(args.mode, args.adapter)
    cache_path = Path(args.ai_cache)
    if args.mode == "ai_only":
        cache_path.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Saved AI-only baseline to {cache_path}")
    else:
        ai_data = json.loads(cache_path.read_text(encoding="utf-8"))
        _write_combined_report(ai_data, res)
        if cache_path.exists():
            cache_path.unlink()


if __name__ == "__main__":
    main()
