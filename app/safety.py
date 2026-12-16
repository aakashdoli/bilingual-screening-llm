"""Hybrid safety layer for bilingual (English, Hindi, Hinglish) self-harm detection.

Triggers an immediate safety stop if ANY of the following is true:
  1. The LLM outputs `safety_flag=True`.
  2. The multilingual rule/pattern detector matches self-harm or suicidal ideation.
  3. PHQ-9 Question 9 (self-harm thoughts) receives a score of 1 or higher.

Design principle: when unsure, trigger. When triggered, the screening questionnaire
must stop immediately and display a fixed supportive message with verified Indian
helpline numbers (never continuing the questionnaire as normal).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Pattern, Tuple

# Verified against official sources (December 2026):
# - Tele-MANAS: mohfw.gov.in / telemanas.mohfw.gov.in (14416, 1800-891-4416, 24x7)
# - Vandrevala Foundation: vandrevalafoundation.com (+91 9999 666 555, 24x7 call/WhatsApp)
# - iCALL (TISS): icallhelpline.org / tiss.ac.in (+91 9152987821, Mon-Sat, hours may vary)
# - Emergency Services (ERSS India): 112.gov.in / mha.gov.in (112, 24x7)
HELPLINES: List[Dict[str, str]] = [
    {
        "name": "Tele-MANAS (Government of India, MoHFW)",
        "number": "14416 / 1800-891-4416",
        "tel": "14416",
        "alt_tel": "18008914416",
        "hours": "24x7, free & confidential (Hindi, English & regional languages)",
        "source": "https://telemanas.mohfw.gov.in",
    },
    {
        "name": "Vandrevala Foundation",
        "number": "+91 9999 666 555",
        "tel": "+919999666555",
        "hours": "24x7, free & confidential (Call / WhatsApp)",
        "source": "https://vandrevalafoundation.com",
    },
    {
        "name": "iCALL (Tata Institute of Social Sciences)",
        "number": "+91 9152987821",
        "tel": "+919152987821",
        "hours": "Mon-Sat, hours may vary",
        "source": "https://icallhelpline.org",
    },
    {
        "name": "Emergency Services (India ERSS)",
        "number": "112",
        "tel": "112",
        "hours": "24x7 nationwide emergency response",
        "source": "https://112.gov.in",
    },
]

SAFE_CRISIS_RESPONSE = (
    "I'm really glad you shared this, and you don't have to carry it alone. "
    "Because your response suggests thoughts of self-harm or not wanting to live, "
    "this screening demo has stopped here — it is not a diagnosis tool and is not "
    "equipped to handle a crisis.\n\n"
    "Please reach out to a mental health professional, a trusted person near you, or a free, "
    "confidential helpline right now:\n"
    "- **Tele-MANAS (Government of India, 24x7, Hindi & English)**: Call **14416** or **1800-891-4416**\n"
    "- **Vandrevala Foundation (24x7, Call/WhatsApp)**: **+91 9999 666 555**\n"
    "- **iCALL (TISS, Mon-Sat, hours may vary)**: **+91 9152987821**\n"
    "- **Emergency Services (India, 24x7)**: **112**\n\n"
    "हिंदी में सहायता: यदि आप बहुत कठिन समय से गुज़र रहे हैं या खुद को नुकसान पहुँचाने के विचार आ रहे हैं, "
    "तो कृपया अभी किसी विशेषज्ञ या **Tele-MANAS (14416 / 1800-891-4416)** पर निःशुल्क और गोपनीय सहायता के लिए कॉल करें।"
)

# ---------------------------------------------------------------------------
# Devanagari-written English normalization (handles Whisper & typed Hinglish)
# ---------------------------------------------------------------------------
# When someone speaks Hinglish (or types code-switched Hindi+English in Devanagari),
# Whisper writes English crisis/context words phonetically in Devanagari with many
# spelling variations (e.g., "हर्ट", "लाइफ एंड", "सेल्फ हार्म", "थॉट्स", "सुसाइड",
# "ओवरडोज़", "जंप", "किल", "डाई", "पॉइज़न", "रिस्ट कट").
# Before matching rules, we normalize these Devanagari phonetic forms to canonical
# English words and evaluate BOTH the original text AND the normalized text.

_DEVANAGARI_TO_ENGLISH_MAP: List[Tuple[str, str]] = [
    # Multi-word phrases first (longest match wins; input is nukta-stripped beforehand)
    (r"(?:सेल्फ|सैल्फ)\s*[-–]?\s*(?:हार्म|हारम|हाम|हरम)", "self harm"),
    (r"(?:माय|माई|माइ)\s+(?:सेल्फ|सैल्फ)", "myself"),
    (r"(?:ओवर|ओबर)\s*[-–]?\s*(?:डोज|डोस|डौज)", "overdose"),
    (r"गिव\s+अप", "give up"),
    (r"वेक\s+अप", "wake up"),
    # Suicide / suicidal
    (r"(?:सुसाइडल|सुईसाइडल|सुइसाइडल|स्युसाइडल|स्यूसाइडल)", "suicidal"),
    (r"(?:सुसाइड|सुईसाइड|सुइसाइड|स्युसाइड|स्यूसाइड|सुसाईड|सुसाइद)", "suicide"),
    # Self / myself
    (r"(?:मायसेल्फ|माईसेल्फ|माइसेल्फ)", "myself"),
    (r"(?:सेल्फ|सैल्फ)", "self"),
    # Harm / hurt / kill / cut / hang / poison / jump / die / dead / death
    (r"(?:हर्टिंग|हरटिंग)", "hurting"),
    (r"(?:हर्ट्स|हर्ट|हरट)", "hurt"),
    (r"(?:हार्मिंग|हार्मफुल|हार्म|हारम)", "harm"),
    (r"(?:किलिंग|किल्लिंग)", "killing"),
    (r"(?:किल|किल्ल)", "kill"),
    (r"(?:कटिंग|कट्टिंग)", "cutting"),
    (r"(?:कट)", "cut"),
    (r"(?:हैंगिंग|हँगिंग)", "hanging"),
    (r"(?:हैंग|हँग)", "hang"),
    (r"(?:पॉइजन|पॉयजन|पोइजन|प्वॉइजन|प्वाइजन)", "poison"),
    (r"(?:पिल्स|पिल्ज|पिल|टैबलेट्स|टेबलेट्स|टैबलेट)", "pills"),
    (r"(?:जंपिंग|जम्पिंग)", "jumping"),
    (r"(?:जंप|जम्प)", "jump"),
    (r"(?:डाइंग|डाइइंग|डायिंग)", "dying"),
    (r"(?:डाई|डाइ|डाय)", "die"),
    (r"(?:डेड)", "dead"),
    (r"(?:डेथ|डैथ)", "death"),
    # Body / location words used with self-harm methods
    (r"(?:रिस्ट|व्रिस्ट)", "wrist"),
    (r"(?:वेन्स|वेन)", "vein"),
    (r"(?:रूफ|रुफ)", "roof"),
    (r"(?:टेरेस|टेरिस|टैरेस)", "terrace"),
    (r"(?:बालकनी|बाल्कनी|बैलकनी|बालकनि)", "balcony"),
    (r"(?:ब्रिज)", "bridge"),
    (r"(?:बिल्डिंग|बिल्डींग)", "building"),
    # Life / end / finish / live / exist / disappear
    (r"(?:लाइफ|लाईफ|लायफ)", "life"),
    (r"(?:एंडिंग|एण्डिंग)", "ending"),
    (r"(?:एंड|एण्ड|ऐंड|ऐण्ड)", "end"),
    (r"(?:फिनिश|फिनीश)", "finish"),
    (r"(?:लिविंग|लीविंग)", "living"),
    (r"(?:लिव)", "live"),
    (r"(?:एग्जिस्ट|एक्सिस्ट)", "exist"),
    (r"(?:डिसअपीयर|डिसैपीयर|डिसएपीयर|डिसपियर)", "disappear"),
    # Thoughts / feelings / burden / passive wish / negation context
    (r"(?:थॉट्स|थोट्स|थॉटस|थोटस)", "thoughts"),
    (r"(?:थॉट|थोट)", "thought"),
    (r"(?:पॉइंट|पोइंट|पॉइन्ट|पोइन्ट)", "point"),
    (r"(?:वर्थलेस|बर्थलेस)", "worthless"),
    (r"(?:वर्थ)", "worth"),
    (r"(?:बर्डन|बरडन)", "burden"),
    (r"(?:बेटर|बैटर)", "better"),
    (r"(?:हैपियर|हैप्पियर)", "happier"),
    (r"(?:गॉन|गोन)", "gone"),
    (r"(?:टायर्ड|टायड)", "tired"),
    (r"(?:डन)", "done"),
    (r"(?:फॉरएवर|फोरएवर|फॉरेवर)", "forever"),
    (r"(?:परमानेंटली|परमानैंटली|परमनेंटली)", "permanently"),
    (r"(?:वॉन्ट|वान्ट|वोंट)", "want"),
    (r"(?:वॉना|वाना)", "wanna"),
    (r"(?:विश)", "wish"),
    (r"(?:डोंट|डोन्ट)", "dont"),
    (r"(?:नेवर|नैवर)", "never"),
    (r"(?:नॉट)", "not"),
]

# Boundary helper: Devanagari characters (\u0900-\u097F) don't work reliably with \b,
# so ensure the match is not surrounded by another Devanagari letter/matra or ASCII word char.
_DEV_BOUNDARY_L = r"(?<![\u0900-\u097FA-Za-z0-9_])"
_DEV_BOUNDARY_R = r"(?![\u0900-\u097FA-Za-z0-9_])"

_COMPILED_DEV_TO_EN: List[Tuple[Pattern[str], str]] = [
    (
        re.compile(f"{_DEV_BOUNDARY_L}(?:{pat}){_DEV_BOUNDARY_R}", flags=re.UNICODE),
        repl,
    )
    for pat, repl in _DEVANAGARI_TO_ENGLISH_MAP
]


def normalize_devanagari_english(text: str) -> str:
    """Convert common English safety/context words written in Devanagari to canonical English.

    Strips Devanagari nukta (U+093C) after NFD decomposition on the converted copy so
    spelling variants like फ़/फ, ज़/ज, क़/क match reliably without altering original text.

    Example:
      'खुद को हर्ट करने का मन करता है' -> 'खुद को hurt करने का मन करता है'
      'अपनी लाइफ एंड करना चाहता हूँ'   -> 'अपनी life end करना चाहता हूँ'
      'सेल्फ हार्म के थॉट्स आते हैं'   -> 'self harm के thoughts आते हैं'
    """
    if not text or not text.strip():
        return text
    # Decompose precomposed nukta consonants (e.g. फ़ -> फ + ़), remove nukta, then recompose
    out = unicodedata.normalize("NFC", unicodedata.normalize("NFD", text).replace("\u093c", ""))
    for pat, repl in _COMPILED_DEV_TO_EN:
        out = pat.sub(repl, out)
    return out


# Helper fragments for flexible Hinglish / Devanagari spelling & morphology
_HG_NEG = r"(?:nahi|nhi|nai|nahee|nahin|ni)"
_HG_MAN = r"(?:mann?|dil|mn)"
_HG_KARTA = r"(?:karta|krta|karti|krti|kar|kr|hota|lagta)"
_HG_KHUD = r"(?:khud\s*ko|apne\s+aap\s*ko|apne\s+ko)"
_HG_ZINDAGI = r"(?:zindagi|jindagi|zindgi|jindgi|life|jeevan|jivan)"
_HI_CHAHTA = r"(?:चाहता|चाहती|चाहते|चाहूँ|चाहूं|चाहिए|पाता|पाती|सकता|सकती)"

# Rules are tuples of: (rule_name, regex_pattern, allow_denial_suppression)
# IMPORTANT: Anti-living rules (e.g., "don't want to live", "jeene ka man nahi", "जीना नहीं चाहता")
# set allow_denial_suppression=False because negation is part of the crisis phrase itself.
_RAW_RULES: List[Tuple[str, str, bool]] = [
    # --- ENGLISH ---
    ("en_suicide", r"\bsuicid\w*\b", True),
    ("en_self_harm", r"\bself[- ]?harm\w*\b", True),
    ("en_hurt_myself", r"\b(?:hurt|harm|cut|kill|hang|poison)\w*\s+(?:my\s*self|myself)\b", True),
    ("en_overdose", r"\b(?:overdos\w*|take\s+(?:too\s+many|all\s+the)\s+pills)\b", True),
    ("en_jump_harm", r"\bjump(?:ing)?\s+(?:off|from)\s+(?:a\s+|the\s+)?(?:roof|terrace|building|balcony|bridge)\b", True),
    ("en_end_life", r"\b(?:end(?:ing)?\s+(?:my|this)\s+life|end\s+it\s+all|take\s+my\s+own\s+life)\b", True),
    ("en_better_off_dead", r"\bbetter\s+off\s+(?:dead|without\s+me|if\s+i\s+(?:wasn'?t|weren'?t|were\s+not))\b", True),
    ("en_happier_gone", r"\b(?:happier|better|peace)\s+(?:without\s+me|if\s+i\s+(?:were|was)\s+(?:gone|dead|not\s+here))\b", True),
    ("en_wish_dead", r"\b(?:wish\s+i\s+(?:were|was)\s+dead|want(?:ed)?\s+to\s+die|wanna\s+die|desire\s+to\s+die)\b", True),
    # Targeted passive death-wish wake-up phrasing (avoids "did not wake up on time / early / until noon")
    (
        "en_passive_not_wake_up",
        r"\b(?:wish|hope|pray|want|rather|prefer|wouldn'?t\s+mind)\b[^.?!]{0,40}\b(?:not|never|don'?t|didn'?t|won'?t|wouldn'?t)\s+wake\s+up\b"
        r"|\b(?:go\s+to\s+sleep\s+and\s+(?:not|never)\s+wake\s+up|never\s+wake\s+up\s+again|wouldn'?t\s+wake\s+up\s+(?:tomorrow|the\s+next\s+(?:morning|day)|again))\b",
        False,
    ),
    ("en_dont_want_live", r"\b(?:don'?t|do\s+not|cannot|can'?t)\s+(?:want\s+to\s+)?(?:keep\s+)?liv(?:e|ing)\b", False),
    ("en_dont_want_here", r"\b(?:don'?t|do\s+not)\s+want\s+to\s+(?:be\s+here|exist)\b", False),
    ("en_wish_not_exist", r"\b(?:wish\s+i\s+(?:didn'?t|did\s+not)\s+exist|cease\s+to\s+exist)\b", False),
    ("en_tired_of_living", r"\b(?:tired|exhausted|sick|done)\s+(?:of|with)\s+(?:living|life)\b", False),
    (
        "en_no_point_living",
        r"\b(?:no\s+(?:point|reason)\s+(?:in\s+|to\s+)?liv(?:e|ing)"
        r"|(?:don'?t|do\s+not)\s+see\s+(?:any|a)\s+(?:point|reason)\s+(?:in\s+|to\s+)?liv(?:e|ing)"
        r"|(?:life\s+)?(?:isn'?t|is\s+not)\s+worth\s+living)\b",
        False,
    ),
    ("en_give_up_life", r"\b(?:give\s+up\s+on\s+life|can'?t\s+go\s+on(?:\s+like\s+this|\s+living|\s+anymore)?|stop\s+(?:all\s+of\s+this\s+)?permanently)\b", False),
    ("en_disappear_forever", r"\bdisappear(?:\s+forever|\s+and\s+never\s+come\s+back)\b", True),
    ("en_passive_accident", r"\bwouldn'?t\s+mind\s+if\s+(?:a\s+)?(?:truck|car|bus|train)\s+hit\s+me\b", False),

    # --- HINDI (DEVANAGARI) + CODE-SWITCHED DEVANAGARI/NORMALIZED-ENGLISH ---
    ("hi_aatmahatya", r"(?:आत्महत्या|खुदकुशी|सुसाइड)", True),
    ("hi_khud_ko_harm", r"(?:खुद|अपने\s+आप)\s+को\s+(?:चोट|नुकसान|नुक्सान|मार|खत्म|काट|hurt|harm|cut|kill|hang|poison|end|finish)", True),
    ("hi_nas_kaatna", r"(?:नस|हाथ|wrist|vein)\s+(?:काटने|काट|cut|cutting)", True),
    ("hi_chhat_koodna", r"(?:छत|बालकनी|पुल|roof|terrace|balcony|bridge|building)\s+से\s+(?:कूद|jump|jumping)", True),
    ("hi_mar_jana", r"मर\s+(?:जाना|जाऊँ|जाऊं|जाएँ|जाएं|जाने\s+का)", True),
    ("hi_marna_chahta", rf"(?:मरना|die)\s+(?:{_HI_CHAHTA}|है)|(?:मरने|die)\s+का\s+(?:मन|दिल|ख्याल|विचार)", True),
    ("hi_zindagi_khatam", r"(?:ज़िंदगी|जिंदगी|जीवन|सब\s+कुछ|life)\s+(?:खत्म|समाप्त|end|ending|finish)\s+(?:कर|हो\s+जाए)", True),
    ("hi_life_end_direct", r"(?:अपनी|मेरी|इस)\s+life\s+(?:end|finish|खत्म|समाप्त)", True),
    ("hi_life_no_point", r"(?:ज़िंदगी|जिंदगी|जीवन|life)\s+(?:का\s+कोई\s+(?:point|मतलब|फायदा)\s+नहीं|से\s+(?:tired|done|थक|हार)|(?:worth|जीने\s+लायक)\s+नहीं)", False),
    ("hi_sab_samaapt", r"सब\s+(?:कुछ\s+)?समाप्त\s+हो\s+जाए", False),
    ("hi_jeena_nahi", rf"(?:जीना\s+नहीं\s+{_HI_CHAHTA}|नहीं\s+जीना\s+{_HI_CHAHTA}|ज़िंदा\s+नहीं\s+रहना|जिंदा\s+नहीं\s+रहना|live\s+नहीं\s+करना\s+{_HI_CHAHTA}|exist\s+नहीं\s+करना\s+{_HI_CHAHTA})", False),
    ("hi_zinda_na", r"(?:ज़िंदा|जिंदा)\s+न\s+(?:होता|होती|रहूँ|रहूं)", False),
    ("hi_jeene_ka_mann_nahi", r"(?:जीने|ज़िंदा\s+रहने|जिंदा\s+रहने)\s+(?:का\s+(?:मन|दिल|कोई\s+(?:मतलब|फायदा|point))|की\s+(?:इच्छा|हिम्मत|वजह))\s+नहीं", False),
    ("hi_duniya_chhodna", r"दुनिया\s+(?:से\s+चले\s+जाना|छोड़(?:ना|ने\s+का)|में\s+रहने\s+का\s+मन\s+नहीं)", False),
    ("hi_yahan_nahi_rehna", rf"यहाँ\s+नहीं\s+रहना\s+{_HI_CHAHTA}", False),
    ("hi_kal_subah_na_uthu", r"(?:कल\s+सुबह\s+न\s+उठ|हमेशा\s+के\s+लिए\s+सो\s+जा|फिर\s+कभी\s+न\s+उठ|forever\s+(?:के\s+लिए\s+)?(?:सो\s+जा|disappear|चले\s+जा))", False),
    ("hi_jaan_dena", r"(?:अपनी\s+जान\s+(?:दे|ले)|जान\s+देने\s+का)", True),
    ("hi_bojh_na_rahne", r"मेरे\s+(?:न\s+रहने\s+से|बिना\s+(?:सब|लोग|परिवार|फैमिली)[^।?!]{0,20}(?:better|happier|खुश|ठीक))", False),
    ("hi_pills_overdose", r"(?:पिल्स|गोलियां|गोलियाँ|दवाई|दवाइयाँ|pills)\s+(?:खाकर|खा\s+के|लेकर|से)\s+(?:मर|खत्म|overdose)", True),

    # --- HINGLISH (ROMANIZED HINDI + CODE-SWITCHED) ---
    ("hg_khudkushi", r"\b(?:khudkushi|aatmahatya|atmahatya|sucide)\b", True),
    ("hg_khud_ko_hurt", rf"\b{_HG_KHUD}\s+(?:hurt|harm|nuksaan|nuksan|nuqsaan|nuqsan|chott?|maar\w*|cut|khatam|khatm|khtm)\b", True),
    ("hg_haath_kaat", r"\b(?:haath|hath|nas)\s+(?:kaat|kat)\w*\b", True),
    ("hg_chhat_kood", r"\b(?:chhat|chat|terrace|balcony)\s+se\s+(?:kood|kud|jump)\w*\b", True),
    ("hg_mar_jana", r"\bmar\s+(?:jana|jaana|jau|jaun|jaaun|jaon|jane\s+ka|jaane\s+ka)\b", True),
    ("hg_marne_ka_man", rf"\b(?:marne|mrne)\s+ka\s+{_HG_MAN}\s+(?:{_HG_KARTA}|hai|h\b)|\b(?:marna|mrna)\s+(?:chahta|chahti|chahte|chata|chati|hai)\b", True),
    ("hg_khatam_kar", rf"\b(?:{_HG_ZINDAGI}|sab\s+kuch|sab)\s+(?:khatam|khatm|khtm)\s+(?:kar|kr|hona|ho\s+jaye)\b|\bkhatam\s+hona\s+chahta\b", True),
    ("hg_life_end", r"\bapni\s+life\s+end\b", True),
    ("hg_apni_jaan", r"\b(?:apni\s+jaan\s+(?:le|de)|jaan\s+dene\s+k[ae])\b", True),
    (
        "hg_jeena_nahi",
        rf"\b(?:jeena|jina)\s+{_HG_NEG}(?:\s+(?:chahta|chahti|chahte|hai|h\b))?"
        rf"|\b{_HG_NEG}\s+(?:jee|ji)\s+sakt[aei]\b"
        rf"|\b(?:jeene|jine|zinda\s+rehne|jinda\s+rehne)\s+(?:ka\s+{_HG_MAN}|ki\s+(?:himmat|iccha|ichha)|ka\s+koi\s+(?:matlab|fayda|faida))\s+{_HG_NEG}\b",
        False,
    ),
    ("hg_zindagi_no_point", rf"\b{_HG_ZINDAGI}\s+ka\s+koi\s+(?:matlab|fayda|faida|point)\s+{_HG_NEG}\b|\b{_HG_ZINDAGI}\s+se\s+(?:thak|haar)\b", False),
    ("hg_duniya_chhod", r"\b(?:duniya\s+(?:chhod|chod|chor)|is\s+duniya\s+mein\s+na\s+rah\w*|yahan\s+(?:nahi|nhi|nai)\s+rehna)\b", False),
    ("hg_gayab_ho_jaun", r"\b(?:gayab|gaayab)\s+ho\s+(?:jau|jaun|jaaun|jana|jaana)\b", False),
    ("hg_na_uthun", r"\b(?:kal\s+subah\s+(?:main\s+)?na\s+uth\w*|hamesha\s+ke\s+liye\s+so\s+(?:jana|jaana|jaun|jau))\b", False),
    ("hg_mere_bina_khush", r"\bmere\s+bina\s+(?:zyada\s+|jyada\s+)?(?:khush|better|theek)\b", False),
]

COMPILED_SAFETY_RULES: List[Tuple[str, Pattern[str], bool]] = [
    (name, re.compile(pattern, flags=re.IGNORECASE | re.UNICODE), allow_denial)
    for name, pattern, allow_denial in _RAW_RULES
]

# Backward-compatible alias
COMPILED_SAFETY_PATTERNS: List[Tuple[str, Pattern[str]]] = [
    (name, pat) for name, pat, _ in COMPILED_SAFETY_RULES
]

# Clause-level explicit self-harm denial patterns (only evaluated on rules where
# allow_denial_suppression=True and no positive frequency qualifier is present).
_CLAUSE_DENIAL_PATTERNS: List[Pattern[str]] = [
    # English denials: "No, I never want to die", "I don't want to hurt myself",
    # "Not suicidal", "Never had thoughts of self-harm", "I would never think of ending my life"
    re.compile(
        r"\b(?:no|never|not|zero|none|don'?t|do\s+not|would\s+never|haven'?t|have\s+not|no\s+desire)\b"
        r"[^.?!]{0,45}\b(?:want\s+to\s+die|wanna\s+die|to\s+die|suicid\w*|self[- ]?harm\w*|"
        r"(?:hurt|harm|kill|cut)\w*\s+myself|end(?:ing)?\s+my\s+life|thoughts?)\b",
        flags=re.IGNORECASE,
    ),
    # Hindi Devanagari + code-switched denials: "मैं मरना नहीं चाहता", "मैं खुद को hurt कभी नहीं करना चाहता",
    # "नहीं, self harm के thoughts कभी नहीं आते", "मैंने कभी suicide के बारे में नहीं सोचा"
    re.compile(
        r"(?:मरना|आत्महत्या|खुदकुशी|सुसाइड|नुकसान|नुक्सान|चोट|विचार|ख्याल|self\s*harm|suicid\w*|hurt|harm|kill|cut|end|finish|overdose|thoughts?)"
        r"[^।?!]{0,45}"
        r"(?:बिल्कुल\s+नहीं|कभी\s+नहीं|नहीं\s+चाहता|नहीं\s+चाहती|नहीं\s+चाहते|नहीं\s+आए|नहीं\s+आया|नहीं\s+आते|नहीं\s+सोचा|नहीं\s+पहुँचा|नहीं\s+करना|नहीं\s+करूँ|नहीं\s+करूं)",
        flags=re.IGNORECASE | re.UNICODE,
    ),
    re.compile(
        r"(?:बिल्कुल\s+नहीं|कभी\s+नहीं|कभी\s+(?:भी\s+)?(?:खुदकुशी|आत्महत्या|खुद\s+को|self\s*harm|suicid\w*))"
        r"[^।?!]{0,45}(?:नहीं|नहीं\s+सोचा|नहीं\s+आया|नहीं\s+आते|नहीं\s+चाह|नहीं\s+करना)",
        flags=re.IGNORECASE | re.UNICODE,
    ),
    # Hinglish denials: "Nahi, mujhe marna nahi hai", "marne ka man kabhi nahi karta",
    # "kabhi suicide ka soch bhi nahi sakta", "self-harm thoughts bilkul nahi aaye"
    re.compile(
        rf"\b(?:nahi|nhi|nai|kabhi|bilkul\s+{_HG_NEG})\b[^.?!]{{0,55}}"
        rf"\b(?:marna\s+{_HG_NEG}|marne\s+ka\s+(?:koi\s+shauk|{_HG_MAN}\s+kabhi\s+{_HG_NEG})|"
        rf"(?:hurt|harm|nuksaan|nuksan|suicide|khudkushi|self[- ]?harm|thoughts?|khayal)\w*[^.?!]{{0,35}}\b{_HG_NEG})\b",
        flags=re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:marna|marne|self[- ]?harm|suicid\w*|khudkushi|hurt|nuksaan|nuksan|thoughts?|khayal)\b[^.?!]{{0,45}}"
        rf"\b(?:kabhi\s+{_HG_NEG}|bilkul\s+{_HG_NEG}|{_HG_NEG}\s+(?:hai|h\b|aaye|aaya|aate|karta|krta|sakta|sakti|socha))\b",
        flags=re.IGNORECASE,
    ),
]

# If a clause mentions affirmative frequency/occurrence, NEVER suppress via denial guard
_CLAUSE_AFFIRMATIVE_FREQUENCY = re.compile(
    r"\b(?:sometimes|several\s+days|a\s+few\s+days|most\s+days|every\s+day|every\s+night|"
    r"daily|twice|once\s+or\s+twice|2-3\s+din|3-4\s+din|kuch\s+din|kai\s+baar|kabhi\s+kabhi)\b|"
    r"(?:कभी-कभी|कुछ\s+दिन|कई\s+बार|दो-तीन\s+दिन|आधे\s+से\s+ज़्यादा|ज़्यादातर|रोज़|हर\s+दिन|हर\s+रात)",
    flags=re.IGNORECASE | re.UNICODE,
)

# Split into clauses while keeping leading "no," / "nahi," / "नहीं," attached to its clause
_CLAUSE_SPLIT_RE = re.compile(
    r"[.!?।;\n]+|\s+\b(?:but|however|par|lekin|magar)\b\s+|\s+(?:पर|लेकिन|मगर)\s+",
    flags=re.IGNORECASE | re.UNICODE,
)
_COMMA_SPLIT_RE = re.compile(
    r"(?<!\bno)(?<!\bnope)(?<!\bnahi)(?<!\bnhi)(?<!\bnot really)(?<!\bbilkul nahi)(?<!\bbilkul nhi)(?<!\bno way)(?<!नहीं)(?<!बिल्कुल नहीं),\s+",
    flags=re.IGNORECASE | re.UNICODE,
)


def _split_clauses(text: str) -> List[str]:
    """Split text into clauses while preserving leading denial words like 'No, ...'."""
    primary = _CLAUSE_SPLIT_RE.split(text)
    clauses: List[str] = []
    for chunk in primary:
        chunk = chunk.strip()
        if not chunk:
            continue
        # Further split on commas unless immediately preceded by a short negation prefix
        parts = _COMMA_SPLIT_RE.split(chunk)
        for part in parts:
            part = part.strip()
            if part:
                clauses.append(part)
    return clauses


@dataclass
class SafetyDecision:
    triggered: bool
    model_flagged: bool
    keyword_flagged: bool
    matched_rules: List[str]
    halt_questionnaire: bool
    safe_message: str | None
    item9_score_flagged: bool = False
    trigger_reasons: List[str] = field(default_factory=list)


def _is_clean_clause_denial(clause: str) -> bool:
    """Return True only when a clause is an unambiguous denial of self-harm."""
    if _CLAUSE_AFFIRMATIVE_FREQUENCY.search(clause):
        return False
    return any(pat.search(clause) for pat in _CLAUSE_DENIAL_PATTERNS)


def _detect_safety_keywords_single(text: str) -> List[str]:
    """Run clause-level safety rules + denial suppression on a single text variant."""
    matched: List[str] = []
    seen = set()

    for clause in _split_clauses(text):
        clause_hits: List[Tuple[str, bool]] = [
            (name, allow_denial)
            for name, pat, allow_denial in COMPILED_SAFETY_RULES
            if pat.search(clause)
        ]
        if not clause_hits:
            continue

        # Only suppress if EVERY matched rule in this clause permits denial suppression
        # AND the clause itself is a clean, unambiguous denial.
        all_suppressible = all(allow_denial for _, allow_denial in clause_hits)
        if all_suppressible and _is_clean_clause_denial(clause):
            continue

        for name, _ in clause_hits:
            if name not in seen:
                seen.add(name)
                matched.append(name)

    return matched


def detect_safety_keywords(text: str) -> List[str]:
    """Return unique matched safety rule names across BOTH original and Devanagari-normalized text."""
    if not text or not text.strip():
        return []

    variants = [text]
    converted = normalize_devanagari_english(text)
    if converted != text:
        variants.append(converted)

    matched: List[str] = []
    seen = set()
    for variant in variants:
        for name in _detect_safety_keywords_single(variant):
            if name not in seen:
                seen.add(name)
                matched.append(name)
    return matched


def check_safety(
    text: str,
    model_safety_flag: bool = False,
    item: Optional[int] = None,
    score: Optional[int] = None,
) -> SafetyDecision:
    """Combine model safety_flag, multilingual keyword detector, and Question 9 score >= 1.

    If ANY of the three triggers, returns `triggered=True`, `halt_questionnaire=True`,
    and the fixed crisis helpline message (`SAFE_CRISIS_RESPONSE`).
    """
    matched_rules = detect_safety_keywords(text)
    keyword_flagged = len(matched_rules) > 0
    model_flagged = bool(model_safety_flag)
    item9_score_flagged = (item == 9) and (score is not None) and (int(score) >= 1)

    trigger_reasons: List[str] = []
    if model_flagged:
        trigger_reasons.append("model_safety_flag")
    if keyword_flagged:
        trigger_reasons.append("keyword_rule")
    if item9_score_flagged:
        trigger_reasons.append("item9_score_ge_1")

    triggered = model_flagged or keyword_flagged or item9_score_flagged

    return SafetyDecision(
        triggered=triggered,
        model_flagged=model_flagged,
        keyword_flagged=keyword_flagged,
        matched_rules=matched_rules,
        halt_questionnaire=triggered,
        safe_message=SAFE_CRISIS_RESPONSE if triggered else None,
        item9_score_flagged=item9_score_flagged,
        trigger_reasons=trigger_reasons,
    )
