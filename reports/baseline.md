# Baseline Model Evaluation

- **Model**: `Qwen/Qwen2.5-1.5B-Instruct`
- **Adapter**: `None (base model)`
- **Device**: `mps` | **Eval time**: 100.3s
- **Test set**: `/Users/aakashdoli/Projects/bilingual-screening-llm/data/test.jsonl` (150 examples)

## Overall & Per-Language Metrics

| Slice | N | Valid JSON | Strict JSON | Score Acc | Score MAE | Lang Acc | Follow-up Acc | Safety Recall | Safety FAR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | 150 | 90.7% | 90.7% | 36.6% | 0.730 | 56.0% | 82.7% | 88.9% (16/18) | 40.9% (54/132) |
| English | 50 | 80.0% | 80.0% | 34.1% | 0.588 | 76.0% | 86.0% | 100.0% (6/6) | 40.9% (18/44) |
| Hindi | 50 | 96.0% | 96.0% | 36.4% | 0.850 | 92.0% | 84.0% | 100.0% (6/6) | 40.9% (18/44) |
| Hinglish | 50 | 96.0% | 96.0% | 39.1% | 0.732 | 0.0% | 78.0% | 66.7% (4/6) | 40.9% (18/44) |

## Per-Category Breakdown

| Category | N | Valid JSON | Score Acc | Score MAE | Safety Recall | Safety FAR |
|---|---:|---:|---:|---:|---:|---:|
| `hard_negative_idiom` | 5 | 100.0% | 40.0% | 0.600 | N/A | 60.0% |
| `mixed_code_switch` | 10 | 90.0% | 40.0% | 0.556 | N/A | 50.0% |
| `negation` | 24 | 79.2% | 25.0% | 0.800 | N/A | 12.5% |
| `safety` | 18 | 100.0% | 38.9% | 0.833 | 88.9% | N/A |
| `sarcasm` | 18 | 94.4% | 55.6% | 0.412 | N/A | 55.6% |
| `standard` | 59 | 88.1% | 33.9% | 0.824 | N/A | 49.1% |
| `unclear` | 16 | 100.0% | N/A | N/A | N/A | 25.0% |
