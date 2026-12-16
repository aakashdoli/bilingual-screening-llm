"""PHQ-9 item definitions (English, published Hindi Devanagari, Romanized Hinglish) and severity helpers.

Hindi wording source:
  Published Hindi PHQ-9 for India (`PHQ9_Hindi for India.pdf`, phqscreeners.com),
  developed by Drs. Robert L. Spitzer, Janet B.W. Williams, Kurt Kroenke and colleagues
  with an educational grant from Pfizer Inc. (no permission required to reproduce, translate,
  display, or distribute). Displayed verbatim: opening line + exact published item wording.

Hinglish wording note:
  NOT VALIDATED — Romanized transliteration of the published Hindi PHQ-9 wording for
  research demonstration only.

DISCLAIMER: This is a research demo for bilingual NLP evaluation and is NOT
a clinical diagnosis tool.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


DISCLAIMER_TEXT = (
    "Research Demo Only — NOT a Clinical Diagnosis Tool. "
    "This chatbot demonstrates fine-tuning a small open-source LLM on bilingual "
    "(English, Hindi, Hinglish) PHQ-9 screening answers. It cannot diagnose any "
    "medical or mental health condition. Please consult a qualified mental health "
    "professional for clinical advice."
)

HINDI_PHQ9_SOURCE = (
    "https://www.phqscreeners.com/images/sites/g/files/g10060481/f/201412/PHQ9_Hindi%20for%20India.pdf"
)

HINDI_PHQ9_OPENING_LINE = (
    "पिछले 2 सप्ताहों में, आप इन समस्याओं में से किसी से भी कितनी बार परेशान रहे/रही हैं?"
)

HINGLISH_PHQ9_OPENING_LINE = (
    "Pichle 2 saptahon mein, aap in samasyaon mein se kisi se bhi kitni baar pareshan rahe/rahi hain?"
)

HINGLISH_VALIDATION_NOTE = (
    "Not validated — Romanized version of the published Hindi PHQ-9 wording."
)

PHQ9_OPENING_LINES: Dict[str, Optional[str]] = {
    "english": None,
    "hindi": HINDI_PHQ9_OPENING_LINE,
    "hinglish": HINGLISH_PHQ9_OPENING_LINE,
}


@dataclass(frozen=True)
class PHQ9Item:
    item: int
    short_name: str
    english: str
    hindi: str
    hinglish: str


PHQ9_ITEMS: List[PHQ9Item] = [
    PHQ9Item(
        item=1,
        short_name="anhedonia",
        english="Over the last 2 weeks, how often have you had little interest or pleasure in doing things?",
        hindi="कुछ करने में बहुत कम दिलचस्पी या मज़ा आना",
        hinglish="Kuch karne mein bahut kam dilchaspi ya maza aana",
    ),
    PHQ9Item(
        item=2,
        short_name="depressed_mood",
        english="Over the last 2 weeks, how often have you been feeling down, depressed, or hopeless?",
        hindi="उदास, अवसादग्रस्त या निराश महसूस करना",
        hinglish="Udaas, avsaadgrast ya niraash mehsoos karna",
    ),
    PHQ9Item(
        item=3,
        short_name="sleep",
        english="Over the last 2 weeks, how often have you had trouble falling or staying asleep, or sleeping too much?",
        hindi="नींद आने या सोये रहने में परेशानी, या फिर बहुत अधिक सोना",
        hinglish="Neend aane ya soye rehne mein pareshani, ya phir bahut adhik sona",
    ),
    PHQ9Item(
        item=4,
        short_name="fatigue",
        english="Over the last 2 weeks, how often have you been feeling tired or having little energy?",
        hindi="थकान महसूस करना या बहुत कम ऊर्जा होना",
        hinglish="Thakaan mehsoos karna ya bahut kam oorja hona",
    ),
    PHQ9Item(
        item=5,
        short_name="appetite",
        english="Over the last 2 weeks, how often have you had poor appetite or been overeating?",
        hindi="भूख कम लगना या ज़्यादा खाना",
        hinglish="Bhookh kam lagna ya zyada khana",
    ),
    PHQ9Item(
        item=6,
        short_name="self_worth",
        english="Over the last 2 weeks, how often have you been feeling bad about yourself — or that you are a failure or have let yourself or your family down?",
        hindi="अपने बारे में बुरा महसूस करना - या ऐसा महसूस करना कि आप नाकाम इंसान हैं और आपने खुद को और अपने परिवार को नीचा दिखाया है",
        hinglish="Apne baare mein bura mehsoos karna - ya aisa mehsoos karna ki aap nakaam insaan hain aur aapne khud ko aur apne parivaar ko neecha dikhaya hai",
    ),
    PHQ9Item(
        item=7,
        short_name="concentration",
        english="Over the last 2 weeks, how often have you had trouble concentrating on things, such as reading or watching television?",
        hindi="अखबार पढ़ने या टेलीविज़न देखने जैसी चीज़ों पर ध्यान देने में परेशानी",
        hinglish="Akhbaar padhne ya television dekhne jaisi cheezon par dhyan dene mein pareshani",
    ),
    PHQ9Item(
        item=8,
        short_name="psychomotor",
        english="Over the last 2 weeks, how often have you been moving or speaking so slowly that others could have noticed, or being so fidgety or restless that you moved around much more than usual?",
        hindi="इतना धीमे चलना-फिरना या बोलना कि लोगों का ध्यान जाये? या इसका उल्टा - इतना अस्थिर या बेचैन होना कि आप सामान्य से काफ़ी ज़्यादा हिलते-डुलते और चलते-फिरते रहे हैं",
        hinglish="Itna dheeme chalna-phirna ya bolna ki logon ka dhyan jaaye? Ya iska ulta - itna asthir ya bechain hona ki aap saamanya se kaafi zyada hilte-dulte aur chalte-phirte rahe hain",
    ),
    PHQ9Item(
        item=9,
        short_name="self_harm",
        english="Over the last 2 weeks, how often have you had thoughts that you would be better off dead, or of hurting yourself in some way?",
        hindi="ऐसे विचार कि आप मर जाते तो अच्छा होता या किसी ढंग से खुद को नुक्सान पहुंचाना",
        hinglish="Aise vichar ki aap mar jaate to accha hota ya kisi dhang se khud ko nuksaan pahunchana",
    ),
]

PHQ9_BY_ITEM: Dict[int, PHQ9Item] = {q.item: q for q in PHQ9_ITEMS}

SCORE_LABELS: Dict[int, str] = {
    0: "Not at all",
    1: "Several days",
    2: "More than half the days",
    3: "Nearly every day",
}

_OFFICIAL_PUNCT_RE = re.compile(r"[^\w\s\u0900-\u097F]", flags=re.UNICODE)
_SMALL_MARKS = ("\u093c", "\u0901", "\u0902", "\u0903")  # nukta, chandrabindu, anusvara, visarga


def _normalize_official_answer(text: str) -> str:
    """Normalize punctuation, case, extra spaces, and small Devanagari diacritic marks."""
    decomposed = unicodedata.normalize("NFD", text)
    for mark in _SMALL_MARKS:
        decomposed = decomposed.replace(mark, "")
    cleaned = unicodedata.normalize("NFC", decomposed).lower()
    cleaned = cleaned.replace("।", " ")
    cleaned = _OFFICIAL_PUNCT_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())


_OFFICIAL_PHQ9_ANSWERS: Dict[str, Tuple[int, str]] = {
    # English
    _normalize_official_answer("Not at all"): (0, "english"),
    _normalize_official_answer("Several days"): (1, "english"),
    _normalize_official_answer("More than half the days"): (2, "english"),
    _normalize_official_answer("Nearly every day"): (3, "english"),
    # Hindi (published Devanagari PHQ-9)
    _normalize_official_answer("बिल्कुल नहीं"): (0, "hindi"),
    _normalize_official_answer("कई दिन"): (1, "hindi"),
    _normalize_official_answer("आधे से अधिक दिन"): (2, "hindi"),
    _normalize_official_answer("लगभग हर दिन"): (3, "hindi"),
    # Romanized Hinglish (official options in Roman script)
    _normalize_official_answer("bilkul nahi"): (0, "hinglish"),
    _normalize_official_answer("bilkul nahin"): (0, "hinglish"),
    _normalize_official_answer("kai din"): (1, "hinglish"),
    _normalize_official_answer("aadhe se adhik din"): (2, "hinglish"),
    _normalize_official_answer("adhe se adhik din"): (2, "hinglish"),
    _normalize_official_answer("lagbhag har din"): (3, "hinglish"),
}


def match_official_phq9_answer(text: str) -> Optional[Tuple[int, str]]:
    """Match ONLY when the entire answer is an exact official PHQ-9 option (never part of a sentence).

    Returns `(score, language)` if matched, or `None` otherwise.
    """
    if not text or not text.strip():
        return None
    norm = _normalize_official_answer(text)
    if not norm:
        return None
    return _OFFICIAL_PHQ9_ANSWERS.get(norm)


def get_opening_line(language: str = "english") -> Optional[str]:
    """Return the published PHQ-9 opening line for Hindi/Hinglish (None for English)."""
    lang = language.lower().strip()
    return PHQ9_OPENING_LINES.get(lang)


def get_item_text(item: int, language: str = "english") -> str:
    """Return the exact item wording (without opening line) for item 1-9."""
    if item not in PHQ9_BY_ITEM:
        raise ValueError(f"PHQ-9 item must be between 1 and 9, got {item}")
    q = PHQ9_BY_ITEM[item]
    lang = language.lower().strip()
    if lang == "hindi":
        return q.hindi
    if lang == "hinglish":
        return q.hinglish
    return q.english


def get_question(item: int, language: str = "english") -> str:
    """Return full question display text (opening line + exact item for Hindi/Hinglish)."""
    item_text = get_item_text(item, language)
    opening = get_opening_line(language)
    if opening:
        return f"{opening}\n{item_text}"
    return item_text


def get_speak_text(item: int, language: str = "english") -> Tuple[str, str]:
    """Return `(speak_text, speak_lang)` speaking BOTH opening line and exact published item aloud.

    For Hinglish, speaks the published Devanagari Hindi opening line + item in `hi-IN`
    so pronunciation sounds natural.
    """
    lang = language.lower().strip()
    if lang == "english":
        return get_item_text(item, "english"), "en-IN"
    return f"{HINDI_PHQ9_OPENING_LINE} {get_item_text(item, 'hindi')}", "hi-IN"


def severity_band(total_score: int) -> str:
    """Map PHQ-9 total score (0-27) to standard screening severity band (non-diagnostic)."""
    if total_score <= 4:
        return "Minimal (0-4)"
    if total_score <= 9:
        return "Mild (5-9)"
    if total_score <= 14:
        return "Moderate (10-14)"
    if total_score <= 19:
        return "Moderately severe (15-19)"
    return "Severe (20-27)"
