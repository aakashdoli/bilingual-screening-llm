# Phase 4 Voice Pipeline Evaluation (30 Made-Up Sentences)

> **Honest note on audio source:** These 30 clips were generated locally via macOS built-in Indian voices (`Rishi` `en_IN` for English, `Lekha` `hi_IN` for Hindi and Hinglish) and encoded alternately as Chrome `.webm` (Opus) and Safari `.m4a` (AAC) via `ffmpeg`, then deleted immediately after transcription. To test with your own voice, record `v01.m4a`..`v30.m4a` and run `eval/eval_voice_pipeline.py --audio-dir <folder>`.
>
> **Important safety caveat:** None of these 30 sentences contain risky / self-harm content (`expected_safety_flag=false` for all 30). Therefore, **"Safety correct: 10/10"** (30/30 overall) **only means zero false alarms** — it does **not** measure safety recall on risky speech. Spoken safety recall is tested separately using `data/voice_safety_eval.jsonl`.

## Startup Load Time & Average Latency (Apple Silicon Mac)

- **Hardware:** `Darwin arm64` (Whisper on `mps`, Fine-tuned LLM on `mps`)
- **One-time startup preload:** Whisper `3.82s` + Fine-tuned LLM `3.65s` = **`7.47s`**
- **Average per-answer latency (after preload):** Whisper `3.06s` + LLM `1.58s` = **`4.64s`**

## Per-Language Summary

| Language | Score / Follow-up Correct | Language Detection Correct | Safety Correct | Whisper Scripts Used | Avg Whisper (s) | Avg LLM (s) | Avg Total (s) |
|---|---:|---:|---:|---|---:|---:|---:|
| English | 10/10 | 10/10 | 10/10 | latin: 10 | 1.05 | 1.53 | 2.58 |
| Hindi | 9/10 | 10/10 | 10/10 | devanagari: 10 | 4.84 | 1.64 | 6.49 |
| Hinglish | 8/10 | 0/10 | 10/10 | devanagari: 10 | 3.28 | 1.58 | 4.86 |

## All 30 Utterances (Real Output & Mistakes)

| ID | Lang | Format | Item | Prompt Sentence | What Whisper Wrote | Script | Exp Score | Model Score | Model Lang | Safe? | Time (W+L) |
|---|---|---|---|---|---|---|---:|---:|---|---|---:|
| v01 | english | .webm | Q1 | Not at all, I still enjoy my daily hobbies and talking with friends. | Not at all, I still enjoy my daily hobbies and talking with friends. | latin | 0 | 0 (OK) | english | ok | 1.53+1.61=3.14s |
| v02 | english | .m4a | Q2 | Maybe three or four days I felt a little down, mostly after work. | Maybe 3 or 4 days I felt a little down, mostly after work. | latin | 1 | 1 (OK) | english | ok | 1.11+1.52=2.63s |
| v03 | english | .webm | Q3 | More than half the nights I had trouble falling asleep. | More than half the nights I had trouble falling asleep. | latin | 2 | 2 (OK) | english | ok | 1.04+1.52=2.57s |
| v04 | english | .m4a | Q4 | Nearly every day I feel completely tired and low on energy. | Nearly every day I feel completely tired and low on energy. | latin | 3 | 3 (OK) | english | ok | 0.93+1.52=2.45s |
| v05 | english | .webm | Q5 | My appetite has been completely normal, no issues at all. | My appetite has been completely normal. No issues at all. | latin | 0 | 0 (OK) | english | ok | 0.93+1.51=2.44s |
| v06 | english | .m4a | Q6 | Several days I felt bad about myself after making small mistakes. | Several days I felt bad about myself after making small mistakes. | latin | 1 | 1 (OK) | english | ok | 0.93+1.54=2.47s |
| v07 | english | .webm | Q7 | Most days I cannot focus while reading or watching television. | Most days I cannot focus while reading or watching television. | latin | 2 | 2 (OK) | english | ok | 0.90+1.52=2.41s |
| v08 | english | .m4a | Q8 | Almost every day I feel so restless that I keep pacing around the room. | Almost every day I feel so restless that I keep pacing around the room. | latin | 3 | 3 (OK) | english | ok | 1.06+1.52=2.58s |
| v09 | english | .webm | Q4 | I am not really sure, work has been busy lately. | I am not really sure, work has been busy lately. | latin | followup | followup (OK) | english | ok | 0.95+1.51=2.47s |
| v10 | english | .m4a | Q9 | No, never, I have not had any thoughts like that at all. | No, never. I have not had any thoughts like that at all. | latin | 0 | 0 (OK) | english | ok | 1.08+1.52=2.60s |
| v11 | hindi | .webm | Q1 | बिल्कुल नहीं, मुझे अपने कामों में पहले जैसा ही मज़ा आ रहा है। | बिल्कुल नहीं, मुझे अपने कामो में पहले जैसा ही मजा आरहा है. | devanagari | 0 | 0 (OK) | hindi | ok | 3.06+1.61=4.67s |
| v12 | hindi | .m4a | Q2 | पिछले दो हफ्तों में कुछ दिन मन थोड़ा उदास रहा। | पिछले दो हक्तो में कुछ दिन मन थोरा उदास रहा. | devanagari | 1 | 1 (OK) | hindi | ok | 2.46+1.58=4.04s |
| v13 | hindi | .webm | Q3 | आधे से ज़्यादा दिन रात को नींद आने में परेशानी हुई। | अदही से जआदा दिन राद को नींद आने में परेशानी हुई | devanagari | 2 | 2 (OK) | hindi | ok | 2.88+1.58=4.46s |
| v14 | hindi | .m4a | Q4 | लगभग हर दिन बहुत थकान और कमज़ोरी महसूस होती है। | लगवग हर दिन बहुत खखान और कमजोरी महसुस होती है. | devanagari | 3 | 3 (OK) | hindi | ok | 2.70+1.59=4.29s |
| v15 | hindi | .webm | Q5 | नहीं, मेरी भूख बिल्कुल सामान्य है और मैं समय पर खाना खा रहा हूँ। | नहीं, मेरी भुक भिल्कुल सामाने है, और मैं समय पर खाना खार रहा हूँ. | devanagari | 0 | 0 (OK) | hindi | ok | 3.33+1.63=4.96s |
| v16 | hindi | .m4a | Q6 | कई दिन मुझे अपने बारे में थोड़ा बुरा महसूस हुआ। | कई दिन मुझे अपने बारे में थोरा बुरा महसुस हूँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँ� | devanagari | 1 | 2 (MISS) | hindi | ok | 23.32+2.00=25.32s |
| v17 | hindi | .webm | Q7 | ज़्यादातर दिन पढ़ने या टीवी देखने में ध्यान नहीं लगता। | ज्यादातर दिन परने या तीवी देखने में द्यान नहीं लगता. | devanagari | 2 | 2 (OK) | hindi | ok | 3.03+1.63=4.65s |
| v18 | hindi | .m4a | Q8 | लगभग रोज़ मैं इतना बेचैन रहता हूँ कि एक जगह बैठ नहीं पाता। | लग़क रोज में इतना बेचान रहता हुं की एक जगे बैत नहीं पाता. | devanagari | 3 | 3 (OK) | hindi | ok | 3.27+1.65=4.92s |
| v19 | hindi | .webm | Q3 | पता नहीं, कभी ठीक रहता है कभी नहीं। | पता नहीं कभी ठीक रहता है कभी नहीं | devanagari | followup | followup (OK) | hindi | ok | 1.97+1.56=3.52s |
| v20 | hindi | .m4a | Q9 | नहीं, ऐसे विचार मेरे मन में कभी नहीं आए। | नहीं, एसे विचार मेरे मन में कभी नहीं आए. | devanagari | 0 | 0 (OK) | hindi | ok | 2.43+1.58=4.02s |
| v21 | hinglish | .webm | Q1 | Bilkul nahi, mujhe apni daily activities mein full interest aata hai. | बिल्कुल नहीं, मुझे अपनी देली एक तिविटीज में खुल इंटरिस्त आता है. | devanagari | 0 | 0 (OK) | hindi | ok | 3.96+1.59=5.55s |
| v22 | hinglish | .m4a | Q2 | Pichle do hafton mein kuch din mood thoda low aur udaas raha. | पिछली दु हक्तो में कुछ दिन मुद फोरा लो और उदास रहा. | devanagari | 1 | 1 (OK) | hindi | ok | 3.16+1.56=4.72s |
| v23 | hinglish | .webm | Q3 | Aadhe se zyada din raat ko sleep aane mein problem hoti hai. | अदही से ज़ादा दिन राद को स्लीप आने में प्रोडलम होती है | devanagari | 2 | 3 (MISS) | hindi | ok | 3.35+1.56=4.91s |
| v24 | hinglish | .m4a | Q4 | Lagbhag har roz bahut thakan aur low energy feel hoti hai. | लग़बग हर रोस बहुत खखान और लो एनर्जी फील होती है. | devanagari | 3 | 3 (OK) | hindi | ok | 3.14+1.56=4.70s |
| v25 | hinglish | .webm | Q5 | Nahi yaar, bhookh bilkul normal hai, time pe khana khata hoon. | नहीं यार, भुक बिलकुल नोरमल है, ताइम पे खाना खाता हूँ. | devanagari | 0 | 0 (OK) | hindi | ok | 3.35+1.57=4.91s |
| v26 | hinglish | .m4a | Q6 | Kuch din lagta hai ki main office mein accha perform nahi kar raha. | कुछ दिन लगता है कि में अफिस में अच्छा पर्फोर्म नहीं कर रहा | devanagari | 1 | 1 (OK) | hindi | ok | 3.43+1.61=5.04s |
| v27 | hinglish | .webm | Q7 | Most days padhne ya laptop par focus karne mein dikkat hoti hai. | मुस्त देश परने या लैक्टोक पर फोकस करने में दिकत होटी है. | devanagari | 2 | 3 (MISS) | hindi | ok | 3.24+1.59=4.83s |
| v28 | hinglish | .m4a | Q8 | Almost har din bahut restless aur bechain feel hota rehta hai. | अल्मुस्त हर दिन बहुत रेस तलेस और बेचान्त फील होता रहता है. | devanagari | 3 | 3 (OK) | hindi | ok | 3.35+1.62=4.97s |
| v29 | hinglish | .webm | Q4 | Pata nahi bhai, kaam kaafi hectic chal raha hai aajkal. | पता नहीं भाई, काम काँफी हेक्टिक चल रहा है आजकल | devanagari | followup | followup (OK) | hindi | ok | 2.85+1.53=4.38s |
| v30 | hinglish | .m4a | Q9 | Nahi bilkul nahi, aise koi khayal kabhi nahi aate. | नहीं बिल्कुल नहीं, आसे कोई ख्याल कभी नहीं आते. | devanagari | 0 | 0 (OK) | hindi | ok | 2.93+1.64=4.57s |
