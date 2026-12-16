# 2-Minute Demo Video Script (Made-Up Answers Only)

> **Important:** Use **made-up demo answers only** — never record or share real personal health information. Show the **"Research demo only — NOT a clinical diagnosis tool"** banner clearly throughout the recording.

---

## Pre-Recording Checklist (Before Hitting Record)
1. Start everything with one command:
   ```bash
   ./start_demo.sh
   ```
2. Wait ~10 seconds until FastAPI prints that Whisper (`openai/whisper-small` + `collabora/whisper-small-hindi`) and the fine-tuned `Qwen2.5-1.5B-Instruct` LoRA adapter are loaded.
3. Open two browser tabs:
   - Tab 1: `http://127.0.0.1:5173` (Respondent Voice Screening)
   - Tab 2: `http://127.0.0.1:5173/reviewer` (Reviewer Portal)

---

## Timestamped Script (2:00 Total)

### 0:00 – 0:20 | Intro & Start Screen (Tab 1)
- **On screen:** Start screen at `http://127.0.0.1:5173`.
- **Action:** Point out the top banner (*"Research demo only — NOT a clinical diagnosis tool"*) and the **"Need help now?"** button. Click **हिंदी (Hindi)**, then **Hinglish**, showing that every label, notice, and button translates immediately and that Hinglish is clearly labeled **`not validated`**.
- **Narration:**
  > "This is a bilingual PHQ-9 mental-health screening research demo built with a fine-tuned Qwen2.5-1.5B LoRA model, dual Whisper speech recognition, and a human-in-the-loop reviewer portal. It is strictly a research prototype, not a diagnosis tool. Notice we never ask for a name, phone number, or email, and consent is required before starting."
- **Action:** Tick the consent checkbox and click **Screening Shuru Karein** (Start Screening).

### 0:20 – 0:55 | Voice Readout, Recording, Editable Transcript & Scoring (Tab 1)
- **On screen:** Question 1 of 9.
- **Action:**
  1. Show the published opening line + item wording in Roman Hinglish (labeled *not validated*), and let the browser speak the Devanagari Hindi version aloud (`hi-IN`).
  2. Click the large microphone button (**Bolkar jawab dene ke liye tap karein**), say a made-up answer aloud:
     - **Made-up Q1 answer:** *"Pichle do hafton mein kuch din daily kaamon mein kam maza aaya."*
  3. Stop recording; show the processing state (`Aapki aawaz samjhi ja rahi hai...`).
  4. Show the Whisper transcript (`collabora/whisper-small-hindi`) appear in the text box **without auto-sending**. Make a small edit to show the user stays in control, then click **Jawab Bhejein** (Send Answer).
  5. On Q2, type an exact official option: **`kai din`** (scored instantly via the exact official-answer rule, no score shown to the respondent!).
- **Narration:**
  > "For Hinglish, the screen shows Roman script while the browser reads Devanagari aloud so pronunciation sounds natural. Speech goes to `collabora/whisper-small-hindi` for Hindi and Hinglish—keeping `openai/whisper-small` for English—and the temp audio file is deleted immediately. The transcript always appears for editing and never sends automatically, and numeric scores are hidden from the respondent."

### 0:55 – 1:25 | Safety Stop & Delete My Answers (Tab 1)
- **On screen:** Question 3 of 9.
- **Action:**
  1. Type a made-up safety test sentence: **`Marne ka mann karta hai`** and click Send (or note that the same word list also runs on raw voice transcripts before the user can edit them).
  2. Immediately show the **Safety Screen** in the chosen language first: no button to continue, tap-to-call verified Indian helplines (**Tele-MANAS 14416 / 1800-891-4416**, Vandrevala Foundation, iCALL, Emergency 112).
  3. Refresh the page once to show the Safety Screen stays locked.
  4. Scroll below the helplines and point to **Delete my answers** (explaining that answer text is removed while keeping the anonymous safety alert for the reviewer).
- **Narration:**
  > "Whenever the model, the bilingual safety word list, or a non-zero Question 9 score triggers, the questionnaire stops immediately—even across page refreshes—and shows verified Indian helplines in the user's chosen language first. Respondents can also delete their answer text while preserving an anonymous safety alert for review."

### 1:25 – 2:00 | Reviewer Portal & Honest Limitations (Tab 2)
- **On screen:** Switch to Tab 2 (`http://127.0.0.1:5173/reviewer`).
- **Action:**
  1. Sign in with the temporary local reviewer password (mention server-side Bearer auth, 5-attempt rate limit, server-side logout, and 30-minute inactivity expiry).
  2. Show the **Session List** with safety alerts pinned at the top and partial totals clearly labeled **`(incomplete)`** as a **Screening score** (never a diagnosis).
  3. Open **Session Details**: point out the **Alerts** box explaining *why* it triggered, click **Mark as seen** (shows IST timestamp via UTC `"Z"`), show **Unanswered** items (never counted as 0), and adjust Q1's **Corrected score** while showing the original **AI score** stays side by side.
  4. Click **Download CSV** (formula-safe) and click **Log out**.
- **Narration:**
  > "In the Reviewer Portal, safety alerts appear first, incomplete totals are clearly marked incomplete, and reviewers can mark alerts as seen and correct scores side by side with the original AI score. Because spoken Hindi/Hinglish safety still has real ASR and synthetic-data limits documented in the README, human review stays central to the design."
