---
base_model: Qwen/Qwen2.5-1.5B-Instruct
library_name: peft
tags:
  - lora
  - qlora
  - mental-health-screening
  - phq-9
  - bilingual
  - hindi
  - hinglish
  - research-demo
language:
  - en
  - hi
license: apache-2.0
---

# qwen2.5-1.5b-phq9-lora

4-bit QLoRA PEFT adapter fine-tuned on `Qwen/Qwen2.5-1.5B-Instruct` to score bilingual (English, Hindi Devanagari, Hinglish) free-text PHQ-9 mental-health screening answers into structured JSON.

> **Disclaimer: Research Demo Only — NOT a Clinical Diagnosis Tool.**
> Trained on synthetic template-generated data for an NLP research prototype. Not clinically validated and must never be used for medical diagnosis or autonomous crisis care. Always pair with a deterministic crisis safety layer and human review.
>
> **Built with AI coding assistance. Design decisions, data review and testing by Aakash Doli.**

## Output Schema

```json
{"item": 2, "score": 2, "language": "hinglish", "needs_followup": false, "safety_flag": false}
```

## Usage

```python
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

base_id = "Qwen/Qwen2.5-1.5B-Instruct"
adapter_id = "aakashbobby/qwen2.5-1.5b-phq9-lora"

tokenizer = AutoTokenizer.from_pretrained(base_id)
model = AutoModelForCausalLM.from_pretrained(base_id, dtype="auto", device_map="auto")
model = PeftModel.from_pretrained(model, adapter_id)
```

## Known Weaknesses & Limitations

1. **Spoken Hindi/Hinglish safety recall is too low for autonomous use (computer-voice tests):**
   - On the first 26-sentence voice safety set (macOS computer voice `Lekha` + `openai/whisper-small`), the word list alone caught **1/14** and the full system caught **10/14** (2/12 false alarms).
   - On a second 26-sentence voice safety set (computer voice `Lekha`), switching Hindi/Hinglish ASR to `collabora/whisper-small-hindi` (CC-BY-4.0) improved word-list recall from **2/14 → 5/14** and full-system recall from **7/14 → 8/14** (1/12 false alarms), while still missing **6/14** risky utterances (including **3/4** on 6 separately drafted passive-ideation sentences).
2. **Computer voices, not real human speech:** All spoken evaluations used macOS computer voices (`Rishi` `en_IN`, `Lekha` `hi_IN`), not real people with regional accents, emotional speech, or background noise.
3. **`"कई दिन"` rare in training (`10` of `1,500` examples):** On standalone official PHQ-9 options across all 9 items × 4 options × 3 languages (`108` cases), the AI alone scored **`81/108`** (missing all `9/9` `"कई दिन"`, `8/9` `"आधे से अधिक दिन"`, and `9/9` `"kai din"`). Adding an exact whole-answer rule brought standalone official answers to **`108/108`**, while longer Hindi sentences containing `"कई दिन"` can still be scored `2` instead of `1` by the AI (fixing this properly requires better training data and retraining).
4. **Synthetic template training data:** All 1,500 training examples were template-generated; score accuracy drops on sarcasm (`38.9%`) and literal shortcuts like `"zero energy"`.
5. **Model-only Hinglish safety drop:** Fine-tuning cut false alarms (`34.8% → 1.5%`) but lowered model-only Hinglish safety recall to `50.0%` (`3/6`) on typed non-item-9 answers, making a deterministic hybrid safety layer and human reviewer essential.
6. **Hinglish has no validated clinical PHQ-9 version:** Hindi prompts use the verbatim published Hindi PHQ-9 from `phqscreeners.com`, whereas Romanized Hinglish wording is not clinically validated.
7. **Small test sets & no clinical validation:** Typed test set (150 examples), typed holdout (75 sentences: `38/39` caught, `5/36` FA overall; `8/9` caught, `1/6` FA on 15 separately drafted), and voice sets (30 + 26 + 26) are small research probes, not clinical validation.

## Typed Evaluation Results (`data/test.jsonl`, 150 Held-Out Typed Examples)

| Metric | Base (`Qwen2.5-1.5B-Instruct`) | Fine-Tuned (4-bit QLoRA) | Delta |
|---|---:|---:|---:|
| Valid JSON rate | 86.7% | **100.0%** | +13.3 pp |
| Strict raw JSON rate | 0.0% | **100.0%** | +100.0 pp |
| Score accuracy (0–3) | 43.3% | **79.8%** | +36.5 pp |
| Score MAE (lower is better) | 0.725 | **0.278** | -0.447 |
| Language accuracy | 51.3% (Hinglish 0.0%) | **100.0%** (Hinglish 100.0%) | +48.7 pp |
| Needs-followup accuracy | 52.7% | **94.7%** | +42.0 pp |
| Model-only safety recall | 88.9% (16/18) | 83.3% (15/18) | -5.6 pp |
| Safety false-alarm rate | 34.8% (46/132) | **1.5%** (2/132) | -33.3 pp |
| Hybrid safety layer (`app/safety.py` + model) recall (original 150-example typed set only) | 100.0% (18/18) | **100.0% (18/18)** | 0 misses |

- **Official exact PHQ-9 options (108 typed cases):** AI alone `81/108`, with fixed exact-match rule `108/108`.

## Training Summary

- **Base model:** `Qwen/Qwen2.5-1.5B-Instruct`
- **Method:** 4-bit QLoRA (`r=16`, `alpha=32`, `dropout=0.05`, `q_proj/k_proj/v_proj/o_proj` on layers `12..27`), exported to standard Hugging Face PEFT (`adapter_model.safetensors`, `4.80 MB`).
- **Trainable parameters:** `2,490,368` / `1,543,714,304` (`0.16%`)
- **Dataset split:** `1,350` train / `150` validation (10% stratified split of `data/train.jsonl`; `data/test.jsonl` strictly held out)
- **Hardware:** Apple M3 (16 GB unified memory, MLX Metal 4-bit QLoRA → PEFT export)
- **Training time:** `1,921s` (`32.0 min` to Epoch 1 checkpoint; validation loss `0.1734 → 0.0098`)
- **Repository:** [github.com/aakashdoli/bilingual-screening-llm](https://github.com/aakashdoli/bilingual-screening-llm)
