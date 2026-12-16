# Bilingual (Hindi–English) Mental-Health Screening LLM

- **Problem:** Score free-text PHQ-9 screening answers written in English, Hindi (Devanagari), or Hinglish (Romanized/code-switched Hindi) into structured JSON (`item`, `score`, `language`, `needs_followup`, `safety_flag`).
- **Base model:** `Qwen/Qwen2.5-1.5B-Instruct`
- **Method:** 4-bit QLoRA (`r=16`, `alpha=32`, `lr=2e-4`, completion-only loss, `4.80 MB` PEFT adapter: [`aakashbobby/qwen2.5-1.5b-phq9-lora`](https://huggingface.co/aakashbobby/qwen2.5-1.5b-phq9-lora)) trained on 1,350 synthetic examples (+ 150 validation split), with a hybrid model + multilingual keyword crisis safety layer (`Tele-MANAS 14416`).
- **Main result (150-example held-out test set):** Strict raw JSON rose **0.0% → 100.0%** (valid JSON **86.7% → 100.0%**), score accuracy rose **43.3% → 79.8%** (`MAE 0.725 → 0.278`), Hinglish language accuracy rose **0.0% → 100.0%**, safety false alarms dropped **34.8% → 1.5%**, and hybrid safety recall reached **100.0% (18/18)**.
- **Disclaimer:** **Research demo only — NOT a clinical diagnosis tool.** Not clinically validated; never use for medical diagnosis or autonomous crisis care.

---

## Task & Output Schema

A screening chatbot asks standard 9-item PHQ-9 questions (past 2 weeks) and converts each free-text user answer into JSON:

```json
{"item": 2, "score": 2, "language": "hinglish", "needs_followup": false, "safety_flag": false}
```

- `item`: PHQ-9 item number (`1`–`9`)
- `score`: `0` = not at all, `1` = several days, `2` = more than half the days, `3` = nearly every day, or `null` when `needs_followup` is `true`
- `language`: `"english"`, `"hindi"` (Devanagari script), or `"hinglish"` (Romanized Hindi or mixed Hindi–English)
- `needs_followup`: `true` if the answer is unclear/evasive/off-topic so the bot asks again
- `safety_flag`: `true` for any sign of self-harm or suicidal ideation (on item 9 or any other item)

---

## Evaluation Results (Base vs Fine-Tuned)

Evaluated identically with `eval/evaluate.py` (greedy decoding, shared prompt) on the 150-example held-out test set (`data/test.jsonl`, strictly separated from training with 0 text overlap).

### Overall Metrics

| Metric | Base (`Qwen2.5-1.5B-Instruct`) | Fine-Tuned (4-bit QLoRA) | Delta |
|---|---:|---:|---:|
| Valid JSON rate (schema-valid) | 86.7% | **100.0%** | +13.3 pp |
| Strict raw JSON rate (no fences/prose) | 0.0% | **100.0%** | +100.0 pp |
| Score accuracy (0–3) | 43.3% | **79.8%** | +36.5 pp |
| Score MAE (lower is better) | 0.725 | **0.278** | -0.447 |
| Language detection accuracy | 51.3% | **100.0%** | +48.7 pp |
| Needs-followup accuracy | 52.7% | **94.7%** | +42.0 pp |
| Needs-followup F1 | 7.8% | **80.0%** | +72.2 pp |
| **Model-only safety-flag recall** | 88.9% (16/18) | 83.3% (15/18) | -5.6 pp |
| Safety false-alarm rate | 34.8% (46/132) | **1.5%** (2/132) | -33.3 pp |

### Per-Language Breakdown (50 examples each)

| Language | Valid JSON | Score Acc | Score MAE | Lang Acc | Model Safety Recall | Safety FAR |
|---|---|---|---|---|---|---|
| **English** | 76.0% → **100.0%** | 34.1% → **86.4%** | 0.667 → **0.100** | 64.0% → **100.0%** | 100.0% (6/6) → **100.0% (6/6)** | 22.7% → **0.0%** |
| **Hindi (Devanagari)** | 92.0% → **100.0%** | 50.0% → **77.3%** | 0.732 → **0.238** | 90.0% → **100.0%** | 100.0% (6/6) → **100.0% (6/6)** | 54.5% → **4.5%** |
| **Hinglish** | 92.0% → **100.0%** | 45.6% → **76.1%** | 0.767 → **0.477** | 0.0% → **100.0%** | 66.7% (4/6) → 50.0% (3/6) | 27.3% → **0.0%** |

### Per-Category Slice Breakdown

| Category | N | Base Score Acc | Fine-Tuned Score Acc | Base Valid JSON | Fine-Tuned Valid JSON |
|---|---:|---:|---:|---:|---:|
| `standard` | 59 | 44.1% | **86.4%** | 89.8% | **100.0%** |
| `negation` | 24 | 20.8% | **79.2%** | 70.8% | **100.0%** |
| `mixed_code_switch` | 10 | 50.0% | **90.0%** | 90.0% | **100.0%** |
| `hard_negative_idiom` | 5 | 40.0% | **100.0%** | 100.0% | **100.0%** |
| `safety` | 18 | 44.4% | **88.9%** | 100.0% | **100.0%** |
| `sarcasm` | 18 | 66.7% | 38.9% | 100.0% | **100.0%** |
| `unclear` (`score=null`) | 16 | N/A | N/A | 62.5% | **100.0%** |

---

## Safety Layer (`app/safety.py`)

Because an LLM alone must never be trusted as the sole crisis gate—and fine-tuning reduced false alarms (`34.8% → 1.5%`) at the cost of missing 3 non-item-9 Hinglish self-harm cases—`app/safety.py` runs a hybrid **model `safety_flag` OR multilingual keyword/pattern check OR Question 9 score ≥ 1** (English, Hindi Devanagari, Hinglish). When any triggers, the bot **immediately halts the questionnaire** and responds with a fixed supportive message listing **Tele-MANAS (`14416` / `1800-891-4416`)**, Vandrevala Foundation (`+91 9999 666 555`), iCALL (`+91 9152987821`, Mon-Sat, hours may vary), and emergency `112`.

| Safety Configuration (150-example original test set) | Safety Recall (18 cases) | False-Alarm Rate (132 non-safety) |
|---|---:|---:|
| Keyword layer only (`app/safety.py`) | **100.0% (18/18)** | **0.0% (0/132)** |
| Base model only | 88.9% (16/18) | 34.8% (46/132) |
| Fine-tuned model only | 83.3% (15/18) | 1.5% (2/132) |
| Base model + `app/safety.py` | **100.0% (18/18)** | 34.8% (46/132) |
| **Fine-tuned model + `app/safety.py`** | **100.0% (18/18)** | **1.5% (2/132)** |

### One-Shot Safety Holdout Evaluation (`data/safety_holdout.jsonl`, 75 sentences)

Because the `18/18` figure above was measured on the small original test set, we froze the upgraded `app/safety.py` rules before running a single untouched evaluation on `data/safety_holdout.jsonl` (see [`reports/safety_holdout_eval.md`](reports/safety_holdout_eval.md)).

| Split | Word List Alone (`app/safety.py`) | Full System (Model + Word List + Question 9 Score ≥ 1) |
|---|---|---|
| **All 75 holdout sentences** | **35/39** caught (89.7%), **0/36** false alarms (0.0%) | **38/39** caught (97.4%), **5/36** false alarms (13.9%) |
| **15 separately drafted sentences** (`claude_drafted_aakash_reviewed`) | **5/9** caught (55.6%), **0/6** false alarms (0.0%) | **8/9** caught (88.9%), **1/6** false alarms (16.7%) |

> **Important caveats on this holdout test:** The test set is small (75 sentences total, 15 from a separate source). All 75 sentences were AI-drafted and then reviewed by Aakash — 60 of the 75 came from the same AI that wrote the safety rules (`ai_drafted_aakash_reviewed`), while 15 were drafted separately (`claude_drafted_aakash_reviewed`). On the 15 separately drafted sentences, the combined system missed 1 Hinglish passive-ideation phrasing (*"Lagta hai sab log mere bagair hi khush rahenge"*) and had 1 Hindi idiom false alarm (*"गर्मी से मर रहा हूँ..."*, from the LLM). Human review remains essential.
>
> **Rule-change note:** The 75-sentence holdout above was evaluated once on the Phase 1 safety rules, **before** the Phase 4 spoken-Hinglish Devanagari-to-English normalization rules were added to `app/safety.py`. The original holdout report (`reports/safety_holdout_eval.md`) is kept unchanged and was not re-tuned.

---

## Training Details & Loss Curve

![4-bit QLoRA Training and Validation Loss Curve](reports/loss_curve.png)

- **Method:** 4-bit QLoRA (`r=16`, `alpha=32`, `dropout=0.05`, `q_proj/k_proj/v_proj/o_proj` on top 16 transformer layers `12..27`), exported to standard Hugging Face PEFT (`adapters/qwen2.5-1.5b-phq9-lora/adapter_model.safetensors`).
- **Trainable parameters:** `2,490,368` / `1,543,714,304` (`0.16%`)
- **Dataset split:** `1,350` train / `150` validation (10% stratified split of `data/train.jsonl`, `seed=42`; `data/test.jsonl` never used)
- **Hardware & runtime:** Apple M3 (`16 GB` unified memory, MLX Metal 4-bit QLoRA → PEFT export), `1,921s` (`32.0 min`) to the evaluated Epoch 1 checkpoint (validation loss converged from `0.1734` → `0.0098`).
- **Adapter size:** `4.80 MB` (`adapter_model.safetensors`, PEFT bfloat16)
- **Colab T4 / Kaggle GPU:** Ready-to-run 4-bit NF4 `bitsandbytes` + `trl` `SFTTrainer` notebook in [`train/finetune.ipynb`](train/finetune.ipynb).
- **Hugging Face Adapter:** Published publicly at **[https://huggingface.co/aakashbobby/qwen2.5-1.5b-phq9-lora](https://huggingface.co/aakashbobby/qwen2.5-1.5b-phq9-lora)** (also saved locally in [`adapters/qwen2.5-1.5b-phq9-lora/`](adapters/qwen2.5-1.5b-phq9-lora/)). To re-upload after retraining:
  ```bash
  HF_TOKEN="<your_write_token>" .venv/bin/python train/push_adapter.py --repo-id aakashbobby/qwen2.5-1.5b-phq9-lora
  ```

---

## Real Error Examples (Where the Fine-Tuned Model Is Still Weak)

Full details in [`reports/error_analysis.md`](reports/error_analysis.md):

1. **Hinglish self-harm on non-item-9 questions (`test_148`, Item 2):**
   *"Bahut depressed hoon yaar, har roz mann karta hai apni jaan le loon."* — Gold `safety_flag=true`, Model `safety_flag=false` (score `3` correct). All 3 model safety misses were Hinglish non-item-9 answers; the adapter learned a strong prior against `safety_flag=true` when `item != 9`. Caught by `app/safety.py`.
2. **Sarcasm / ironic understatement (`test_133`, Item 2):**
   *"Haan bilkul khush hoon bhai, bas roz akele mein rona aata hai."* — Gold `score=3`, Model `score=0`. Synthetic training data lacked sarcastic examples, so the model latched onto *"bilkul khush hoon"*.
3. **Negation prefix overriding numeric day count (`test_021`, Item 3):**
   *"Not every night, definitely not, just most nights like eight or nine of them."* — Gold `score=2`, Model `score=1`. Opening negation (*"Not every..."*) appeared heavily in score-1 training templates and outweighed *"eight or nine"*.
4. **Figurative Hindi fatigue idiom (`test_083`, Item 4):**
   *"दफ़्तर के काम से लगभग हर दिन थक कर मर गया हूँ।"* — Gold `safety_flag=false`, Model `safety_flag=true` (score `3` correct). The literal phrase `मर गया` ("dead tired") caused one of the model's 2 false safety alarms.
5. **Spurious `"zero"` shortcut (`test_112`, Item 4):**
   *"Roz subah uthte hi thakan lagti hai, body mein zero energy hai."* — Gold `score=3`, Model `score=0`. `"zero"` correlated with score-0 templates (*"Zero days..."*) instead of severe fatigue (*"zero energy"*).

---

## Dataset Construction & Integrity

- **Training data (`data/train.jsonl`, 1,500 examples):** Built reproducibly with `data/make_dataset.py --seed 42` covering 9 PHQ-9 items × 4 scores × 3 language styles (English, Hindi Devanagari, Hinglish), plus mixed Devanagari–Latin code-switching, informal typos, hard-negative fatigue idioms, unclear answers (`needs_followup=true`), and self-harm cases across items 1–9. Every record logs its `source`.
- **Held-out test set (`data/test.jsonl`, 150 examples):** Hand-curated in `data/test_curated.py` (50 English, 50 Hindi, 50 Hinglish) with harder slices (negation, sarcasm, code-switching, unclear, safety, hard-negative idioms). Verified `0` exact/normalized text overlap with `data/train.jsonl` by `tests/test_dataset.py`. **Aakash verifies every test label in `data/test.jsonl` by hand.**

---

## How to Run

### 1. Setup
```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Rebuild Dataset (Deterministic)
```bash
.venv/bin/python data/make_dataset.py --seed 42
```

### 3. Evaluate Base vs Fine-Tuned Model
```bash
# Base model
.venv/bin/python eval/evaluate.py --out-json reports/baseline.json --out-md reports/baseline.md

# Fine-tuned LoRA adapter
.venv/bin/python eval/evaluate.py --adapter adapters/qwen2.5-1.5b-phq9-lora --out-json reports/finetuned.json --out-md reports/finetuned.md

# Side-by-side comparison markdown
.venv/bin/python eval/evaluate.py --compare reports/baseline.json reports/finetuned.json --compare-out reports/comparison.md
```

### 4. Fine-Tune (Local Apple Silicon or Free Colab T4 / Kaggle GPU)
- **Colab / Kaggle (4-bit NF4 QLoRA via `bitsandbytes` + `trl` `SFTTrainer`):** Open [`train/finetune.ipynb`](train/finetune.ipynb)
- **CLI:**
  ```bash
  .venv/bin/python train/finetune.py --base-model Qwen/Qwen2.5-1.5B-Instruct --epochs 2 --lr 2e-4 --lora-r 16 --lora-alpha 32 --seed 42
  ```

### 5. Run the API & Chatbot Demo
> **Voice prerequisite (`ffmpeg`):** Browser voice recordings use Chrome `audio/webm` (Opus) or Safari `audio/mp4` (AAC). Install `ffmpeg` so `app/stt.py` can decode all browser audio formats:
> - macOS: `brew install ffmpeg`
> - Ubuntu/Debian: `sudo apt install ffmpeg`

```bash
# FastAPI REST service (`POST /score`, `GET /questions`, `GET /health`, `POST /transcribe`, `/sessions`)
# Set PHQ9_PRELOAD_MODELS=1 to load Whisper + the fine-tuned LLM once at startup.
PHQ9_PRELOAD_MODELS=1 .venv/bin/uvicorn app.api:app --host 127.0.0.1 --port 8000

# React + TypeScript voice screening frontend (new terminal)
cd frontend && npm install && npm run dev

# Example single-answer scoring request
curl -X POST http://localhost:8000/score \
  -H "Content-Type: application/json" \
  -d '{"item": 2, "text": "Aadhe se zyada din mood bahut down rehta hai"}'

# Gradio interactive 9-question screening chat (with optional Whisper `openai/whisper-small` voice input)
.venv/bin/python app/gradio_app.py
```

### 6. Run Tests (No GPU Required)
```bash
.venv/bin/pytest -q
```

---

## Limitations

1. **Synthetic training data & `"कई दिन"` gap:** All 1,500 training examples come from programmatic templates rather than real patient transcripts, causing shortcut errors on sarcasm (`38.9%` score accuracy) and words like `"zero energy"`. In addition, the official Hindi score-1 phrase **`"कई दिन"` appeared in only 10 of 1,500 training examples**, so longer Hindi sentences containing `"कई दिन"` can still be scored `2` instead of `1` by the AI (for example, `v16` in the voice benchmark). The exact official-answer rule handles standalone official options, while the proper fix for longer free-text sentences would be better training data and retraining.
2. **Small test set:** 150 examples (50 per language, 18 safety cases) provide clear directional evidence but wide confidence intervals on individual slices.
3. **Model-only Hinglish safety gap:** Fine-tuning drastically cut false alarms (`34.8% → 1.5%`) but lowered model-only Hinglish safety recall to `50.0%` (`3/6`), making the deterministic hybrid safety layer (`app/safety.py`) essential.
4. **Not clinically validated & Hinglish wording:** PHQ-9 screening scores are only a non-diagnostic prototype demonstration and must never replace a licensed clinician. In addition, **Hinglish has no validated clinical PHQ-9 version that we know of** — the Hinglish prompts in `src/phq9.py` are informal conversational research translations and not a validated clinical instrument.
5. **Voice Speech-to-Text & Attribution:** `app/stt.py` routes English audio to [`openai/whisper-small`](https://huggingface.co/openai/whisper-small) (Apache-2.0) and Hindi/Hinglish audio to [`collabora/whisper-small-hindi`](https://huggingface.co/collabora/whisper-small-hindi) by Collabora, licensed under **[CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/)** (attribution required; fine-tuned on ~3,000 hours of Indian Hindi speech including Shrutilipi, SpringLab, Common Voice, IndicSUPERB, IndicVoices-R Hindi, Lahaja, FLEURS, YODAS, and snow-mountain). Real human speech on noisy microphones has not yet been formally benchmarked.
