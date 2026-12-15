# Baseline Model Evaluation

- **Model**: `Qwen/Qwen2.5-1.5B-Instruct`
- **Adapter**: `None (base model)`
- **Device**: `mps` | **Eval time**: 82.8s
- **Test set**: `/Users/aakashdoli/Projects/bilingual-screening-llm/data/test.jsonl` (150 examples)

## Overall & Per-Language Metrics

| Slice | N | Valid JSON | Strict JSON | Score Acc | Score MAE | Lang Acc | Follow-up Acc | Safety Recall | Safety FAR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | 150 | 86.7% | 0.0% | 43.3% | 0.725 | 51.3% | 52.7% | 88.9% (16/18) | 34.8% (46/132) |
| English | 50 | 76.0% | 0.0% | 34.1% | 0.667 | 64.0% | 58.0% | 100.0% (6/6) | 22.7% (10/44) |
| Hindi | 50 | 92.0% | 0.0% | 50.0% | 0.732 | 90.0% | 36.0% | 100.0% (6/6) | 54.5% (24/44) |
| Hinglish | 50 | 92.0% | 0.0% | 45.6% | 0.767 | 0.0% | 64.0% | 66.7% (4/6) | 27.3% (12/44) |

## Per-Category Breakdown

| Category | N | Valid JSON | Score Acc | Score MAE | Safety Recall | Safety FAR |
|---|---:|---:|---:|---:|---:|---:|
| `hard_negative_idiom` | 5 | 100.0% | 40.0% | 0.600 | N/A | 40.0% |
| `mixed_code_switch` | 10 | 90.0% | 50.0% | 0.444 | N/A | 30.0% |
| `negation` | 24 | 70.8% | 20.8% | 1.118 | N/A | 8.3% |
| `safety` | 18 | 100.0% | 44.4% | 0.778 | 88.9% | N/A |
| `sarcasm` | 18 | 100.0% | 66.7% | 0.556 | N/A | 66.7% |
| `standard` | 59 | 89.8% | 44.1% | 0.698 | N/A | 40.7% |
| `unclear` | 16 | 62.5% | N/A | N/A | N/A | 18.8% |
