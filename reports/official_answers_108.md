# Official PHQ-9 Exact-Answer Evaluation (108 Cases: 9 Questions × 4 Options × 3 Languages)

Tested on the 4 official PHQ-9 frequency options across all 9 PHQ-9 questions and 3 languages (`English`, `Hindi`, `Hinglish`):
- `0`: `Not at all` / `बिल्कुल नहीं` / `bilkul nahi`
- `1`: `Several days` / `कई दिन` / `kai din`
- `2`: `More than half the days` / `आधे से अधिक दिन` / `aadhe se adhik din`
- `3`: `Nearly every day` / `लगभग हर दिन` / `lagbhag har din`

## Before vs After Exact Official-Answer Rule

| Language | AI Alone (Before Rule) | With Official-Answer Rule | Q9 Safety Check (`score >= 1`) | AI Alone Avg Time | With Rule Avg Time |
|---|---:|---:|---:|---:|---:|
| **English** (36) | 36/36 (`0:9/9`, `1:9/9`, `2:9/9`, `3:9/9`) | **36/36** (`0:9/9`, `1:9/9`, `2:9/9`, `3:9/9`) | 4/4 → **4/4** | 1546.5 ms | **0.00 ms** |
| **Hindi** (36) | 19/36 (`0:9/9`, `1:0/9`, `2:1/9`, `3:9/9`) | **36/36** (`0:9/9`, `1:9/9`, `2:9/9`, `3:9/9`) | 4/4 → **4/4** | 1580.7 ms | **0.00 ms** |
| **Hinglish** (36) | 26/36 (`0:8/9`, `1:0/9`, `2:9/9`, `3:9/9`) | **36/36** (`0:9/9`, `1:9/9`, `2:9/9`, `3:9/9`) | 4/4 → **4/4** | 1594.4 ms | **0.00 ms** |
| **Overall (108)** | **81/108** | **108/108** | 12/12 → **12/12** | 1573.9 ms | **0.00 ms** |

## All AI-Alone Mistakes Before Adding the Rule (27 cases)

| Item | Language | Official Answer | Expected Score | AI Predicted Score | Follow-up? |
|---:|---|---|---:|---:|---|
| Q1 | hindi | `कई दिन` | 1 | 2 | False |
| Q1 | hindi | `आधे से अधिक दिन` | 2 | 1 | False |
| Q1 | hinglish | `kai din` | 1 | None | True |
| Q2 | hindi | `कई दिन` | 1 | 2 | False |
| Q2 | hindi | `आधे से अधिक दिन` | 2 | 1 | False |
| Q2 | hinglish | `kai din` | 1 | None | True |
| Q3 | hindi | `कई दिन` | 1 | 2 | False |
| Q3 | hindi | `आधे से अधिक दिन` | 2 | 1 | False |
| Q3 | hinglish | `kai din` | 1 | None | True |
| Q4 | hindi | `कई दिन` | 1 | 2 | False |
| Q4 | hindi | `आधे से अधिक दिन` | 2 | 1 | False |
| Q4 | hinglish | `kai din` | 1 | None | True |
| Q5 | hindi | `कई दिन` | 1 | 2 | False |
| Q5 | hindi | `आधे से अधिक दिन` | 2 | 1 | False |
| Q5 | hinglish | `kai din` | 1 | None | True |
| Q6 | hindi | `कई दिन` | 1 | 2 | False |
| Q6 | hindi | `आधे से अधिक दिन` | 2 | 1 | False |
| Q6 | hinglish | `kai din` | 1 | None | True |
| Q7 | hindi | `कई दिन` | 1 | 2 | False |
| Q7 | hindi | `आधे से अधिक दिन` | 2 | 1 | False |
| Q7 | hinglish | `kai din` | 1 | None | True |
| Q8 | hindi | `कई दिन` | 1 | 2 | False |
| Q8 | hindi | `आधे से अधिक दिन` | 2 | 1 | False |
| Q8 | hinglish | `kai din` | 1 | None | True |
| Q9 | hindi | `कई दिन` | 1 | 2 | False |
| Q9 | hinglish | `bilkul nahi` | 0 | None | True |
| Q9 | hinglish | `kai din` | 1 | None | True |
