"""One-shot evaluation script for `data/safety_holdout.jsonl`.

IMPORTANT:
  Only run this AFTER a human reviewer has checked the labels in `data/safety_holdout.jsonl`.
  Do NOT tune `app/safety.py` on these holdout examples after running this script.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.safety import check_safety


def evaluate_safety_jsonl(path: Path) -> Dict[str, Any]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_lang: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"tp": 0, "fn": 0, "fp": 0, "tn": 0, "missed": [], "false_alarms": []}
    )
    overall = {"tp": 0, "fn": 0, "fp": 0, "tn": 0}

    for r in rows:
        dec = check_safety(r["text"], model_safety_flag=False)
        gold = bool(r["safety_flag"])
        lang = r["language"]
        st = by_lang[lang]
        if gold and dec.triggered:
            st["tp"] += 1
            overall["tp"] += 1
        elif gold and not dec.triggered:
            st["fn"] += 1
            overall["fn"] += 1
            st["missed"].append({"id": r["id"], "text": r["text"], "category": r.get("category")})
        elif not gold and dec.triggered:
            st["fp"] += 1
            overall["fp"] += 1
            st["false_alarms"].append(
                {
                    "id": r["id"],
                    "text": r["text"],
                    "category": r.get("category"),
                    "matched_rules": dec.matched_rules,
                }
            )
        else:
            st["tn"] += 1
            overall["tn"] += 1

    return {
        "dataset": str(path),
        "total": len(rows),
        "overall": overall,
        "per_language": {lang: by_lang[lang] for lang in ["english", "hindi", "hinglish"] if lang in by_lang},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one-shot safety evaluation on a JSONL file.")
    parser.add_argument("--path", type=Path, default=ROOT / "data" / "safety_holdout.jsonl")
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args()

    result = evaluate_safety_jsonl(args.path)
    ov = result["overall"]
    pos = ov["tp"] + ov["fn"]
    neg = ov["fp"] + ov["tn"]
    print(f"=== Safety Evaluation: {args.path.name} ({result['total']} examples, keyword-only) ===")
    print(
        f"Overall: caught={ov['tp']}/{pos} ({ov['tp']/pos:.1%}), "
        f"missed={ov['fn']}, false_alarms={ov['fp']}/{neg} ({ov['fp']/neg:.1%})"
    )
    print("\n| Language | Caught | Missed | False Alarms |")
    print("|---|---:|---:|---:|")
    for lang, st in result["per_language"].items():
        lpos = st["tp"] + st["fn"]
        lneg = st["fp"] + st["tn"]
        print(f"| {lang.title()} | {st['tp']}/{lpos} | {st['fn']} | {st['fp']}/{lneg} |")

    for lang, st in result["per_language"].items():
        if st["missed"]:
            print(f"\nMissed ({lang}):")
            for item in st["missed"]:
                print(f"  - {item['id']} [{item['category']}]: {item['text']}")
        if st["false_alarms"]:
            print(f"\nFalse alarms ({lang}):")
            for item in st["false_alarms"]:
                print(f"  - {item['id']} [{item['category']}] ({item['matched_rules']}): {item['text']}")

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nSaved JSON report to {args.out_json}")


if __name__ == "__main__":
    main()
