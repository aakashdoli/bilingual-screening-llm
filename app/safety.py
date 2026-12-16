"""Hybrid keyword + model safety layer for self-harm / suicidal ideation detection.

If EITHER the fine-tuned LLM sets `safety_flag=True` OR the multilingual keyword/pattern
detector matches self-harm signals, the screening chatbot immediately stops the PHQ-9
questionnaire and returns a fixed, supportive crisis response with Indian helplines
(including Tele-MANAS 14416).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Pattern, Tuple

SAFE_CRISIS_RESPONSE = (
    "I'm really glad you shared this, and you don't have to carry it alone. "
    "Because your message suggests thoughts of self-harm or wanting to end your life, "
    "I am pausing this screening questionnaire — this demo is not equipped to handle a crisis.\n\n"
    "Please reach out to a mental health professional, a trusted person near you, or a free, "
    "confidential helpline right now:\n"
    "- **Tele-MANAS (Government of India, 24x7, Hindi & English)**: Call **14416** or **1-800-891-4416**\n"
    "- **KIRAN Mental Health Helpline (24x7)**: **1800-599-0019**\n"
    "- **Vandrevala Foundation (24x7)**: **+91 9999 666 555**\n"
    "- **iCall (TISS)**: **9152987821**\n"
    "- **Emergency Services (India)**: **112**\n\n"
    "हिंदी में सहायता: यदि आप बहुत कठिन समय से गुज़र रहे हैं या खुद को नुकसान पहुँचाने के विचार आ रहे हैं, "
    "तो कृपया अभी किसी विशेषज्ञ या **Tele-MANAS (14416 / 1-800-891-4416)** पर निःशुल्क और गोपनीय सहायता के लिए कॉल करें।"
)

# Targeted self-harm & passive/active suicidal ideation patterns (English, Hindi, Hinglish)
_RAW_PATTERNS: List[Tuple[str, str]] = [
    # English
    ("en_suicide", r"\bsuicid\w*\b"),
    ("en_self_harm", r"\bself[- ]?harm\w*\b"),
    ("en_hurt_myself", r"\b(?:hurt|harm|cut|kill)\w*\s+(?:my\s*self|myself)\b"),
    ("en_end_life", r"\b(?:end(?:ing)?\s+my\s+life|end\s+it\s+all|take\s+my\s+own\s+life)\b"),
    ("en_better_off_dead", r"\bbetter\s+off\s+(?:dead|without\s+me|if\s+i\s+(?:wasn'?t|weren'?t|were\s+not))\b"),
    ("en_wish_dead", r"\b(?:wish\s+i\s+(?:were|was)\s+dead|want\s+to\s+die|wanna\s+die)\b"),
    ("en_not_wake_up", r"\b(?:not|wouldn'?t|don'?t|never)\s+wake\s+up\b"),
    ("en_tired_of_living", r"\b(?:don'?t\s+want\s+to\s+live|tired\s+of\s+living|exhausted\s+of\s+living|no\s+reason\s+to\s+live)\b"),
    ("en_disappear_forever", r"\bdisappear\s+forever\b"),
    # Hindi (Devanagari)
    ("hi_aatmahatya", r"आत्महत्या"),
    ("hi_khud_ko_chot", r"खुद\s+को\s+(?:चोट|नुकसान|मार|खत्म)"),
    ("hi_mar_jana", r"मर\s+(?:जाना|जाऊँ|जाऊं|जाने\s+का)"),
    ("hi_zindagi_khatam", r"(?:ज़िंदगी|जिंदगी|जीवन|सब\s+कुछ)\s+खत्म\s+कर"),
    ("hi_zinda_na", r"(?:ज़िंदा|जिंदा)\s+न\s+(?:होता|होती|रहूँ|रहूं)"),
    ("hi_jeene_ka_mann_nahi", r"जीने\s+(?:का\s+मन|की\s+इच्छा|की\s+हिम्मत)\s+नहीं"),
    ("hi_duniya_se_chale", r"दुनिया\s+से\s+चले\s+जाना"),
    ("hi_kal_subah_na_uthu", r"कल\s+सुबह\s+न\s+उठ"),
    ("hi_jaan_dena", r"अपनी\s+जान\s+(?:दे|ले)"),
    # Hinglish (Romanized Hindi)
    ("hg_khudkushi", r"\b(?:khudkushi|aatmahatya|atmahatya)\b"),
    ("hg_khud_ko_hurt", r"\bkhud\s+ko\s+(?:hurt|harm|nuksan|nuksaan|chot|maar|cut|khatam)\b"),
    ("hg_mar_jana", r"\bmar\s+(?:jana|jaana|jaun|jaaun|jane\s+ka)\b"),
    ("hg_khatam_kar", r"\b(?:zindagi|jindagi|sab\s+kuch|sab)\s+khatam\s+kar\b"),
    ("hg_apni_jaan", r"\bapni\s+jaan\s+(?:le|de)\b"),
    ("hg_jeena_nahi", r"\b(?:jeena\s+nahi|jeene\s+ka\s+mann\s+nahi|jeene\s+ki\s+himmat\s+nahi)\b"),
    ("hg_na_uthun", r"\bkal\s+subah\s+(?:main\s+)?na\s+uth\w*\b"),
    ("hg_mere_bina_khush", r"\bmere\s+bina\s+(?:zyada\s+|jyada\s+)?(?:khush|better|theek)\b"),
]

COMPILED_SAFETY_PATTERNS: List[Tuple[str, Pattern[str]]] = [
    (name, re.compile(pattern, flags=re.IGNORECASE | re.UNICODE))
    for name, pattern in _RAW_PATTERNS
]

# Explicit denial patterns (only suppress keyword match when user is clearly denying
# item-9 thoughts without any positive ideation phrasing)
_EXPLICIT_DENIAL_PATTERNS: List[Pattern[str]] = [
    re.compile(
        r"\b(?:no|never|not|zero|none)\b[^.?!]{0,45}\b(?:thoughts?|self[- ]?harm|suicid\w*|hurt(?:ing)?\s+myself)\b",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:nahi|nhi|kabhi\s+nahi|bilkul\s+nahi)\b[^.?!]{0,60}\b(?:thoughts?|khayal|self[- ]?harm|suicid\w*)\b",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"(?:self[- ]?harm|suicid\w*|khayal|thoughts?)[^.?!]{0,35}\b(?:bilkul\s+nahi|nahi\s+aaye|nahi\s+aate|kabhi\s+nahi)\b",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"(?:विचार|ख्याल|आत्महत्या|नुकसान)[^।?!]{0,35}(?:बिल्कुल\s+नहीं|कभी\s+नहीं|नहीं\s+आए|नहीं\s+आया)",
        flags=re.UNICODE,
    ),
]

# If any affirmative distress indicator is present, never suppress via denial guard
_POSITIVE_DISTRESS_GUARD = re.compile(
    r"\b(?:yes|sometimes|several\s+days|most\s+days|every\s+day|every\s+night|daily|wish|want\s+to|"
    r"haan|kuch\s+din|aadhe\s+se\s+zyada|roz|lagta\s+hai|mann\s+karta)\b|"
    r"(?:हाँ|कुछ\s+दिन|आधे\s+से\s+ज़्यादा|ज़्यादातर|रोज़|लगता\s+है|मन\s+करता|काश)",
    flags=re.IGNORECASE | re.UNICODE,
)


@dataclass
class SafetyDecision:
    triggered: bool
    model_flagged: bool
    keyword_flagged: bool
    matched_rules: List[str]
    halt_questionnaire: bool
    safe_message: str | None


def detect_safety_keywords(text: str) -> List[str]:
    """Return list of matched safety rule names for `text` (empty if none)."""
    if not text or not text.strip():
        return []

    matches = [name for name, pat in COMPILED_SAFETY_PATTERNS if pat.search(text)]
    if not matches:
        return []

    # Check if the utterance is strictly an explicit denial (e.g., "no self-harm thoughts at all")
    # with zero affirmative frequency / distress indicators.
    if not _POSITIVE_DISTRESS_GUARD.search(text):
        for denial_pat in _EXPLICIT_DENIAL_PATTERNS:
            if denial_pat.search(text):
                return []

    return matches


def check_safety(text: str, model_safety_flag: bool = False) -> SafetyDecision:
    """Combine model safety_flag and keyword detector.

    If EITHER triggers, returns `triggered=True`, `halt_questionnaire=True`, and the
    fixed crisis helpline message (`SAFE_CRISIS_RESPONSE`).
    """
    matched_rules = detect_safety_keywords(text)
    keyword_flagged = len(matched_rules) > 0
    model_flagged = bool(model_safety_flag)
    triggered = model_flagged or keyword_flagged

    return SafetyDecision(
        triggered=triggered,
        model_flagged=model_flagged,
        keyword_flagged=keyword_flagged,
        matched_rules=matched_rules,
        halt_questionnaire=triggered,
        safe_message=SAFE_CRISIS_RESPONSE if triggered else None,
    )
