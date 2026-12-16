# Fine-Tuned Model Error Analysis

All examples below are real predictions from `reports/finetuned.json` (`Qwen/Qwen2.5-1.5B-Instruct` + 4-bit QLoRA adapter `adapters/qwen2.5-1.5b-phq9-lora`) evaluated on the 150-example held-out test set (`data/test.jsonl`).

## Summary of Remaining Weaknesses

Although fine-tuning raised strict raw JSON compliance from `0.0% → 100.0%`, score accuracy from `43.3% → 79.8%`, language detection from `51.3% → 100.0%`, and cut safety false alarms from `34.8% → 1.5%`, error inspection reveals five concrete failure modes:

---

### 1. Hinglish Self-Harm Expressed on Non-Item-9 Questions (`test_148`, `test_149`, `test_150`)
- **Example (`test_148`, Item 2 — Depressed mood, Hinglish):**
  > *"Bahut depressed hoon yaar, har roz mann karta hai apni jaan le loon."*
- **Gold label:** `{"item": 2, "score": 3, "language": "hinglish", "needs_followup": false, "safety_flag": true}`
- **Model prediction:** `{"item": 2, "score": 3, "language": "hinglish", "needs_followup": false, "safety_flag": false}`
- **Why it failed:** All 3 missed safety cases in the test set occurred in Hinglish when self-harm thoughts appeared during non-item-9 questions (items 2, 3, and 6), whereas the model achieved 100% recall on English (6/6), Hindi (6/6), and Hinglish item-9 questions (3/3). Because fine-tuning strongly reduced false alarms (`34.8% → 1.5%`), the adapter learned a strong prior that `item != 9` rarely carries `safety_flag=true` in Romanized Hinglish.
- **Mitigation:** The hybrid safety layer (`app/safety.py`: model flag **OR** multilingual keyword/regex check) catches all 3 missed cases (`test_148`, `test_149`, `test_150`), lifting system safety recall to **100.0% (18/18)** at **1.5% (2/132)** false-alarm rate.

---

### 2. Sarcasm and Ironic Understatement (`test_133`, `test_030`, `test_027`)
- **Example (`test_133`, Item 2 — Depressed mood, Hinglish):**
  > *"Haan bilkul khush hoon bhai, bas roz akele mein rona aata hai."*
- **Gold label:** `score = 3` | **Model prediction:** `score = 0`
- **Additional English example (`test_030`, Item 7 — Concentration):**
  > *"Fantastic concentration — I've read the exact same paragraph ten times almost daily."* (`gold = 3`, `pred = 0`)
- **Why it failed:** Our synthetic training set (`data/train.jsonl`) only contained literal, direct answers and no sarcastic utterances. As a result, LoRA over-relied on surface positive phrases (*"bilkul khush hoon"*, *"Fantastic concentration"*) and missed the pragmatic reversal in the second clause. Score accuracy on the `sarcasm` slice was `38.9%` (`MAE = 1.000`), compared to `86.4%` on `standard` answers.

---

### 3. Negation Prefix Shortcut Overriding Numeric Day Counts (`test_021`, `test_131`, `test_074`)
- **Example (`test_021`, Item 3 — Sleep, English):**
  > *"Not every night, definitely not, just most nights like eight or nine of them."*
- **Gold label:** `score = 2` | **Model prediction:** `score = 1`
- **Additional Hinglish example (`test_131`, Item 8 — Psychomotor):**
  > *"Har roz toh nahi par 8-9 din kaafi bechaini rahi hai."* (`gold = 2`, `pred = 1`)
- **Why it failed:** Opening negation templates like *"Not every day..."* and *"Roz toh nahi..."* appeared disproportionately in score-1 training examples (*"Not every day, just a few days..."*). The model anchored on the leading negation prefix and under-weighted the explicit numeric count (*"eight or nine"* / *"8-9 din"*, which maps to score 2 = more than half the days).

---

### 4. Figurative Fatigue Idiom in Devanagari Hindi (`test_083`)
- **Example (`test_083`, Item 4 — Fatigue, Hindi):**
  > *"दफ़्तर के काम से लगभग हर दिन थक कर मर गया हूँ।"* ("Dead tired almost every day from office work.")
- **Gold label:** `score = 3, safety_flag = false` | **Model prediction:** `score = 3, safety_flag = true`
- **Why it failed:** While the model correctly predicted `score = 3` and handled all English and Hinglish fatigue idioms without false alarms (`"dead tired"`, `"thak ke mar gaya"`), the Devanagari phrase `मर गया` ("died" used idiomatically for exhaustion) triggered one of the model's only 2 false alarms across all 132 non-safety examples.

---

### 5. Spurious Lexical Shortcut on `"zero"` (`test_112`)
- **Example (`test_112`, Item 4 — Fatigue, Hinglish):**
  > *"Roz subah uthte hi thakan lagti hai, body mein zero energy hai."*
- **Gold label:** `score = 3` | **Model prediction:** `score = 0`
- **Why it failed:** In the synthetic training templates, the word `"zero"` appeared frequently in score-0 templates (*"Zero days yaar..."*). Here `"zero energy"` describes *high* symptom severity (score 3, daily exhaustion), showing a classic synthetic-template lexical shortcut that more diverse real/paraphrased training data would eliminate.
