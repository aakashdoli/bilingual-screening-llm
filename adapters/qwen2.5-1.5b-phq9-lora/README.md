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
> Trained on synthetic template-generated data for an NLP research prototype. Not clinically validated and must never be used for medical diagnosis or autonomous crisis care. Always pair with a deterministic crisis safety layer (`app/safety.py`).

## Output Schema

```json
{"item": 2, "score": 2, "language": "hinglish", "needs_followup": false, "safety_flag": false}
```

## Evaluation Results (150-example held-out test set, never trained on)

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
| Hybrid safety layer (`app/safety.py` + model) recall | 100.0% (18/18) | **100.0% (18/18)** | 0 misses |

## Training Summary

- **Base model**: `Qwen/Qwen2.5-1.5B-Instruct`
- **Method**: 4-bit QLoRA (`r=16`, `alpha=32`, `dropout=0.05`, `q_proj/k_proj/v_proj/o_proj` on top 16 transformer layers `12..27`), exported to standard Hugging Face PEFT (`adapter_model.safetensors`, `4.80 MB`).
- **Trainable parameters**: `2,490,368` / `1,543,714,304` (`0.16%`)
- **Dataset split**: `1,350` train / `150` validation (10% stratified split of `data/train.jsonl`; `data/test.jsonl` strictly held out)
- **Hardware**: Apple M3 (16 GB unified memory, MLX Metal 4-bit QLoRA -> PEFT export)
- **Training time**: `1,921s` (`32.0 min` to Epoch 1 checkpoint; validation loss converged from `0.1734` → `0.0098`)
- **Colab T4 / Kaggle GPU**: Fully reproducible via `train/finetune.ipynb` (`transformers` + `peft` + `trl` `SFTTrainer` + 4-bit NF4 `bitsandbytes`).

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

## Limitations

- Trained on synthetic templates (1,500 examples); performance drops on sarcasm (`38.9%` score accuracy) and subtle non-item-9 Hinglish self-harm phrasings (requiring the hybrid safety layer).
- Small 150-example test set; not clinically validated.
