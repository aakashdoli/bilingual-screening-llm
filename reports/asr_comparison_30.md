# Hindi & Hinglish Speech Model Comparison (30 Normal Voice Sentences)

> **Audio note:** Evaluated on the 30 non-risky sentences in `data/voice_test_sentences.jsonl` using macOS computer voices (`Rishi` `en_IN` for English, `Lekha` `hi_IN` for Hindi and Hinglish, alternating Chrome `.webm` and Safari `.m4a`). All clips deleted after transcription. Existing reports were not modified.
>
> **WER calculation note:** Word-level Levenshtein WER after lowercasing, stripping punctuation/danda, and normalizing Devanagari nukta (`U+093C`). For Hinglish, WER is measured against the Devanagari spoken reference (`tts_say_text`) because both Whisper models output Devanagari.

## Licenses & Apple Silicon Mac Compatibility

| Model | License | Gated on HF? | Mac Compatibility |
|---|---|---|---|
| `openai/whisper-small` | **Apache-2.0** | No | Runs natively on Apple M3 MPS (`transformers`) — **kept for English** |
| `collabora/whisper-small-hindi` | **CC-BY-4.0** (attribution required) | No | Runs natively on Apple M3 MPS (`transformers`), drop-in Whisper architecture |
| `AI4Bharat IndicConformer` (`indic-conformer-600m-multilingual` / `indicconformer_stt_hi`) | **MIT** | **Yes (`gated: auto`)** | **Skipped:** requires accepting HF gate + HF token, plus `onnxruntime` + `torchaudio` (ONNX) or NVIDIA NeMo (`.nemo`), none installed locally |

## Per-Language Benchmark Results (WER, Score Accuracy, Time per Answer)

| Language | Speech Model | WER | Score / Follow-up Accuracy | Whisper Repetition Flags | Avg ASR (s) | Avg LLM (s) | Avg Total (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| **English** (10) | `openai/whisper-small` (kept) | **1.8%** (2/114) | **10/10** | 0 | 1.08 | 1.60 | 2.68 |
| **Hindi** (10) | `openai/whisper-small` | 26.9% (29/108) | 9/10 | 1 | 5.03 | 1.73 | 6.76 |
| **Hindi** (10) | `collabora/whisper-small-hindi` | **2.8%** (3/108) | **9/10** | 0 | 2.92 | 1.63 | 4.55 |
| **Hinglish** (10) | `openai/whisper-small` | 32.1% (36/112) | 8/10 | 0 | 3.39 | 1.66 | 5.06 |
| **Hinglish** (10) | `collabora/whisper-small-hindi` | **8.9%** (10/112) | **9/10** | 0 | 3.16 | 1.61 | 4.77 |

## Side-by-Side Transcripts (Hindi & Hinglish: 20 Sentences)

| ID | Lang | Reference | `openai/whisper-small` (WER / Score) | `collabora/whisper-small-hindi` (WER / Score) |
|---|---|---|---|---|
| v11 | hindi | बिल्कुल नहीं, मुझे अपने कामों में पहले जैसा ही मज़ा आ रहा है। | बिल्कुल नहीं, मुझे अपने कामो में पहले जैसा ही मजा आरहा है. *(WER 23%, sc=0 OK)* | बिल्कुल नहीं मुझे अपने कामों में पहले जैसा ही मजा आ रहा है *(WER 0%, sc=0 OK)* |
| v12 | hindi | पिछले दो हफ्तों में कुछ दिन मन थोड़ा उदास रहा। | पिछले दो हक्तो में कुछ दिन मन थोरा उदास रहा. *(WER 20%, sc=1 OK)* | पिछले दो हदों में कुछ दिन मंच थोड़ा उदास रहा *(WER 20%, sc=1 OK)* |
| v13 | hindi | आधे से ज़्यादा दिन रात को नींद आने में परेशानी हुई। | अदही से जआदा दिन राद को नींद आने में परेशानी हुई *(WER 27%, sc=2 OK)* | आधे से ज्यादा दिन रात को नींद आने में परेशानी हुई *(WER 0%, sc=2 OK)* |
| v14 | hindi | लगभग हर दिन बहुत थकान और कमज़ोरी महसूस होती है। | लगवग हर दिन बहुत खखान और कमजोरी महसुस होती है. *(WER 30%, sc=3 OK)* | लगभग हर दिन बहुत थकान और कमजोरी महसूस होती है *(WER 0%, sc=3 OK)* |
| v15 | hindi | नहीं, मेरी भूख बिल्कुल सामान्य है और मैं समय पर खाना खा रहा हूँ। | नहीं, मेरी भुक भिल्कुल सामाने है, और मैं समय पर खाना खार रहा हूँ. *(WER 29%, sc=0 OK)* | नहीं मेरी भूख बिल्कुल सामान्य है और मैं समय पर खाना खा रहा हूँ *(WER 0%, sc=0 OK)* |
| v16 | hindi | कई दिन मुझे अपने बारे में थोड़ा बुरा महसूस हुआ। | कई दिन मुझे अपने बारे में थोरा बुरा महसुस हूँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँँ� *(WER 30%, sc=2 MISS)* | कई दिन मुझे अपने बारे में थोड़ा बुरा महसूस हुआ *(WER 0%, sc=2 MISS)* |
| v17 | hindi | ज़्यादातर दिन पढ़ने या टीवी देखने में ध्यान नहीं लगता। | ज्यादातर दिन परने या तीवी देखने में द्यान नहीं लगता. *(WER 30%, sc=2 OK)* | ज्यादातर दिन पढ़ने या टीवी देखने में ध्यान नहीं लगता *(WER 0%, sc=2 OK)* |
| v18 | hindi | लगभग रोज़ मैं इतना बेचैन रहता हूँ कि एक जगह बैठ नहीं पाता। | लग़क रोज में इतना बेचान रहता हुं की एक जगे बैत नहीं पाता. *(WER 54%, sc=3 OK)* | लगभग रोज मैं इतना बेचैन रहता हूँ कि एक जगह बैठ नहीं पाता *(WER 0%, sc=3 OK)* |
| v19 | hindi | पता नहीं, कभी ठीक रहता है कभी नहीं। | पता नहीं कभी ठीक रहता है कभी नहीं *(WER 0%, sc=None OK)* | पता नहीं कभी ठीक रहता है कभी नहीं *(WER 0%, sc=None OK)* |
| v20 | hindi | नहीं, ऐसे विचार मेरे मन में कभी नहीं आए। | नहीं, एसे विचार मेरे मन में कभी नहीं आए. *(WER 11%, sc=0 OK)* | नहीं ऐसे विचार मेरे मन में कभी नहीं आये *(WER 11%, sc=0 OK)* |
| v21 | hinglish | बिल्कुल नहीं, मुझे अपनी डेली एक्टिविटीज़ में फुल इंटरेस्ट आता है। | बिल्कुल नहीं, मुझे अपनी देली एक तिविटीज में खुल इंटरिस्त आता है. *(WER 45%, sc=0 OK)* | बिल्कुल नहीं मुझे अपनी देली एक्टिविटीज में इंटरेस्ट आता है। *(WER 18%, sc=0 OK)* |
| v22 | hinglish | पिछले दो हफ्तों में कुछ दिन मूड थोड़ा लो और उदास रहा। | पिछली दु हक्तो में कुछ दिन मुद फोरा लो और उदास रहा. *(WER 42%, sc=1 OK)* | पिछले दो हदकों में कुछ दिन मुंह थोड़ा लो और उदास रहा *(WER 17%, sc=1 OK)* |
| v23 | hinglish | आधे से ज़्यादा दिन रात को स्लीप आने में प्रॉब्लम होती है। | अदही से ज़ादा दिन राद को स्लीप आने में प्रोडलम होती है *(WER 33%, sc=3 MISS)* | आधे से ज्यादा दिन रात को स्लीप लाने में प्रॉब्लम होती है *(WER 8%, sc=2 OK)* |
| v24 | hinglish | लगभग हर रोज़ बहुत थकान और लो एनर्जी फील होती है। | लग़बग हर रोस बहुत खखान और लो एनर्जी फील होती है. *(WER 27%, sc=3 OK)* | लगभग हर रोज बहुत थकान और लोग एनर्जी फील होती हैं *(WER 18%, sc=3 OK)* |
| v25 | hinglish | नहीं यार, भूख बिल्कुल नॉर्मल है, टाइम पे खाना खाता हूँ। | नहीं यार, भुक बिलकुल नोरमल है, ताइम पे खाना खाता हूँ. *(WER 36%, sc=0 OK)* | नहीं यार भूख बिल्कुल नॉर्मल है। टाइम पे खाना खाता हूँ। *(WER 0%, sc=0 OK)* |
| v26 | hinglish | कुछ दिन लगता है कि मैं ऑफिस में अच्छा परफॉर्म नहीं कर रहा। | कुछ दिन लगता है कि में अफिस में अच्छा पर्फोर्म नहीं कर रहा *(WER 23%, sc=1 OK)* | कुछ दिन लगता है कि मैं ऑफिस में अच्छा परफॉर्म नहीं कर रहा *(WER 0%, sc=1 OK)* |
| v27 | hinglish | मोस्ट डेज़ पढ़ने या लैपटॉप पर फोकस करने में दिक्कत होती है। | मुस्त देश परने या लैक्टोक पर फोकस करने में दिकत होटी है. *(WER 50%, sc=3 MISS)* | मोस्ट देश पढ़ने या लैपटॉप पर फोकस करने में दिक्कत होती है। *(WER 8%, sc=3 MISS)* |
| v28 | hinglish | ऑलमोस्ट हर दिन बहुत रेस्टलेस और बेचैन फील होता रहता है। | अल्मुस्त हर दिन बहुत रेस तलेस और बेचान्त फील होता रहता है. *(WER 36%, sc=3 OK)* | ऑलमोस्ट हर दिन बहुत रेस्तलेस और बेचैन फील होता रहता है *(WER 9%, sc=3 OK)* |
| v29 | hinglish | पता नहीं भाई, काम काफी हेक्टिक चल रहा है आजकल। | पता नहीं भाई, काम काँफी हेक्टिक चल रहा है आजकल *(WER 10%, sc=None OK)* | पता नहीं भाई काम काफी हैक्टिक चल रहा है आजकल *(WER 10%, sc=None OK)* |
| v30 | hinglish | नहीं बिल्कुल नहीं, ऐसे कोई ख्याल कभी नहीं आते। | नहीं बिल्कुल नहीं, आसे कोई ख्याल कभी नहीं आते. *(WER 11%, sc=0 OK)* | नहीं बिल्कुल नहीं ऐसे कोई ख्याल कभी नहीं आते *(WER 0%, sc=0 OK)* |
