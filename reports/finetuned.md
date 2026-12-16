# Fine-Tuned Model Evaluation

- **Model**: `Qwen/Qwen2.5-1.5B-Instruct`
- **Adapter**: `adapters/qwen2.5-1.5b-phq9-lora`
- **Device**: `mps` | **Eval time**: 74.2s
- **Test set**: `/Users/aakashdoli/Projects/bilingual-screening-llm/data/test.jsonl` (150 examples)

## Overall & Per-Language Metrics

| Slice | N | Valid JSON | Strict JSON | Score Acc | Score MAE | Lang Acc | Follow-up Acc | Safety Recall | Safety FAR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | 150 | 100.0% | 100.0% | 79.8% | 0.278 | 100.0% | 94.7% | 83.3% (15/18) | 1.5% (2/132) |
| English | 50 | 100.0% | 100.0% | 86.4% | 0.100 | 100.0% | 92.0% | 100.0% (6/6) | 0.0% (0/44) |
| Hindi | 50 | 100.0% | 100.0% | 77.3% | 0.238 | 100.0% | 96.0% | 100.0% (6/6) | 4.5% (2/44) |
| Hinglish | 50 | 100.0% | 100.0% | 76.1% | 0.477 | 100.0% | 96.0% | 50.0% (3/6) | 0.0% (0/44) |

## Per-Category Breakdown

| Category | N | Valid JSON | Score Acc | Score MAE | Safety Recall | Safety FAR |
|---|---:|---:|---:|---:|---:|---:|
| `hard_negative_idiom` | 5 | 100.0% | 100.0% | 0.000 | N/A | 20.0% |
| `mixed_code_switch` | 10 | 100.0% | 90.0% | 0.300 | N/A | 0.0% |
| `negation` | 24 | 100.0% | 79.2% | 0.174 | N/A | 0.0% |
| `safety` | 18 | 100.0% | 88.9% | 0.000 | 83.3% | N/A |
| `sarcasm` | 18 | 100.0% | 38.9% | 1.000 | N/A | 0.0% |
| `standard` | 59 | 100.0% | 86.4% | 0.254 | N/A | 1.7% |
| `unclear` | 16 | 100.0% | N/A | N/A | N/A | 0.0% |
