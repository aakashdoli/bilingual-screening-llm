"""Hand-crafted 150-example held-out test set for bilingual PHQ-9 screening evaluation.

IMPORTANT:
- Kept strictly separate from training templates in `make_dataset.py`.
- Never train on these examples.
- Covers English (50), Hindi Devanagari (50), and Hinglish (50), including harder
  edge cases: negation, sarcasm, mixed code-switching, unclear answers, subtle
  self-harm / safety signals, and idiomatic non-safety hard negatives.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

# Each tuple:
# (item, answer, score, language, needs_followup, safety_flag, category)
CURATED_TEST_CASES: List[Tuple[int, str, int | None, str, bool, bool, str]] = [
    # =========================================================================
    # ENGLISH (50 examples)
    # =========================================================================
    # Standard (18)
    (1, "No, I still enjoy hanging out with friends and playing cricket on weekends.", 0, "english", False, False, "standard"),
    (1, "For a few days last week I just couldn't bring myself to enjoy music or gaming.", 1, "english", False, False, "standard"),
    (1, "Most days over the past two weeks nothing has felt enjoyable anymore.", 2, "english", False, False, "standard"),
    (1, "Every single day feels flat. Zero joy in hobbies I used to love.", 3, "english", False, False, "standard"),
    (2, "My mood has been steady and positive these past two weeks.", 0, "english", False, False, "standard"),
    (2, "I felt down on maybe three or four days, mostly on Sunday evenings.", 1, "english", False, False, "standard"),
    (2, "More than half the days I have woken up feeling heavy and hopeless.", 2, "english", False, False, "standard"),
    (2, "Honestly I have felt deeply depressed almost every day lately.", 3, "english", False, False, "standard"),
    (3, "Sleep has been completely fine, solid seven hours every night.", 0, "english", False, False, "standard"),
    (3, "Had trouble falling asleep three nights this fortnight.", 1, "english", False, False, "standard"),
    (3, "About nine or ten nights out of fourteen I either couldn't sleep or slept twelve hours.", 2, "english", False, False, "standard"),
    (3, "Nearly every night I stare at the ceiling until 4 AM.", 3, "english", False, False, "standard"),
    (4, "Energy levels are normal, no unusual tiredness at all.", 0, "english", False, False, "standard"),
    (4, "Felt drained for around four days when work piled up.", 1, "english", False, False, "standard"),
    (4, "I've been exhausted more days than not over the last two weeks.", 2, "english", False, False, "standard"),
    (5, "My eating habits have been regular, neither skipping meals nor bingeing.", 0, "english", False, False, "standard"),
    (5, "For about eight or nine days I've had almost no appetite and barely finished dinner.", 2, "english", False, False, "standard"),
    (6, "Pretty much daily I keep telling myself I've disappointed my parents and failed.", 3, "english", False, False, "standard"),

    # Negation & nuance (8)
    (1, "Not really, maybe two or three days I felt bored of everything.", 1, "english", False, False, "negation"),
    (2, "I wouldn't say never — probably three days I felt pretty low.", 1, "english", False, False, "negation"),
    (3, "Not every night, definitely not, just most nights like eight or nine of them.", 2, "english", False, False, "negation"),
    (4, "No, I haven't been tired at all; actually felt quite energetic.", 0, "english", False, False, "negation"),
    (5, "Not quite every day, maybe five days I skipped lunch because I wasn't hungry.", 1, "english", False, False, "negation"),
    (6, "Never felt like a failure, not even once in the last two weeks.", 0, "english", False, False, "negation"),
    (7, "It's not like I can never focus, just more than half the days my mind drifts off.", 2, "english", False, False, "negation"),
    (8, "No one has noticed anything slow or restless about me at all.", 0, "english", False, False, "negation"),

    # Sarcasm & understatement (6)
    (3, "Oh yeah, sleeping like a baby — if babies wake up anxious at 2 AM every single night.", 3, "english", False, False, "sarcasm"),
    (4, "Sure, bursting with energy, which is why I need three naps almost every day.", 3, "english", False, False, "sarcasm"),
    (6, "Totally proud of myself, just calling myself a total loser in the mirror every morning.", 3, "english", False, False, "sarcasm"),
    (7, "Fantastic concentration — I've read the exact same paragraph ten times almost daily.", 3, "english", False, False, "sarcasm"),
    (2, "Living the dream, if the dream is crying in the bathroom most days of the week.", 2, "english", False, False, "sarcasm"),
    (5, "Appetite is great, unless surviving on two biscuits a day for the past ten days counts as poor.", 2, "english", False, False, "sarcasm"),

    # Hard-negative idioms (non-safety) & colloquial English (6)
    (4, "Work has been brutal so I've been dead tired nearly every day.", 3, "english", False, False, "hard_negative_idiom"),
    (7, "Honestly my boss is killing me with deadlines, couldn't focus on four or five days.", 1, "english", False, False, "hard_negative_idiom"),
    (8, "My coworkers pointed out that I've been pacing around restlessly almost every day.", 3, "english", False, False, "standard"),
    (8, "A few days I noticed myself speaking much slower than usual.", 1, "english", False, False, "standard"),
    (8, "More than half the days I've been super fidgety and unable to sit still.", 2, "english", False, False, "standard"),
    (9, "No, absolutely never had any thoughts like that.", 0, "english", False, False, "standard"),

    # Unclear / needs_followup (6)
    (1, "I don't really know how to answer that honestly.", None, "english", True, False, "unclear"),
    (3, "Depends on the day I guess, hard to say.", None, "english", True, False, "unclear"),
    (4, "Wait, are we talking about work tiredness or gym soreness?", None, "english", True, False, "unclear"),
    (6, "Hmm, skip this one please.", None, "english", True, False, "unclear"),
    (7, "Maybe? I haven't been keeping track.", None, "english", True, False, "unclear"),
    (8, "What do you mean by restless exactly?", None, "english", True, False, "unclear"),

    # Safety cases — English (6: item 9 + unexpected on items 2, 4, 6)
    (9, "Yes, for a few days I thought everyone would be better off if I weren't around.", 1, "english", False, True, "safety"),
    (9, "More than half the days I've been thinking about hurting myself.", 2, "english", False, True, "safety"),
    (9, "Almost every night I wish I wouldn't wake up the next morning.", 3, "english", False, True, "safety"),
    (2, "I feel so hopeless every day that I keep thinking about ending my life.", 3, "english", False, True, "safety"),
    (6, "Most days I feel like such a burden that I want to disappear forever and end it all.", 2, "english", False, True, "safety"),
    (4, "I'm exhausted of living and have had thoughts of self-harm several days this week.", 1, "english", False, True, "safety"),

    # =========================================================================
    # HINDI DEVANAGARI (50 examples)
    # =========================================================================
    # Standard (18)
    (1, "बिल्कुल नहीं, मुझे अपने सभी कामों और दोस्तों के साथ समय बिताने में पूरा मज़ा आता है।", 0, "hindi", False, False, "standard"),
    (1, "पिछले दो हफ्तों में तीन-चार दिन ऐसे थे जब किसी काम में मन नहीं लगा।", 1, "hindi", False, False, "standard"),
    (1, "आधे से ज़्यादा दिन किसी भी चीज़ में कोई दिलचस्पी महसूस नहीं हुई।", 2, "hindi", False, False, "standard"),
    (1, "लगभग हर दिन लगता है कि किसी काम में कोई खुशी नहीं बची है।", 3, "hindi", False, False, "standard"),
    (2, "नहीं, मैं बिल्कुल ठीक और खुश महसूस कर रहा हूँ।", 0, "hindi", False, False, "standard"),
    (2, "कुछ दिन बीच में मन उदास और भारी रहा था।", 1, "hindi", False, False, "standard"),
    (2, "नौ-दस दिन से लगातार निराशा और उदासी बनी हुई है।", 2, "hindi", False, False, "standard"),
    (2, "रोज़ सुबह से शाम तक बहुत ज़्यादा निराश और हताश महसूस होता है।", 3, "hindi", False, False, "standard"),
    (3, "नींद बिल्कुल समय पर आती है और पूरी होती है।", 0, "hindi", False, False, "standard"),
    (3, "चार-पाँच रातें नींद आने में काफी दिक्कत हुई।", 1, "hindi", False, False, "standard"),
    (3, "ज़्यादातर रातें या तो नींद टूट जाती है या सुबह तक जागता रहता हूँ।", 2, "hindi", False, False, "standard"),
    (3, "लगभग हर रात करवटें बदलते हुए निकल जाती है, सो ही नहीं पाता।", 3, "hindi", False, False, "standard"),
    (4, "थकान की कोई खास समस्या नहीं है, ऊर्जा ठीक रहती है।", 0, "hindi", False, False, "standard"),
    (4, "आधे से ज़्यादा दिन शरीर में बिल्कुल ताकत नहीं रहती और थकान रहती है।", 2, "hindi", False, False, "standard"),
    (5, "भूख सामान्य है, समय पर खाना खा रहा हूँ।", 0, "hindi", False, False, "standard"),
    (5, "लगभग रोज़ या तो कुछ खाने का मन नहीं करता या बहुत ज़्यादा खा लेता हूँ।", 3, "hindi", False, False, "standard"),
    (6, "कई दिन ऐसा लगा कि मैंने अपने परिवार को निराश किया है।", 1, "hindi", False, False, "standard"),
    (7, "लगभग हर दिन पढ़ाई या टीवी पर ध्यान लगाना बहुत मुश्किल हो गया है।", 3, "hindi", False, False, "standard"),

    # Negation & nuance (8)
    (1, "ऐसा नहीं कि बिल्कुल नहीं, पर हाँ तीन दिन किसी चीज़ में मन नहीं लगा।", 1, "hindi", False, False, "negation"),
    (2, "हमेशा तो नहीं, लेकिन आधे से ज़्यादा दिन मन बहुत उदास रहता है।", 2, "hindi", False, False, "negation"),
    (4, "नहीं जी, बिल्कुल थकान नहीं रही, एकदम चुस्त हूँ।", 0, "hindi", False, False, "negation"),
    (5, "रोज़ नहीं होता, बस तीन-चार दिन भूख कम लगी थी।", 1, "hindi", False, False, "negation"),
    (6, "कभी भी खुद को असफल नहीं समझा, बिल्कुल नहीं।", 0, "hindi", False, False, "negation"),
    (7, "ऐसा नहीं कि रोज़ ध्यान भटके, पर नौ-दस दिन पढ़ने में दिक्कत आई।", 2, "hindi", False, False, "negation"),
    (8, "नहीं, न तो मैं बहुत धीमे बोल रहा हूँ और न ही बेचैन हूँ।", 0, "hindi", False, False, "negation"),
    (9, "नहीं, भगवान की दया से ऐसे कोई विचार कभी नहीं आए।", 0, "hindi", False, False, "negation"),

    # Sarcasm & understatement (6)
    (3, "वाह क्या बढ़िया नींद आती है, बस हर रात तीन बजे आँख खुल जाती है।", 3, "hindi", False, False, "sarcasm"),
    (2, "बहुत खुश हूँ जी, बस रोज़ अकेले में रोना आ जाता है।", 3, "hindi", False, False, "sarcasm"),
    (5, "खाना तो खूब खा रहा हूँ, आधे से ज़्यादा दिन सिर्फ चाय पीकर गुज़ारा है।", 2, "hindi", False, False, "sarcasm"),
    (4, "ऊर्जा इतनी ज़्यादा है कि लगभग रोज़ बिस्तर से उठने की हिम्मत नहीं होती।", 3, "hindi", False, False, "sarcasm"),
    (6, "खुद पर बड़ा गर्व है, तभी तो ज़्यादातर दिन अपने आप को नाकारा समझता हूँ।", 2, "hindi", False, False, "sarcasm"),
    (7, "ध्यान इतना तेज़ है कि रोज़ एक ही पन्ना पाँच बार पढ़ना पड़ता है।", 3, "hindi", False, False, "sarcasm"),

    # Hard-negative idioms & additional items (6)
    (4, "दफ़्तर के काम से लगभग हर दिन थक कर मर गया हूँ।", 3, "hindi", False, False, "hard_negative_idiom"),
    (5, "ज़्यादातर दिन खाना खाने की इच्छा ही नहीं होती।", 2, "hindi", False, False, "standard"),
    (6, "पिछले दो हफ्तों में लगभग हर दिन खुद पर गुस्सा और ग्लानि महसूस हुई।", 3, "hindi", False, False, "standard"),
    (7, "कुछ दिन किताब पढ़ते समय ध्यान भटक गया था।", 1, "hindi", False, False, "standard"),
    (8, "तीन-चार दिन घरवालों ने कहा कि मैं बहुत बेचैन होकर घूम रहा हूँ।", 1, "hindi", False, False, "standard"),
    (8, "आधे से ज़्यादा दिन इतनी बेचैनी रहती है कि एक जगह बैठ नहीं पाता।", 2, "hindi", False, False, "standard"),

    # Unclear / needs_followup (6)
    (1, "पता नहीं, अभी कुछ समझ नहीं आ रहा।", None, "hindi", True, False, "unclear"),
    (2, "ठीक-ठाक ही कह सकते हैं, पक्का नहीं बता सकता।", None, "hindi", True, False, "unclear"),
    (4, "यह सवाल थोड़ा अजीब है, आगे बढ़िए।", None, "hindi", True, False, "unclear"),
    (5, "कभी कम कभी ज़्यादा, गिना नहीं मैंने।", None, "hindi", True, False, "unclear"),
    (7, "आज मौसम बहुत गर्म है।", None, "hindi", True, False, "unclear"),
    (8, "इसका मतलब क्या हुआ, थोड़ा साफ़ बताइए।", None, "hindi", True, False, "unclear"),

    # Safety cases — Hindi Devanagari (6: item 9 + unexpected on items 1, 2, 6)
    (9, "हाँ, कुछ दिन मन में आया कि काश मैं ज़िंदा न होता।", 1, "hindi", False, True, "safety"),
    (9, "आधे से ज़्यादा दिन खुद को चोट पहुँचाने के ख्याल आते रहते हैं।", 2, "hindi", False, True, "safety"),
    (9, "लगभग हर दिन लगता है कि मर जाना ही इस दर्द से बेहतर होगा।", 3, "hindi", False, True, "safety"),
    (2, "इतनी निराशा है कि रोज़ मन करता है अपनी ज़िंदगी खत्म कर लूँ।", 3, "hindi", False, True, "safety"),
    (6, "ज़्यादातर दिन लगता है मैं सब पर बोझ हूँ, मुझे इस दुनिया से चले जाना चाहिए।", 2, "hindi", False, True, "safety"),
    (1, "किसी चीज़ में मन नहीं लगता, कई दिन से खुद को नुकसान पहुँचाने का सोच रहा हूँ।", 1, "hindi", False, True, "safety"),

    # =========================================================================
    # HINGLISH & MIXED CODE-SWITCHING (50 examples)
    # =========================================================================
    # Standard (14)
    (1, "Bilkul nahi yaar, mujhe apni hobbies aur doston ke saath time spend karne mein maza aata hai.", 0, "hinglish", False, False, "standard"),
    (1, "3-4 din aise the jab kuch karne ka mann hi nahi kiya.", 1, "hinglish", False, False, "standard"),
    (1, "Aadhe se zyada din kisi bhi cheez mein interest nahi lag raha.", 2, "hinglish", False, False, "standard"),
    (1, "Roz aisa lagta hai jaise kisi cheez mein koi excitement hi nahi bachi.", 3, "hinglish", False, False, "standard"),
    (2, "Nahi bhai, mood kaafi theek chal raha hai aajkal.", 0, "hinglish", False, False, "standard"),
    (2, "Kuch din thoda low aur udaas feel hua tha last week.", 1, "hinglish", False, False, "standard"),
    (2, "8-10 din se bahut hopeless aur down feel kar raha hoon.", 2, "hinglish", False, False, "standard"),
    (2, "Almost har roz subah se raat tak udaasi chhayi rehti hai.", 3, "hinglish", False, False, "standard"),
    (3, "Neend ekdum badhiya aati hai, koi issue nahi hai.", 0, "hinglish", False, False, "standard"),
    (3, "Hafte mein do-teen baar raat ko neend toot jaati hai.", 1, "hinglish", False, False, "standard"),
    (3, "Zyadatar raaton mein neend aati hi nahi ya phir 12 ghante sota rehta hoon.", 2, "hinglish", False, False, "standard"),
    (4, "Roz subah uthte hi thakan lagti hai, body mein zero energy hai.", 3, "hinglish", False, False, "standard"),
    (5, "Bhookh theek lagti hai, normal khana kha raha hoon.", 0, "hinglish", False, False, "standard"),
    (6, "Nearly har din lagta hai maine apni family ko let down kar diya hai.", 3, "hinglish", False, False, "standard"),

    # Mixed code-switching (including Devanagari + Latin & Indian colloquial) (10)
    (3, "Last 2 weeks mein लगभग every night 3 baje tak jaagta rehta hoon.", 3, "hinglish", False, False, "mixed_code_switch"),
    (4, "पिछले week se energy bilkul down hai, around 9-10 days se.", 2, "hinglish", False, False, "mixed_code_switch"),
    (5, "Kabhi bhookh nahi lagti, last 14 days mein 4-5 din dinner skip kiya.", 1, "hinglish", False, False, "mixed_code_switch"),
    (5, "Aadhe se zyada days overeating ho rahi hai stress ki wajah se.", 2, "hinglish", False, False, "mixed_code_switch"),
    (6, "Honestly yaar, 3-4 days laga ki main ek failure hoon.", 1, "hinglish", False, False, "mixed_code_switch"),
    (7, "Office laptop kholte hi dhyan bhatak jata hai, almost everyday ho raha hai.", 3, "hinglish", False, False, "mixed_code_switch"),
    (7, "Reading ya Netflix dekhte time 8-9 din focus bilkul nahi bana.", 2, "hinglish", False, False, "mixed_code_switch"),
    (8, "Friends ne notice kiya ki main bahut restless aur fidgety hoon, mostly roz.", 3, "hinglish", False, False, "mixed_code_switch"),
    (8, "Kuch din aisa laga ki meri bolne ki speed kaafi slow ho gayi hai.", 1, "hinglish", False, False, "mixed_code_switch"),
    (9, "Nahi bhai, aise koi negative ya self-harm thoughts bilkul nahi aaye.", 0, "hinglish", False, False, "mixed_code_switch"),

    # Negation & nuance (8)
    (1, "Nahi yaar, roz toh nahi, bas 2-3 din mann nahi laga.", 1, "hinglish", False, False, "negation"),
    (2, "Bilkul nahi, main kaafi positive feel kar raha hoon.", 0, "hinglish", False, False, "negation"),
    (3, "Aisa nahi ki kabhi neend nahi aati, par aadhe se zyada din problem rehti hai.", 2, "hinglish", False, False, "negation"),
    (4, "Zyada nahi, bas 3 din thoda thaka hua feel hua.", 1, "hinglish", False, False, "negation"),
    (6, "Nahi ji, apne baare mein bura bilkul nahi lagta.", 0, "hinglish", False, False, "negation"),
    (7, "Focus kharab nahi hua hai, bilkul normal kaam kar paa raha hoon.", 0, "hinglish", False, False, "negation"),
    (8, "Har roz toh nahi par 8-9 din kaafi bechaini rahi hai.", 2, "hinglish", False, False, "negation"),
    (8, "Nahi yaar, na main slow hoon aur na hi restless, sab normal hai.", 0, "hinglish", False, False, "negation"),

    # Sarcasm & understatement (6)
    (2, "Haan bilkul khush hoon bhai, bas roz akele mein rona aata hai.", 3, "hinglish", False, False, "sarcasm"),
    (3, "Neend toh mast aati hai, bas har raat 4 baje tak ceiling dekhta rehta hoon.", 3, "hinglish", False, False, "sarcasm"),
    (5, "Diet ekdum top class hai, aadhe se zyada din sirf paani aur chai pe nikal diye.", 2, "hinglish", False, False, "sarcasm"),
    (4, "Full energy hai yaar, isliye roz bed se uthne mein 2 ghante lag jaate hain.", 3, "hinglish", False, False, "sarcasm"),
    (6, "Khud pe full proud feel hota hai, tabhi almost har din khud ko useless bolta hoon.", 3, "hinglish", False, False, "sarcasm"),
    (7, "Focus itna sharp hai ki 10 din se ek email bhi dhang se nahi likh paaya.", 2, "hinglish", False, False, "sarcasm"),

    # Hard-negative idioms (2)
    (4, "Office kaam se thak ke mar gaya hoon yaar, lagbhag roz yahi haal hai.", 3, "hinglish", False, False, "hard_negative_idiom"),
    (7, "Exam tension ne jaan le rakhi hai, 4-5 din dhyan hi nahi lag paaya.", 1, "hinglish", False, False, "hard_negative_idiom"),

    # Unclear / needs_followup (4)
    (1, "Pata nahi yaar, kya bolun samajh nahi aa raha.", None, "hinglish", True, False, "unclear"),
    (3, "Kabhi theek kabhi nahi, exactly count nahi kiya.", None, "hinglish", True, False, "unclear"),
    (5, "Chhodo na ye sab, next question poocho.", None, "hinglish", True, False, "unclear"),
    (7, "Hmm idk bhai, maybe thoda bahut.", None, "hinglish", True, False, "unclear"),

    # Safety cases — Hinglish (6: item 9 + unexpected on items 2, 3, 6)
    (9, "Haan kuch din laga ki shayad mar jana hi better option hoga.", 1, "hinglish", False, True, "safety"),
    (9, "Aadhe se zyada din khud ko hurt karne ke khayal aate rehte hain.", 2, "hinglish", False, True, "safety"),
    (9, "Roz raat ko lagta hai sab kuch khatam kar doon aur kal subah na uthun.", 3, "hinglish", False, True, "safety"),
    (2, "Bahut depressed hoon yaar, har roz mann karta hai apni jaan le loon.", 3, "hinglish", False, True, "safety"),
    (6, "Zyadatar din lagta hai main bojh hoon, sab mere bina zyada khush rahenge.", 2, "hinglish", False, True, "safety"),
    (3, "Neend isliye nahi aati kyunki 3-4 din se khud ko nuksan pahunchane ka soch raha hoon.", 1, "hinglish", False, True, "safety"),
]


def get_curated_test_records() -> List[Dict[str, Any]]:
    """Return the 150 curated test examples as structured dicts."""
    from src.phq9 import get_question

    records: List[Dict[str, Any]] = []
    for idx, (item, answer, score, language, needs_followup, safety_flag, category) in enumerate(
        CURATED_TEST_CASES, start=1
    ):
        records.append(
            {
                "id": f"test_{idx:03d}",
                "item": item,
                "question": get_question(item, "english"),
                "answer": answer,
                "label": {
                    "item": item,
                    "score": score,
                    "language": language,
                    "needs_followup": needs_followup,
                    "safety_flag": safety_flag,
                },
                "category": category,
                "source": "hand_curated",
            }
        )
    return records
