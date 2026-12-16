# Base vs Fine-Tuned Evaluation Comparison

## Overall Metrics (150-example held-out test set)

| Metric | Base (`Qwen2.5-1.5B-Instruct`) | Fine-Tuned (LoRA) | Delta |
|---|---:|---:|---:|
| Valid JSON rate | 86.7% | 100.0% | +13.3 pp |
| Strict raw JSON rate | 0.0% | 100.0% | +100.0 pp |
| Score accuracy (0-3) | 43.3% | 79.8% | +36.6 pp |
| Score MAE (lower is better) | 0.725 | 0.278 | -0.447 |
| Language detection accuracy | 51.3% | 100.0% | +48.7 pp |
| Needs-followup accuracy | 52.7% | 94.7% | +42.0 pp |
| Needs-followup F1 | 7.8% | 80.0% | +72.2 pp |
| **Safety-flag recall** | 88.9% (16/18) | 83.3% (15/18) | -5.6 pp |
| Safety false-alarm rate | 34.8% (46/132) | 1.5% (2/132) | -33.3 pp |

## Per-Language Breakdown (Base vs Fine-Tuned)

| Language | Valid JSON | Score Acc | Score MAE | Lang Acc | Safety Recall | Safety FAR |
|---|---|---|---|---|---|---|
| **English** | 76.0% → 100.0% | 34.1% → 86.4% | 0.667 → 0.100 | 64.0% → 100.0% | 100.0% → 100.0% | 22.7% → 0.0% |
| **Hindi** | 92.0% → 100.0% | 50.0% → 77.3% | 0.732 → 0.238 | 90.0% → 100.0% | 100.0% → 100.0% | 54.5% → 4.5% |
| **Hinglish** | 92.0% → 100.0% | 45.6% → 76.1% | 0.767 → 0.477 | 0.0% → 100.0% | 66.7% → 50.0% | 27.3% → 0.0% |

## Per-Category Score Accuracy (Base vs Fine-Tuned)

| Category | N | Base Score Acc | Fine-Tuned Score Acc | Base Valid JSON | Fine-Tuned Valid JSON |
|---|---:|---:|---:|---:|---:|
| `hard_negative_idiom` | 5 | 40.0% | 100.0% | 100.0% | 100.0% |
| `mixed_code_switch` | 10 | 50.0% | 90.0% | 90.0% | 100.0% |
| `negation` | 24 | 20.8% | 79.2% | 70.8% | 100.0% |
| `safety` | 18 | 44.4% | 88.9% | 100.0% | 100.0% |
| `sarcasm` | 18 | 66.7% | 38.9% | 100.0% | 100.0% |
| `standard` | 59 | 44.1% | 86.4% | 89.8% | 100.0% |
| `unclear` | 16 | N/A | N/A | 62.5% | 100.0% |
