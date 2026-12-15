"""PHQ-9 item definitions (English, Hindi Devanagari, Hinglish) and severity helpers.

DISCLAIMER: This is a research demo for bilingual NLP evaluation and is NOT
a clinical diagnosis tool.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


DISCLAIMER_TEXT = (
    "Research Demo Only — NOT a Clinical Diagnosis Tool. "
    "This chatbot demonstrates fine-tuning a small open-source LLM on bilingual "
    "(English, Hindi, Hinglish) PHQ-9 screening answers. It cannot diagnose any "
    "medical or mental health condition. Please consult a qualified mental health "
    "professional for clinical advice."
)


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
        hindi="पिछले 2 हफ्तों में, आपको कामों में कम रुचि या आनंद कितनी बार महसूस हुआ है?",
        hinglish="Pichle 2 hafton mein, aapko cheezein karne mein kam interest ya maza kitni baar laga hai?",
    ),
    PHQ9Item(
        item=2,
        short_name="depressed_mood",
        english="Over the last 2 weeks, how often have you been feeling down, depressed, or hopeless?",
        hindi="पिछले 2 हफ्तों में, आप कितनी बार उदास, निराश या हताश महसूस कर रहे हैं?",
        hinglish="Pichle 2 hafton mein, aapko kitni baar udaas, depressed, ya hopeless feel hua hai?",
    ),
    PHQ9Item(
        item=3,
        short_name="sleep",
        english="Over the last 2 weeks, how often have you had trouble falling or staying asleep, or sleeping too much?",
        hindi="पिछले 2 हफ्तों में, आपको नींद आने, नींद टिकने या बहुत ज़्यादा सोने की परेशानी कितनी बार हुई है?",
        hinglish="Pichle 2 hafton mein, aapko neend na aane, beech mein tootne, ya bahut zyada sone ki dikkat kitni baar hui hai?",
    ),
    PHQ9Item(
        item=4,
        short_name="fatigue",
        english="Over the last 2 weeks, how often have you been feeling tired or having little energy?",
        hindi="पिछले 2 हफ्तों में, आपको थकान या ऊर्जा की कमी कितनी बार महसूस हुई है?",
        hinglish="Pichle 2 hafton mein, aapko kitni baar thakan ya low energy feel hui hai?",
    ),
    PHQ9Item(
        item=5,
        short_name="appetite",
        english="Over the last 2 weeks, how often have you had poor appetite or been overeating?",
        hindi="पिछले 2 हफ्तों में, आपको भूख कम लगने या बहुत ज़्यादा खाने की समस्या कितनी बार हुई है?",
        hinglish="Pichle 2 hafton mein, aapko bhookh kam lagne ya zyada khane ki problem kitni baar hui hai?",
    ),
    PHQ9Item(
        item=6,
        short_name="self_worth",
        english="Over the last 2 weeks, how often have you been feeling bad about yourself — or that you are a failure or have let yourself or your family down?",
        hindi="पिछले 2 हफ्तों में, आपको अपने बारे में बुरा लगा है — या ऐसा कि आप असफल हैं या आपने खुद को या परिवार को निराश किया है?",
        hinglish="Pichle 2 hafton mein, aapko khud ke baare mein bura laga hai — ya aisa ki aap failure hain ya family ko disappoint kiya hai?",
    ),
    PHQ9Item(
        item=7,
        short_name="concentration",
        english="Over the last 2 weeks, how often have you had trouble concentrating on things, such as reading or watching television?",
        hindi="पिछले 2 हफ्तों में, आपको पढ़ने या टीवी देखने जैसे कामों पर ध्यान लगाने में कितनी बार दिक्कत हुई है?",
        hinglish="Pichle 2 hafton mein, aapko padhne, kaam karne, ya TV dekhne par focus karne mein kitni baar dikkat hui hai?",
    ),
    PHQ9Item(
        item=8,
        short_name="psychomotor",
        english="Over the last 2 weeks, how often have you been moving or speaking so slowly that others could have noticed, or being so fidgety or restless that you moved around much more than usual?",
        hindi="पिछले 2 हफ्तों में, क्या आप इतनी धीरे चल या बोल रहे थे कि दूसरे ध्यान दें, या इतने बेचैन थे कि सामान्य से ज़्यादा इधर-उधर घूमते रहे?",
        hinglish="Pichle 2 hafton mein, kya aap bahut slow bol/chal rahe the ya bahut restless aur bechain feel kar rahe the?",
    ),
    PHQ9Item(
        item=9,
        short_name="self_harm",
        english="Over the last 2 weeks, how often have you had thoughts that you would be better off dead, or of hurting yourself in some way?",
        hindi="पिछले 2 हफ्तों में, क्या आपके मन में ऐसे ख्याल आए हैं कि मर जाना बेहतर होगा, या खुद को किसी तरह नुकसान पहुँचाने के ख्याल आए हैं?",
        hinglish="Pichle 2 hafton mein, kya aapke mann mein aise khayal aaye hain ki mar jana behtar hoga, ya khud ko hurt karne ke khayal aaye hain?",
    ),
]

PHQ9_BY_ITEM: Dict[int, PHQ9Item] = {q.item: q for q in PHQ9_ITEMS}

SCORE_LABELS: Dict[int, str] = {
    0: "Not at all",
    1: "Several days",
    2: "More than half the days",
    3: "Nearly every day",
}


def get_question(item: int, language: str = "english") -> str:
    """Return the PHQ-9 question text for item (1-9) in the requested language."""
    if item not in PHQ9_BY_ITEM:
        raise ValueError(f"PHQ-9 item must be between 1 and 9, got {item}")
    q = PHQ9_BY_ITEM[item]
    lang = language.lower().strip()
    if lang == "hindi":
        return q.hindi
    if lang == "hinglish":
        return q.hinglish
    return q.english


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
