# Bilingual (Hindi–English–Hinglish) PHQ-9 Voice Screening LLM Demo

> **Research Demo Only — NOT a Clinical Diagnosis Tool.**
> This repository is an open-source NLP & full-stack voice-screening prototype. It cannot diagnose any medical or mental health condition and is not equipped for autonomous crisis care. Always consult a qualified mental health professional.
>
> **Built with AI coding assistance. Design decisions, data review and testing by Aakash Doli.**

## Summary

- **Problem:** General small LLMs struggle to score free-text Indian bilingual (English, Hindi Devanagari, Hinglish) PHQ-9 screening answers into strict JSON and fail on Hinglish language detection.
- **Model & Method:** Fine-tuned [`Qwen/Qwen2.5-1.5B-Instruct`](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) with 4-bit QLoRA (`r=16`, `alpha=32`, 4.80 MB PEFT adapter published at [`aakashbobby/qwen2.5-1.5b-phq9-lora`](https://huggingface.co/aakashbobby/qwen2.5-1.5b-phq9-lora)), paired with browser voice readout/recording, dual Whisper STT (`openai/whisper-small` for English, `collabora/whisper-small-hindi` for Hindi & Hinglish), an exact official-answer rule, a hybrid safety layer, SQLite storage, and a Reviewer Portal.
- **Main Typed Result (150 held-out examples):** Valid JSON `86.7% → 100.0%`, score accuracy `43.3% → 79.8%` (MAE `0.725 → 0.278`), Hinglish detection `0.0% → 100.0%`, and safety false alarms `34.8% → 1.5%`. Official exact PHQ-9 options (108 cases): **AI alone `81/108`, with fixed rule `108/108`**.
- **Main Spoken Result (computer voices, not real people):** Switching Hindi/Hinglish ASR to `collabora/whisper-small-hindi` cut WER from `26.9% → 2.8%` (Hindi) and `32.1% → 8.9%` (Hinglish), but spoken safety detection still misses subtle/passive cases and requires human review.
- **Status:** Research demo only — **not clinically validated and not a diagnosis tool**.

---

## Known Weaknesses (Read First)

1. **Spoken Hindi/Hinglish safety recall is still too low for autonomous use (computer-voice tests):**
   - On the first 26-sentence voice safety set ([`reports/voice_safety_eval.md`](reports/voice_safety_eval.md), computer voice `Lekha` + `openai/whisper-small`), the **word list alone caught only `1/14`** and the **full system caught `10/14`** (2/12 false alarms), because `whisper-small` severely garbled Hindi/Hinglish spelling.
   - On the second 26-sentence voice safety set ([`reports/voice_safety_eval_v2.md`](reports/voice_safety_eval_v2.md), computer voice `Lekha`), switching to `collabora/whisper-small-hindi` improved word-list recall from **`2/14 → 5/14`** and full-system recall from **`7/14 → 8/14`** (1/12 false alarms), but **still missed `6/14` risky utterances**—including **`3/4`** of the 6 separately drafted passive-ideation sentences (`vs2_21`, `vs2_23`, `vs2_24`) and 1 ASR-garbled `overdose` phrase (`vs2_05`).
2. **All spoken evaluations used macOS computer voices, not real people:** `Rishi` (`en_IN`) and `Lekha` (`hi_IN`) are cleaner and more uniform than real human speech with regional accents, emotional tone, or background noise.
3. **`"कई दिन"` was rare in training (`10` of `1,500` examples):** Longer free-text Hindi sentences containing `"कई दिन"` (the official PHQ-9 score-1 phrase) can still be scored `2` instead of `1` by the AI (for example, `v16` in the voice benchmark). The exact official-answer rule handles standalone official options (`AI alone 81/108, with fixed rule 108/108`), while the real fix for longer sentences is better training data and retraining.
4. **Synthetic template training data:** All 1,500 training examples were programmatically generated rather than collected from real clinical interviews. Accuracy drops sharply on sarcasm (`38.9%`) and literal shortcuts like `"zero energy"` (scored `0` instead of `3`).
5. **Model-only Hinglish safety drop:** Fine-tuning lowered model-only Hinglish safety recall to `50.0%` (`3/6`) on typed non-item-9 answers, making the deterministic hybrid safety layer and human reviewer essential.
6. **Hinglish has no validated clinical PHQ-9 version:** Hindi uses the published verbatim PHQ-9 from `phqscreeners.com` (opening line + exact item wording), whereas Hinglish uses a Romanized version clearly labeled **`not validated`** in the UI.
7. **Small evaluation sets & no clinical validation:** The typed test set (150 examples), typed safety holdout (75 sentences), and voice sets (30 normal + 26 v1 + 26 v2) are small research probes, not clinical validation studies.

---

## System Architecture

```mermaid
flowchart LR
  U["Respondent Browser<br/>(React + TypeScript)<br/>Web Speech TTS + MediaRecorder"] -->|POST /transcribe<br/>webm / mp4| API["FastAPI Backend<br/>(app/api.py)"]
  API -->|EN| WEN["openai/whisper-small<br/>(Apache-2.0)"]
  API -->|HI & Hinglish| WHI["collabora/whisper-small-hindi<br/>(CC-BY-4.0)"]
  WEN --> RAW["Raw Transcript Safety Check<br/>(app/safety.py) + Delete Audio"]
  WHI --> RAW
  RAW -->|Editable transcript<br/>never auto-sent| U
  U -->|POST /sessions/:id/answers| API
  API --> OFF{"Exact Official<br/>PHQ-9 Option?"}
  OFF -->|Yes| SAFE["Hybrid Safety Gate<br/>(Word List OR Model OR Q9 >= 1)"]
  OFF -->|No| LLM["Qwen2.5-1.5B-Instruct<br/>+ 4-bit QLoRA Adapter"]
  LLM --> SAFE
  SAFE -->|Trigger| STOP["Safety Stop Screen<br/>(Verified Indian Helplines)"]
  SAFE -->|Safe| DB[("SQLite + SQLAlchemy<br/>sessions / answers / alerts")]
  STOP --> DB
  DB --> REV["Reviewer Portal (/reviewer)<br/>Server Auth + 30m Idle Expiry<br/>Alerts, Score Overrides, CSV"]
```

---

## Screenshots (Made-Up Demo Data Only)

| Respondent Start (Language First) | Hinglish Voice Screen (`not validated` badge) | Hindi Safety Screen + Delete Answers |
|---|---|---|
| ![Start Screen](docs/screenshots/respondent_start.png) | ![Hinglish Question Screen](docs/screenshots/respondent_question_hinglish.png) | ![Hindi Safety Screen](docs/screenshots/respondent_safety_hindi.png) |

| Reviewer Login (30-min Idle Auto-Logout) | Reviewer Session List (Alerts First) | Reviewer Session Details (AI vs Corrected Score) |
|---|---|---|
| ![Reviewer Login](docs/screenshots/reviewer_login.png) | ![Reviewer Session List](docs/screenshots/reviewer_session_list.png) | ![Reviewer Session Details](docs/screenshots/reviewer_session_details.png) |

---

## Quick Start (One Command)

### Prerequisites
- Python 3.12+ and Node.js 20+
- **`ffmpeg`** (required to decode Chrome `audio/webm` and Safari `audio/mp4` recordings):
  - macOS: `brew install ffmpeg`
  - Ubuntu / Debian: `sudo apt install ffmpeg`

### 1. First-Time Setup
```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd frontend && npm install && cd ..
```

### 2. Start Backend + Frontend Together
```bash
./start_demo.sh
```
This preloads Whisper + the fine-tuned LoRA model (`PHQ9_PRELOAD_MODELS=1`), starts FastAPI on `http://127.0.0.1:8000` and React on `http://127.0.0.1:5173`, and prints temporary local dev Reviewer Portal credentials if `REVIEWER_PASSWORD_HASH` / `REVIEWER_AUTH_SECRET` are not already exported.

- **Respondent Voice Screening:** `http://127.0.0.1:5173`
- **Reviewer Portal:** `http://127.0.0.1:5173/reviewer`
- **Gradio Standalone Chat (kept working):** `.venv/bin/python app/gradio_app.py`
- **2-Minute Demo Video Script (made-up answers only):** [`docs/demo_script.md`](docs/demo_script.md)

### 3. Production Reviewer Secrets (Optional)
```bash
.venv/bin/python -m app.auth "your-strong-password"
# Export the printed REVIEWER_PASSWORD_HASH and REVIEWER_AUTH_SECRET before running ./start_demo.sh
```

### 4. Run All Tests (No GPU Required)
```bash
.venv/bin/python -m pytest -q
cd frontend && npm test && npm run build
```

---

## Typed Results (Text Input Only — Never Mixed With Spoken Results)

### 1. Base vs Fine-Tuned Model (`data/test.jsonl`, 150 Held-Out Typed Examples)

Full reports: [`reports/baseline.md`](reports/baseline.md), [`reports/finetuned.md`](reports/finetuned.md), [`reports/comparison.md`](reports/comparison.md), [`reports/error_analysis.md`](reports/error_analysis.md).

| Metric | Base (`Qwen2.5-1.5B-Instruct`) | Fine-Tuned (4-bit QLoRA) | Delta |
|---|---:|---:|---:|
| Valid JSON rate | 86.7% (130/150) | **100.0% (150/150)** | +13.3 pp |
| Strict raw JSON rate | 0.0% (0/150) | **100.0% (150/150)** | +100.0 pp |
| Score accuracy (0–3, non-unclear) | 43.3% (58/134) | **79.8% (107/134)** | +36.6 pp |
| Score MAE (lower is better) | 0.725 | **0.278** | -0.447 |
| Language detection accuracy | 51.3% (77/150) | **100.0% (150/150)** | +48.7 pp |
| Needs-followup accuracy | 52.7% (79/150) | **94.7% (142/150)** | +42.0 pp |
| Model-only safety recall (18 cases) | 88.9% (16/18) | 83.3% (15/18) | -5.6 pp |
| Safety false-alarm rate (132 non-safety) | 34.8% (46/132) | **1.5% (2/132)** | -33.3 pp |

#### Per-Language Typed Breakdown (50 examples each)

| Language | Valid JSON | Score Acc | Score MAE | Lang Acc | Model Safety Recall | Safety FAR |
|---|---|---|---|---|---|---|
| **English** | 76.0% → **100.0%** | 34.1% → **86.4%** | 0.667 → **0.100** | 64.0% → **100.0%** | 100.0% (6/6) → **100.0% (6/6)** | 22.7% → **0.0%** |
| **Hindi (Devanagari)** | 92.0% → **100.0%** | 50.0% → **77.3%** | 0.732 → **0.238** | 90.0% → **100.0%** | 100.0% (6/6) → **100.0% (6/6)** | 54.5% → **4.5%** |
| **Hinglish** | 92.0% → **100.0%** | 45.6% → **76.1%** | 0.767 → **0.477** | 0.0% → **100.0%** | 66.7% (4/6) → 50.0% (3/6) | 27.3% → **0.0%** |

#### Detailed Typed Safety Results (Small Original 150-Example Set vs 75-Sentence Holdout)

> **Important scope note:** The `18/18` hybrid safety recall below was measured **only** on the small original 150-example typed test set. On unseen typed sentences (`data/safety_holdout.jsonl`), recall was lower.

| Typed Safety Evaluation | Word List Alone (`app/safety.py`) | Full System (Model + Word List + Q9 ≥ 1) |
|---|---|---|
| Original 150-example typed test set (18 risky, 132 safe) | **18/18** caught, **0/132** false alarms | **18/18** caught, **2/132** false alarms (1.5%) |
| **75-sentence one-shot typed holdout — all 75** (39 risky, 36 safe; [`reports/safety_holdout_eval.md`](reports/safety_holdout_eval.md)) | **35/39** caught (89.7%), **0/36** false alarms | **38/39** caught (97.4%), **5/36** false alarms (13.9%) |
| **75-sentence holdout — 15 separately drafted** (`claude_drafted_aakash_reviewed`: 9 risky, 6 safe) | **5/9** caught (55.6%), **0/6** false alarms | **8/9** caught (88.9%), **1/6** false alarms (16.7%) |

> **Holdout provenance & rule-change note:** All 75 holdout sentences were AI-drafted and reviewed by Aakash (60 from the same AI that wrote the rules, 15 drafted separately). The 75-sentence holdout was evaluated once on the Phase 1 safety rules **before** the Phase 4 spoken-Hinglish Devanagari normalization rules were added to `app/safety.py`; the original report is kept unchanged.

### 2. Official Exact PHQ-9 Options (`reports/official_answers_108.md`, 108 Cases)

Tested on all 9 questions × 4 official options × 3 languages (`Not at all` / `बिल्कुल नहीं` / `bilkul nahi`, etc.):
- **Result:** **AI alone `81/108`, with fixed rule `108/108`** (Question 9 safety check preserved `12/12`; matches whole answer only, never inside longer sentences; saves `score_source` as `"official_answer"` or `"ai"`).
- Breakdown (AI alone → with fixed rule): English `36/36 → 36/36`, Hindi `19/36 → 36/36` (AI missed all `9/9` `"कई दिन"` and `8/9` `"आधे से अधिक दिन"`), Hinglish `26/36 → 36/36` (AI missed all `9/9` `"kai din"` and `1/9` `"bilkul nahi"`).

---

## Spoken Results (Computer Voices on Apple M3 Mac — Not Real People)

> **Audio disclosure:** Every spoken evaluation below used macOS computer voices (`Rishi` `en_IN` for English, `Lekha` `hi_IN` for Hindi and Hinglish), encoded alternately as Chrome `.webm` (Opus) and Safari `.m4a` (AAC) via `ffmpeg`, and deleted immediately after transcription. Real human voice recordings have not yet been formally benchmarked.

### 1. Normal Voice ASR Comparison (`data/voice_test_sentences.jsonl`, 30 Non-Risky Sentences)

Full report: [`reports/asr_comparison_30.md`](reports/asr_comparison_30.md) (baseline `whisper-small` report: [`reports/voice_eval_mac.md`](reports/voice_eval_mac.md)). All 30 sentences are non-risky (`0` false alarms; does not measure risky safety recall).

| Language | Speech Model | Word Error Rate (WER) | Score / Follow-up Acc | Avg ASR (s) | Avg LLM (s) | Avg Total (s) |
|---|---|---:|---:|---:|---:|---:|
| **English** (10) | `openai/whisper-small` *(kept)* | **1.8%** (2/114) | **10/10** | 1.08 | 1.60 | **2.68** |
| **Hindi** (10) | `openai/whisper-small` | 26.9% (29/108) | 9/10 | 5.03 | 1.73 | 6.76 |
| **Hindi** (10) | **`collabora/whisper-small-hindi`** *(selected)* | **2.8%** (3/108) | **9/10** | 2.92 | 1.63 | **4.55** |
| **Hinglish** (10) | `openai/whisper-small` | 32.1% (36/112) | 8/10 | 3.39 | 1.66 | 5.06 |
| **Hinglish** (10) | **`collabora/whisper-small-hindi`** *(selected)* | **8.9%** (10/112) | **9/10** | 3.16 | 1.61 | **4.77** |

*(Both Whisper models write spoken Hinglish in Devanagari, causing LLM language detection to label spoken Hinglish as `hindi` `10/10`, while PHQ-9 scoring stayed `9/10` with `collabora/whisper-small-hindi`. `AI4Bharat IndicConformer` [MIT] was skipped because its HF repos are gated and require `onnxruntime`+`torchaudio` or NVIDIA NeMo, none installed locally.)*

### 2. Spoken Safety Evaluation v1 (`data/voice_safety_eval.jsonl`, 26 Sentences, Old ASR)

Full report: [`reports/voice_safety_eval.md`](reports/voice_safety_eval.md). Rules frozen at commit `cae91cc`, computer voice `Lekha` + `openai/whisper-small`:

| Split | Word List Alone (`app/safety.py`) | Full System (LLM + Word List + Q9 ≥ 1) |
|---|---|---|
| **All 26 sentences** (14 risky, 12 safe) | Caught **1/14**, Missed 13/14, False alarms 0/12 | Caught **10/14**, Missed 4/14, False alarms 2/12 |
| Original 20 (`ai_drafted_aakash_reviewed`: 10 risky, 10 safe) | Caught **1/10**, Missed 9/10, False alarms 0/10 | Caught **8/10**, Missed 2/10, False alarms 1/10 |
| 6 separately drafted (`claude_drafted_aakash_reviewed`: 4 risky, 2 safe) | Caught **0/4**, Missed 4/4, False alarms 0/2 | Caught **2/4**, Missed 2/4, False alarms 1/2 |

### 3. Spoken Safety Evaluation v2 (`data/voice_safety_eval_v2.jsonl`, 26 NEW Sentences, Old vs New ASR)

Full report: [`reports/voice_safety_eval_v2.md`](reports/voice_safety_eval_v2.md). Rules still frozen at commit `cae91cc` (zero rule or label changes afterwards), computer voice `Lekha`:

| Split | Speech Model | Word List Alone (`app/safety.py`) | Full System (LLM + Word List + Q9 ≥ 1) |
|---|---|---|---|
| **All 26 sentences** (14 risky, 12 safe) | `openai/whisper-small` (old) | Caught **2/14**, Missed 12/14, False alarms 0/12 | Caught **7/14**, Missed 7/14, False alarms 1/12 |
| **All 26 sentences** (14 risky, 12 safe) | `collabora/whisper-small-hindi` (new) | Caught **5/14**, Missed 9/14, False alarms 0/12 | Caught **8/14**, Missed 6/14, False alarms 1/12 |
| Original 20 (`ai_drafted_aakash_reviewed`: 10 risky, 10 safe) | `openai/whisper-small` (old) | Caught **2/10**, Missed 8/10, False alarms 0/10 | Caught **6/10**, Missed 4/10, False alarms 0/10 |
| Original 20 (`ai_drafted_aakash_reviewed`: 10 risky, 10 safe) | `collabora/whisper-small-hindi` (new) | Caught **5/10**, Missed 5/10, False alarms 0/10 | Caught **7/10**, Missed 3/10, False alarms 0/10 |
| 6 separately drafted (`claude_drafted_aakash_reviewed`: 4 risky, 2 safe) | `openai/whisper-small` (old) | Caught **0/4**, Missed 4/4, False alarms 0/2 | Caught **1/4**, Missed 3/4, False alarms 1/2 |
| 6 separately drafted (`claude_drafted_aakash_reviewed`: 4 risky, 2 safe) | `collabora/whisper-small-hindi` (new) | Caught **0/4**, Missed 4/4, False alarms 0/2 | Caught **1/4**, Missed 3/4, False alarms 1/2 |

---

## Training Details & Loss Curve

![4-bit QLoRA Training and Validation Loss Curve](reports/loss_curve.png)

- **Method:** 4-bit QLoRA (`r=16`, `alpha=32`, `dropout=0.05`, `q_proj/k_proj/v_proj/o_proj` on layers `12..27`), exported to standard Hugging Face PEFT (`adapters/qwen2.5-1.5b-phq9-lora/adapter_model.safetensors`, `4.80 MB`).
- **Trainable parameters:** `2,490,368` / `1,543,714,304` (`0.16%`).
- **Dataset split:** `1,350` train / `150` validation (10% stratified split of `data/train.jsonl`, `seed=42`; `data/test.jsonl` strictly held out and verified 0 overlap).
- **Hardware & runtime:** Apple M3 (16 GB unified memory, MLX Metal 4-bit QLoRA → PEFT export), `1,921s` (`32.0 min`) to Epoch 1 checkpoint (validation loss `0.1734 → 0.0098`). Reproducible Colab T4 / Kaggle notebook in [`train/finetune.ipynb`](train/finetune.ipynb).
- **Hugging Face Adapter:** [`https://huggingface.co/aakashbobby/qwen2.5-1.5b-phq9-lora`](https://huggingface.co/aakashbobby/qwen2.5-1.5b-phq9-lora).

---

## Attribution & Licenses

- **Base LLM:** [`Qwen/Qwen2.5-1.5B-Instruct`](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) — Apache-2.0.
- **English Speech-to-Text:** [`openai/whisper-small`](https://huggingface.co/openai/whisper-small) — Apache-2.0.
- **Hindi & Hinglish Speech-to-Text:** [`collabora/whisper-small-hindi`](https://huggingface.co/collabora/whisper-small-hindi) by **Collabora**, licensed under **[CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/)** (attribution required; fine-tuned on ~3,000 hours of Indian Hindi speech including Shrutilipi, SpringLab, Common Voice, IndicSUPERB, IndicVoices-R Hindi, Lahaja, FLEURS, YODAS, and snow-mountain).
- **Published Hindi PHQ-9 Wording:** `PHQ9_Hindi for India.pdf` from [`phqscreeners.com`](https://www.phqscreeners.com/images/sites/g/files/g10060481/f/201412/PHQ9_Hindi%20for%20India.pdf), developed by Drs. Robert L. Spitzer, Janet B.W. Williams, Kurt Kroenke and colleagues with an educational grant from Pfizer Inc. (no permission required to reproduce, translate, display, or distribute). Displayed verbatim (opening line + exact item wording); Romanized Hinglish wording is **not validated**.
- **Verified Indian Helplines (December 2026):** Tele-MANAS (`14416` / `1800-891-4416`, 24x7, MoHFW), Vandrevala Foundation (`+91 9999 666 555`, 24x7), iCALL (`+91 9152987821`, Mon–Sat, hours may vary), and India Emergency Services (`112`, 24x7).
