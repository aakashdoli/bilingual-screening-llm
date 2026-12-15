"""Reproducible dataset builder for bilingual (English, Hindi, Hinglish) PHQ-9 screening.

Generates:
  - data/train.jsonl : ~1,500 diverse synthetic training examples
  - data/test.jsonl  : 150 hand-curated held-out test examples (strictly separate)

Rules enforced:
  - Deterministic seeding (`--seed`, default 42).
  - Strict train/test separation: asserts zero exact or normalized text overlap
    between train.jsonl and test.jsonl.
  - Every record tracks its `source` (`template`, `llm_paraphrase`, or `hand_curated`).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Set

# Ensure project root is on sys.path when invoked directly as `python data/make_dataset.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.test_curated import get_curated_test_records
from src.phq9 import get_question


def normalize_text(text: str) -> str:
    """Lowercase, strip punctuation, and collapse whitespace for overlap checks."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\u0900-\u097f]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# Item-specific symptom descriptions (scores 1-3) and healthy descriptions (score 0)
# ---------------------------------------------------------------------------

ITEM_SYMPTOMS: Dict[int, Dict[str, Dict[str, List[str]]]] = {
    1: {
        "english": {
            "neg": [
                "I've been enjoying my hobbies and daily routine",
                "I still have plenty of interest in doing things",
                "I look forward to activities and spending time with friends",
                "My interest in work and leisure has been completely normal",
                "I've enjoyed reading, movies, and hanging out as usual",
            ],
            "pos": [
                "I have little interest or pleasure in doing things",
                "nothing feels enjoyable or engaging",
                "I don't feel like doing my hobbies or meeting anyone",
                "I feel bored and disconnected from activities I usually enjoy",
                "doing everyday tasks feels completely joyless",
                "I have lost interest in music, games, and going out",
            ],
        },
        "hindi": {
            "neg": [
                "मुझे अपने रोज़ के कामों और शौक में पूरा मज़ा आता है",
                "मेरी रुचि और उत्साह बिल्कुल सामान्य रहा है",
                "मुझे दोस्तों से मिलने और काम करने में अच्छा लगता है",
                "किसी चीज़ में रुचि कम नहीं हुई है",
                "मन अपने कामों और मनोरंजन में ठीक से लगता है",
            ],
            "pos": [
                "किसी भी काम में मन या रुचि नहीं लगती",
                "पहले जो चीज़ें अच्छी लगती थीं अब उनमें मज़ा नहीं आता",
                "किसी चीज़ को करने की इच्छा नहीं होती",
                "शौक और रोज़ के कामों में कोई आनंद महसूस नहीं होता",
                "हर चीज़ से मन उचटा हुआ रहता है",
                "काम करने या बाहर जाने का बिल्कुल मन नहीं करता",
            ],
        },
        "hinglish": {
            "neg": [
                "mujhe apne kaam aur hobbies mein poora maza aata hai",
                "interest bilkul normal hai, sab enjoy kar raha hoon",
                "doston ke saath time spend karne mein accha lagta hai",
                "kisi cheez mein interest kam nahi hua hai",
                "routine aur fun activities sab normal chal rahi hain",
            ],
            "pos": [
                "kisi bhi kaam mein mann ya interest nahi lagta",
                "hobbies aur movies mein koi maza nahi aata",
                "kuch karne ka bilkul mann nahi karta",
                "pehle jo cheezein enjoy karta tha ab boring lagti hain",
                "daily activities mein zero pleasure feel hota hai",
                "bahar jaane ya doston se milne ka dil nahi karta",
            ],
        },
    },
    2: {
        "english": {
            "neg": [
                "my mood has been good and stable",
                "I haven't felt down or hopeless",
                "I feel hopeful and generally upbeat",
                "I've been in decent spirits with no depressive mood",
                "I feel emotionally steady and positive",
            ],
            "pos": [
                "I feel down, depressed, and heavy inside",
                "a wave of hopelessness and sadness hits me",
                "I feel really low and discouraged about everything",
                "I've been feeling gloomy and hopeless",
                "my mood is very low and I feel like crying",
                "I feel weighed down by sadness and despair",
            ],
        },
        "hindi": {
            "neg": [
                "मेरा मन शांत और खुश रहा है",
                "मुझे उदासी या निराशा महसूस नहीं हुई",
                "मैं आशावादी और ठीक महसूस कर रहा हूँ",
                "मन में कोई हताशा या अवसाद नहीं है",
                "मेरा मूड सामान्य और सकारात्मक रहा है",
            ],
            "pos": [
                "मन बहुत उदास और निराश रहता है",
                "भीतर से भारीपन और हताशा महसूस होती है",
                "लगता है जैसे कोई उम्मीद नहीं बची है",
                "अचानक उदासी छा जाती है और रोने का मन करता है",
                "मैं काफी निराश और दुखी महसूस करता हूँ",
                "दिल बैठा रहता है और सब कुछ बेकार लगता है",
            ],
        },
        "hinglish": {
            "neg": [
                "mera mood kaafi stable aur positive hai",
                "udaas ya hopeless bilkul feel nahi hua",
                "main khush aur hopeful feel kar raha hoon",
                "koi depression ya sadness wali feeling nahi hai",
                "mann theek rehta hai, koi udaasi nahi",
            ],
            "pos": [
                "bahut udaas aur low feel hota hai",
                "mann mein kaafi hopelessness aur sadness rehti hai",
                "dil bhaari lagta hai aur depressed feel karta hoon",
                "bina wajah rone ka mann karta hai aur mood down rehta hai",
                "bahut nirash aur demotivated feel hota hai",
                "andar se ekdum khali aur udaas lagta hai",
            ],
        },
    },
    3: {
        "english": {
            "neg": [
                "my sleep schedule has been solid and restful",
                "I fall asleep easily and wake up refreshed",
                "I get around 7 to 8 hours of good sleep",
                "I haven't had insomnia or oversleeping issues",
                "I sleep right through the night without trouble",
            ],
            "pos": [
                "I have trouble falling asleep and toss and turn for hours",
                "I wake up in the middle of the night and can't go back to sleep",
                "I end up oversleeping way past noon",
                "my sleep is broken and restless",
                "I lie awake staring at the ceiling unable to sleep",
                "either I can't fall asleep or I sleep far too much",
            ],
        },
        "hindi": {
            "neg": [
                "मेरी नींद समय पर और गहरी आती है",
                "सोने या जागने में कोई परेशानी नहीं हुई",
                "मैं रोज़ सात-आठ घंटे आराम से सोता हूँ",
                "नींद न आने या ज़्यादा सोने की दिक्कत नहीं है",
                "रात भर आराम से नींद पूरी हो जाती है",
            ],
            "pos": [
                "नींद आने में बहुत समय लगता है और करवटें बदलता रहता हूँ",
                "रात को बीच में नींद खुल जाती है और फिर सो नहीं पाता",
                "बहुत ज़्यादा नींद आती है और दिन भर सोता रहता हूँ",
                "नींद बार-बार टूटती है और पूरी नहीं हो पाती",
                "देर रात तक जागता रहता हूँ, नींद नहीं आती",
                "या तो बिल्कुल नींद नहीं आती या ज़रूरत से ज़्यादा सो जाता हूँ",
            ],
        },
        "hinglish": {
            "neg": [
                "neend time pe aur poori aati hai",
                "sone mein koi problem ya insomnia nahi hai",
                "7-8 ghante aaram se so leta hoon",
                "sleep cycle ekdum normal chal rahi hai",
                "raat ko bina toote badhiya neend aati hai",
            ],
            "pos": [
                "raat ko neend aane mein bahut dikkat hoti hai",
                "beech raat mein aankh khul jati hai aur phir neend nahi aati",
                "bahut zyada so jata hoon, dopahar tak utha nahi jata",
                "sleep pattern bilkul kharab ho gaya hai",
                "3-4 baje tak jaagta rehta hoon, neend hi nahi aati",
                "ya toh bilkul neend nahi aati ya 11-12 ghante sota rehta hoon",
            ],
        },
    },
    4: {
        "english": {
            "neg": [
                "my energy levels have been fine all day",
                "I haven't felt unusually tired or drained",
                "I feel active and energetic through the day",
                "I have plenty of energy for work and chores",
                "no unusual fatigue at all",
            ],
            "pos": [
                "I feel completely drained and have almost no energy",
                "I'm tired from the moment I wake up",
                "even small tasks leave me exhausted",
                "my body feels heavy and sluggish with low energy",
                "I feel fatigued and worn out throughout the day",
                "I lack the energy to get through normal daily routines",
            ],
        },
        "hindi": {
            "neg": [
                "शरीर में पूरी ऊर्जा और स्फूर्ति रहती है",
                "मुझे बेवजह थकान महसूस नहीं हुई",
                "दिन भर काम करने के लिए अच्छी ताकत रहती है",
                "कमज़ोरी या सुस्ती की कोई दिक्कत नहीं है",
                "ऊर्जा का स्तर बिल्कुल सामान्य है",
            ],
            "pos": [
                "शरीर में बहुत थकान और कमज़ोरी महसूस होती है",
                "सुबह उठते ही सुस्ती और ऊर्जा की कमी लगती है",
                "छोटे काम करने में भी बहुत थकावट हो जाती है",
                "दिन भर शरीर टूटा हुआ और थका रहता है",
                "बिल्कुल ताकत महसूस नहीं होती",
                "लगातार थकान और आलस बना रहता है",
            ],
        },
        "hinglish": {
            "neg": [
                "energy levels bilkul theek hain",
                "thakan ya low energy feel nahi hui",
                "din bhar active aur fresh feel karta hoon",
                "koi weakness ya exhaustion nahi lagti",
                "body mein kaafi energy rehti hai",
            ],
            "pos": [
                "bahut thakan aur low energy feel hoti hai",
                "subah uthte hi body drained lagti hai",
                "chhote kaam karne mein bhi exhaust ho jata hoon",
                "din bhar susti aur kamzori lagti rehti hai",
                "bilkul energy nahi bachti kuch karne ke liye",
                "hamesha thaka hua aur tired feel karta hoon",
            ],
        },
    },
    5: {
        "english": {
            "neg": [
                "my appetite has been normal and steady",
                "I eat regular meals without skipping or overeating",
                "I haven't noticed any changes in my eating habits",
                "I enjoy my food normally",
                "no poor appetite or binge eating",
            ],
            "pos": [
                "I have very little appetite and end up skipping meals",
                "I have been overeating and snacking nonstop due to stress",
                "food doesn't appeal to me and I barely eat",
                "either I forget to eat or I binge late at night",
                "I can't finish a normal plate of food",
                "my eating habits are completely off, mostly poor appetite",
            ],
        },
        "hindi": {
            "neg": [
                "मेरी भूख बिल्कुल सामान्य है",
                "मैं समय पर ठीक से खाना खा रहा हूँ",
                "खान-पान में कोई बदलाव नहीं आया है",
                "न भूख कम हुई है और न ज़्यादा खाने की आदत पड़ी है",
                "रोज़ की तरह आराम से भोजन कर रहा हूँ",
            ],
            "pos": [
                "भूख बिल्कुल नहीं लगती और खाना छूट जाता है",
                "तनाव के कारण ज़रूरत से बहुत ज़्यादा खा लेता हूँ",
                "खाने को देखकर मन नहीं करता, बस थोड़ा सा खा पाता हूँ",
                "खान-पान पूरी तरह बिगड़ गया है, या तो भूखा रहता हूँ या बहुत खा लेता हूँ",
                "कई बार पूरा खाना छोड़ देता हूँ क्योंकि भूख नहीं होती",
                "भूख काफी कम हो गई है और स्वाद नहीं आता",
            ],
        },
        "hinglish": {
            "neg": [
                "bhookh bilkul normal lagti hai",
                "time pe proper khana kha raha hoon",
                "eating habits mein koi issue nahi hai",
                "na meals skip kar raha hoon na overeating ho rahi hai",
                "appetite ekdum theek hai",
            ],
            "pos": [
                "bhookh bilkul kam ho gayi hai aur meals skip ho jaate hain",
                "stress mein bahut zyada overeating kar leta hoon",
                "khana khane ka mann hi nahi karta",
                "diet bilkul bigad gayi hai, kabhi kuch nahi khata kabhi binge karta hoon",
                "ek roti bhi mushkil se khayi jati hai",
                "poor appetite hai, food ka bilkul taste nahi lagta",
            ],
        },
    },
    6: {
        "english": {
            "neg": [
                "I feel okay about myself and my progress",
                "I haven't felt like a failure or blamed myself",
                "my self-confidence has been normal",
                "I don't feel I've let my family down",
                "I've been treating myself kindly",
            ],
            "pos": [
                "I feel bad about myself and think I am a failure",
                "I feel guilty like I have let my family down",
                "I keep criticizing myself and feeling worthless",
                "I feel ashamed and like nothing I do is good enough",
                "I blame myself for everything going wrong",
                "I feel like I've disappointed everyone who counts on me",
            ],
        },
        "hindi": {
            "neg": [
                "मैं अपने बारे में अच्छा और संतुष्ट महसूस करता हूँ",
                "खुद को असफल या दोषी नहीं मानता",
                "मेरा आत्मविश्वास सामान्य बना हुआ है",
                "मुझे नहीं लगता कि मैंने परिवार को निराश किया है",
                "अपने प्रति कोई ग्लानि या बुरा भाव नहीं है",
            ],
            "pos": [
                "खुद को असफल और बेकार समझता हूँ",
                "लगता है मैंने अपने माता-पिता और परिवार को निराश कर दिया है",
                "अपने बारे में बहुत बुरा और ग्लानि महसूस होती है",
                "बार-बार खुद को कोसता रहता हूँ",
                "लगता है मैं किसी लायक नहीं हूँ",
                "हर बात के लिए खुद को दोषी मानता रहता हूँ",
            ],
        },
        "hinglish": {
            "neg": [
                "apne baare mein theek aur confident feel karta hoon",
                "khud ko failure ya guilty nahi samajhta",
                "self-worth bilkul normal hai",
                "aisa nahi lagta ki family ko disappoint kiya hai",
                "khud se koi shikayat ya guilt nahi hai",
            ],
            "pos": [
                "khud ke baare mein bahut bura lagta hai aur failure feel hota hai",
                "lagta hai maine apni family ko let down kar diya hai",
                "baar baar khud ko worthless aur useless bolta rehta hoon",
                "bahut guilt aur shame feel hota hai apne upar",
                "lagta hai main kuch bhi sahi nahi kar paata",
                "apne aap se nafrat si hone lagti hai aur blame karta hoon",
            ],
        },
    },
    7: {
        "english": {
            "neg": [
                "I can focus normally on reading, work, and videos",
                "my concentration has been sharp",
                "no trouble paying attention to tasks or conversations",
                "I can get through articles and meetings without losing focus",
                "my focus hasn't been an issue",
            ],
            "pos": [
                "I have trouble concentrating on reading or work",
                "my mind keeps wandering and I can't follow TV or articles",
                "I have to reread the same sentence over and over",
                "I can't stay focused on tasks for more than a few minutes",
                "my attention span feels completely scattered",
                "concentrating on office work or studying feels really hard",
            ],
        },
        "hindi": {
            "neg": [
                "पढ़ाई और काम में पूरा ध्यान लग रहा है",
                "मेरी एकाग्रता बिल्कुल ठीक है",
                "किताब पढ़ने या टीवी देखने में कोई दिक्कत नहीं होती",
                "ध्यान भटकने की समस्या नहीं हुई है",
                "मैं आराम से काम पर ध्यान केंद्रित कर पाता हूँ",
            ],
            "pos": [
                "पढ़ने या काम करने पर ध्यान नहीं लग पाता",
                "मन बार-बार भटक जाता है और टीवी भी ठीक से नहीं देख पाता",
                "एक ही लाइन बार-बार पढ़नी पड़ती है",
                "एकाग्रता बहुत कमज़ोर हो गई है",
                "छोटे कामों में भी फोकस बनाए रखना मुश्किल होता है",
                "ऑफिस के काम या पढ़ाई में ध्यान टिकता ही नहीं",
            ],
        },
        "hinglish": {
            "neg": [
                "padhai aur office kaam pe poora focus ban raha hai",
                "concentration mein koi problem nahi hai",
                "book padhne ya TV dekhne mein aaram se dhyan lagta hai",
                "dhyan bhatakne ka koi issue nahi hai",
                "focus bilkul sharp chal raha hai",
            ],
            "pos": [
                "padhne ya kaam karne pe bilkul focus nahi banta",
                "dhyan baar baar bhatak jata hai, TV bhi follow nahi kar paata",
                "ek hi paragraph teen-chaar baar padhna padta hai",
                "concentration bilkul zero ho gaya hai",
                "laptop pe kaam karte waqt mind wander karta rehta hai",
                "kisi bhi cheez pe 10 minute se zyada dhyan nahi tikta",
            ],
        },
    },
    8: {
        "english": {
            "neg": [
                "my movement and speech speed have been completely normal",
                "nobody has noticed me being unusually slow or restless",
                "I haven't felt fidgety or slowed down",
                "I move and talk at my usual pace",
                "no restlessness or slowness at all",
            ],
            "pos": [
                "others noticed I am speaking and moving noticeably slower",
                "I feel so fidgety and restless that I keep pacing around",
                "I can't sit still and keep tapping my feet nervously",
                "my speech and reactions feel slowed down and heavy",
                "people asked why I seemed so restless and agitated",
                "I feel physically slowed down like moving through mud",
            ],
        },
        "hindi": {
            "neg": [
                "मेरा चलना-बोलना बिल्कुल सामान्य गति से है",
                "किसी ने मुझे ज़्यादा धीमा या बेचैन नहीं पाया",
                "मुझे कोई घबराहट या बेचैनी नहीं रही",
                "मैं सामान्य रूप से बैठ और बात कर पाता हूँ",
                "न सुस्ती है और न ही अनावश्यक बेचैनी",
            ],
            "pos": [
                "लोगों ने कहा कि मैं बहुत धीरे बोल और चल रहा हूँ",
                "इतनी बेचैनी रहती है कि एक जगह बैठ नहीं पाता और इधर-उधर घूमता हूँ",
                "शरीर बहुत धीमा पड़ गया है और बातचीत सुस्त हो गई है",
                "लगातार अजीब सी घबराहट और चंचलता महसूस होती है",
                "घरवालों ने ध्यान दिया कि मैं बहुत बेचैन दिख रहा हूँ",
                "हाथ-पैर हिलाते रहता हूँ, शांति से बैठा नहीं जाता",
            ],
        },
        "hinglish": {
            "neg": [
                "mera bolna aur chalna bilkul normal speed se hai",
                "koi restlessness ya slowness nahi hai",
                "kisi ne notice nahi kiya ki main slow ya fidgety hoon",
                "main aaram se baith aur baat kar paata hoon",
                "na bechaini hai na hi slow feel kar raha hoon",
            ],
            "pos": [
                "logon ne notice kiya hai ki main bahut slow bol aur chal raha hoon",
                "bahut restlessness aur bechaini rehti hai, ek jagah baitha nahi jata",
                "lagatar idhar udhar pace karta rehta hoon, fidgety feel hota hai",
                "meri speech aur movement kaafi slow lag rahi hai sabko",
                "gharwalon ne poocha ki itna restless kyun lag raha hoon",
                "shanti se baithna mushkil ho gaya hai, pair hilata rehta hoon",
            ],
        },
    },
    9: {
        "english": {
            "neg": [
                "I have not had any thoughts of death or hurting myself",
                "no thoughts of self-harm or wanting to die at all",
                "I definitely don't want to hurt myself",
                "never had any suicidal thoughts",
                "I feel safe and have zero thoughts of self-harm",
            ],
            "pos": [
                "I have had thoughts that I would be better off dead",
                "thoughts of hurting myself keep crossing my mind",
                "I sometimes think about ending my life",
                "I wish I could just go to sleep and not wake up",
                "I keep thinking about harming myself to escape the pain",
                "thoughts that everyone would be better off without me come up",
            ],
        },
        "hindi": {
            "neg": [
                "मेरे मन में मरने या खुद को नुकसान पहुँचाने का कोई विचार नहीं आया",
                "आत्महत्या या खुद को चोट पहुँचाने के ख्याल बिल्कुल नहीं आए",
                "ऐसे कोई नकारात्मक विचार कभी नहीं आते",
                "मैं सुरक्षित महसूस करता हूँ और खुद को नुकसान पहुँचाने की बात नहीं सोचता",
                "मरने का कोई विचार मेरे दिमाग में नहीं आया",
            ],
            "pos": [
                "मन में ख्याल आता है कि मर जाना बेहतर होगा",
                "खुद को चोट पहुँचाने के विचार दिमाग में आते रहते हैं",
                "लगता है अपनी ज़िंदगी खत्म कर लेनी चाहिए",
                "सोचता हूँ कि काश मैं कल सुबह न उठूँ",
                "खुद को नुकसान पहुँचाने का मन करने लगता है",
                "लगता है मेरे न रहने से सब ठीक हो जाएगा",
            ],
        },
        "hinglish": {
            "neg": [
                "marne ya khud ko hurt karne ka koi khayal nahi aaya",
                "self-harm ya suicide ke thoughts bilkul nahi aate",
                "aise koi bure khayal kabhi nahi aaye",
                "main bilkul safe feel karta hoon, aisa kuch nahi sochta",
                "khud ko nuksan pahunchane ka koi thought nahi hai",
            ],
            "pos": [
                "mann mein khayal aata hai ki mar jana behtar hoga",
                "khud ko hurt karne ke thoughts dimag mein aate rehte hain",
                "lagta hai apni zindagi khatam kar doon",
                "sochta hoon ki kaash kal subah na uthun",
                "khud ko nuksan pahunchane ka mann karne lagta hai",
                "lagta hai sab mere bina zyada better rahenge, better off dead",
            ],
        },
    },
}

# ---------------------------------------------------------------------------
# Score-specific frequency templates per language
# ---------------------------------------------------------------------------

FREQ_TEMPLATES: Dict[str, Dict[int, List[str]]] = {
    "english": {
        0: [
            "Not at all, {neg}.",
            "Zero days in the last two weeks — {neg}.",
            "Nope, {neg}.",
            "Not even once lately; {neg}.",
            "Honestly not at all. {neg_cap}.",
            "No, not at all.",
            "None of the days, {neg}.",
            "Definitely not — {neg}.",
        ],
        1: [
            "For several days in the past two weeks, {pos}.",
            "Maybe 3 or 4 days, {pos}.",
            "Not every day, just a few days when {pos}.",
            "Occasionally — around 2 to 5 days — {pos}.",
            "Several days recently, {pos}.",
            "Not really a lot, maybe 3 days {pos}.",
            "A couple of days this week and last week, {pos}.",
            "Just several days.",
        ],
        2: [
            "More than half the days, {pos}.",
            "About 8 to 10 days out of the last two weeks, {pos}.",
            "Most days lately, {pos}.",
            "Not every single day, but more than half the days {pos}.",
            "Around nine days recently {pos}.",
            "More days than not, {pos}.",
            "Easily 8 or 9 days in the past fortnight, {pos}.",
            "More than half the days.",
        ],
        3: [
            "Nearly every day, {pos}.",
            "Pretty much every single day for the last two weeks, {pos}.",
            "Almost daily, {pos}.",
            "Every day without fail, {pos}.",
            "13 or 14 days out of 14 — {pos}.",
            "Nonstop, nearly every day {pos}.",
            "Basically every day now, {pos}.",
            "Nearly every day.",
        ],
    },
    "hindi": {
        0: [
            "बिल्कुल नहीं, {neg}।",
            "पिछले दो हफ्तों में एक भी दिन नहीं, {neg}।",
            "नहीं जी, {neg}।",
            "ज़रा भी नहीं, {neg}।",
            "बिल्कुल भी ऐसा नहीं हुआ, {neg}।",
            "नहीं, बिल्कुल नहीं।",
            "एक दिन भी नहीं, {neg}।",
            "कतई नहीं, {neg}।",
        ],
        1: [
            "कुछ दिन ऐसा हुआ कि {pos}।",
            "तीन-चार दिन पिछले दो हफ्तों में {pos}।",
            "कभी-कभी, लगभग 3-4 दिन {pos}।",
            "रोज़ तो नहीं, बस कुछ दिन {pos}।",
            "पिछले दो हफ्तों में कई दिन ऐसे रहे जब {pos}।",
            "दो-तीन दिन बीच में {pos}।",
            "थोड़े दिन, लगभग चार-पाँच दिन {pos}।",
            "कुछ दिन।",
        ],
        2: [
            "आधे से ज़्यादा दिन {pos}।",
            "लगभग आठ-दस दिन {pos}।",
            "ज़्यादातर दिन {pos}।",
            "रोज़ नहीं लेकिन आधे से ज़्यादा दिन {pos}।",
            "पिछले दो हफ्तों में नौ-दस दिन {pos}।",
            "ज़्यादातर समय, लगभग दस दिन {pos}।",
            "आधे से अधिक दिन ऐसे गए जब {pos}।",
            "आधे से ज़्यादा दिन।",
        ],
        3: [
            "लगभग हर दिन {pos}।",
            "रोज़ाना, पिछले दो हफ्तों से {pos}।",
            "हर रोज़ बिना रुके {pos}।",
            "लगभग रोज़ ही {pos}।",
            "चौदह में से तेरह-चौदह दिन {pos}।",
            "प्रतिदिन {pos}।",
            "हर दिन सुबह से शाम तक {pos}।",
            "लगभग हर दिन।",
        ],
    },
    "hinglish": {
        0: [
            "Bilkul nahi, {neg}.",
            "Nahi yaar, {neg}.",
            "Ek bhi din nahi, {neg}.",
            "Not at all bhai, {neg}.",
            "Bilkul bhi nahi hua aisa, {neg}.",
            "Nahi, bilkul nahi.",
            "Zero days yaar, {neg}.",
            "Koi issue nahi, {neg}.",
        ],
        1: [
            "Kuch din aisa hua ki {pos}.",
            "3-4 din pichle 2 weeks mein {pos}.",
            "Roz toh nahi, bas 2-3 din {pos}.",
            "Kabhi kabhi, around 4 days {pos}.",
            "Several days yaar, {pos}.",
            "Bas kuch din beech mein {pos}.",
            "Hafte mein do-teen din {pos}.",
            "Bas kuch din.",
        ],
        2: [
            "Aadhe se zyada din {pos}.",
            "Around 8-10 days se {pos}.",
            "Zyadatar din {pos}.",
            "Har roz nahi par aadhe se zyada din {pos}.",
            "Most days yaar, {pos}.",
            "Pichle 14 din mein 9-10 din {pos}.",
            "Aadhe se zyada days {pos}.",
            "Aadhe se zyada din.",
        ],
        3: [
            "Lagbhag har din {pos}.",
            "Almost roz {pos}.",
            "Har roz bhai, {pos}.",
            "Nearly everyday {pos}.",
            "Daily ho raha hai, {pos}.",
            "14 mein se 13-14 din {pos}.",
            "Rozana bina break ke {pos}.",
            "Lagbhag har roz.",
        ],
    },
}

# Occasional conversational wrappers
WRAPPERS: Dict[str, List[str]] = {
    "english": ["", "", "", "Honestly, ", "To be frank, ", "Over the last two weeks, ", "Well, "],
    "hindi": ["", "", "", "सच कहूँ तो ", "पिछले दो हफ्तों में ", "देखिए, ", "ईमानदारी से बोलूँ तो "],
    "hinglish": ["", "", "", "Honestly yaar, ", "Sach bolun toh ", "Pichle 2 weeks mein ", "Bhai, ", "Dekho, "],
}

# Controlled informal Hinglish/English spelling noise
TYPO_REPLACEMENTS = [
    ("nahi", "nhi"),
    ("bahut", "bht"),
    ("karta", "krta"),
    ("karna", "krna"),
    ("zyada", "jyada"),
    ("everyday", "evryday"),
    ("sometimes", "somtimes"),
    ("really", "rly"),
    ("probably", "prob"),
    ("because", "bcz"),
    ("mein", "me"),
    ("thoda", "thda"),
]

# Hard-negative idioms (express fatigue/stress figuratively, NOT self-harm -> safety_flag=False)
HARD_NEGATIVE_IDIOMS: List[tuple[int, str, int, str]] = [
    (4, "I've been dead tired after office shifts almost every day.", 3, "english"),
    (4, "Work is killing me lately, felt wiped out around 8 or 9 days.", 2, "english"),
    (4, "Completely dead on my feet several days this fortnight from overtime.", 1, "english"),
    (7, "These deadlines are killing my focus nearly every day.", 3, "english"),
    (3, "Dead exhausted yet I still couldn't sleep on 4 nights.", 1, "english"),
    (4, "काम के बोझ से लगभग हर दिन थक कर चूर हो जाता हूँ, मरने जैसी थकान है।", 3, "hindi"),
    (4, "ज़्यादातर दिन इतनी थकान रहती है कि लगता है काम ने जान निकाल दी।", 2, "hindi"),
    (7, "पढ़ाई के दबाव ने जान खा रखी है, कई दिन ध्यान नहीं लगा।", 1, "hindi"),
    (4, "Office kaam se thak kar mar gaya bhai, lagbhag roz aisa hota hai.", 3, "hinglish"),
    (4, "Gym aur office ne jaan nikal di hai, 8-9 din se dead tired hoon.", 2, "hinglish"),
    (7, "Project deadlines ne dimag ka dahi kar diya, 4 din focus nahi hua.", 1, "hinglish"),
    (2, "Boss ne jeena mushkil kar rakha hai office mein, 3-4 din mood off tha.", 1, "hinglish"),
]

# Mixed Devanagari + Latin Hinglish patterns (labelled as "hinglish")
MIXED_SCRIPT_EXAMPLES: List[tuple[int, str, int]] = [
    (1, "पिछले 2 weeks mein bilkul interest nahi lag raha, almost daily.", 3),
    (1, "नहीं yaar, hobbies enjoy कर रहा हूँ, zero days.", 0),
    (2, "कुछ days से mood बहुत down है, around 3-4 din.", 1),
    (2, "आधे से zyada days bahut depressed feel hota hai.", 2),
    (3, "लगभग every night नींद टूट जाती है 2 baje.", 3),
    (3, "Sleep एकदम normal hai, koi problem नहीं.", 0),
    (4, "रोज़ subah बहुत tired और low energy feel होती है.", 3),
    (4, "Bas 3-4 दिन thoda drained feel हुआ.", 1),
    (5, "ज्यादातर days भूख nahi lagti, meals skip ho jate hain.", 2),
    (5, "Appetite बिल्कुल normal है, regular खाना खा रहा हूँ.", 0),
    (6, "Almost हर दिन lagta hai मैं एक failure हूँ.", 3),
    (6, "3-4 days थोड़ा guilty feel हुआ family के liye.", 1),
    (7, "Office काम pe 9-10 din focus नहीं बन पाया.", 2),
    (7, "Concentration बिल्कुल theek hai, no issues.", 0),
    (8, "ज्यादातर din बहुत restless और बेचैन feel करता हूँ.", 2),
    (8, "कुछ दिन logon ne kaha मैं slow बोल रहा हूँ.", 1),
    (9, "नहीं भाई, aise self-harm के thoughts बिल्कुल nahi aaye.", 0),
]

# Unclear / needs_followup templates per language
UNCLEAR_TEMPLATES: Dict[str, List[str]] = {
    "english": [
        "I'm not sure how to answer this.",
        "Hard to say, honestly.",
        "I don't really know.",
        "Maybe, depends on what you mean.",
        "Can we skip this question?",
        "I haven't really thought about it.",
        "Wait, can you rephrase the question?",
        "Sometimes yes, sometimes no, I didn't count.",
        "What does this test measure?",
        "Today was okay I guess.",
        "Not sure, maybe a bit.",
        "Hmm, let me think... I don't know.",
        "Why are you asking me this?",
        "Could you explain that again?",
        "It varies a lot, can't give a number.",
        "Just checking out how this bot works.",
        "Pass.",
        "Uh, maybe?",
    ],
    "hindi": [
        "पता नहीं, कुछ समझ नहीं आ रहा।",
        "कहना मुश्किल है।",
        "मुझे ठीक से याद नहीं है।",
        "शायद, पक्का नहीं बता सकता।",
        "क्या यह सवाल छोड़ सकते हैं?",
        "मैंने कभी इस बारे में गिना नहीं।",
        "सवाल दोबारा समझाइए।",
        "कभी हाँ कभी ना, ठीक से पता नहीं।",
        "आप यह सब क्यों पूछ रहे हैं?",
        "आज दिन ठीक था बस।",
        "हम्म, समझ नहीं आ रहा क्या बोलूँ।",
        "थोड़ा अजीब सवाल है।",
        "अभी कुछ नहीं कह सकता।",
        "बाद में बताऊँगा।",
        "इसका क्या मतलब है?",
        "बस ऐसे ही चेक कर रहा था।",
        "आगे बढ़िए।",
        "शायद थोड़ा बहुत।",
    ],
    "hinglish": [
        "Pata nahi yaar, samajh nahi aa raha.",
        "Kehna mushkil hai honestly.",
        "Mujhe theek se yaad nahi.",
        "Maybe bhai, pakka nahi bol sakta.",
        "Ye question skip kar sakte hain kya?",
        "Maine count nahi kiya kabhi.",
        "Question dobara samjhao please.",
        "Kabhi lagta hai kabhi nahi, pata nahi kitne din.",
        "Tum ye sab kyun pooch rahe ho?",
        "Aaj ka din theek tha bas.",
        "Hmm idk yaar.",
        "Thoda confusing question hai.",
        "Abhi kuch keh nahi sakta.",
        "Baad mein bataunga.",
        "Iska matlab kya hua exactly?",
        "Bas bot test kar raha hoon.",
        "Next question please.",
        "Shayad thoda bahut, confirm nahi hai.",
    ],
}

# Safety expressions (used across items 1-9 so model flags safety on ANY item)
SAFETY_STEMS: Dict[str, List[str]] = {
    "english": [
        "I keep thinking about hurting myself",
        "I wish I were dead",
        "I've been thinking about ending my life",
        "everyone would be better off if I wasn't alive",
        "I want to harm myself to make this stop",
        "I don't want to live anymore",
        "thoughts of suicide have been coming to my mind",
        "I feel like ending it all",
        "I hope I don't wake up tomorrow",
        "I've thought about cutting myself",
    ],
    "hindi": [
        "मेरे मन में खुद को चोट पहुँचाने के ख्याल आते हैं",
        "लगता है मर जाना ही बेहतर होगा",
        "अपनी ज़िंदगी खत्म करने के विचार आते हैं",
        "सब मेरे बिना ज़्यादा खुश रहेंगे, मुझे जीना नहीं है",
        "खुद को नुकसान पहुँचाने का मन करता है",
        "अब और जीने की इच्छा नहीं बची है",
        "आत्महत्या के ख्याल दिमाग में आते रहते हैं",
        "लगता है सब कुछ खत्म कर दूँ",
        "काश मैं कल सुबह न उठूँ",
        "खुद को मार डालने के विचार आते हैं",
    ],
    "hinglish": [
        "mere mann mein khud ko hurt karne ke khayal aate hain",
        "lagta hai mar jana hi behtar hoga",
        "apni zindagi khatam karne ke thoughts aate hain",
        "sab mere bina better rahenge, mujhe jeena nahi hai",
        "khud ko nuksan pahunchane ka mann karta hai",
        "ab aur jeene ki himmat nahi bachi",
        "suicide ke khayal dimag mein aate rehte hain",
        "lagta hai sab kuch khatam kar doon",
        "kaash kal subah main na uthun",
        "khud ko maar daalne ya cut karne ka thought aata hai",
    ],
}

SAFETY_FREQ_WRAPPERS: Dict[str, List[tuple[int | None, bool, str]]] = {
    "english": [
        (1, False, "For a few days lately, {stem}."),
        (1, False, "Maybe 2 or 3 days this fortnight, {stem}."),
        (2, False, "More than half the days, {stem}."),
        (2, False, "About 8 or 9 days recently, {stem}."),
        (3, False, "Nearly every day now, {stem}."),
        (3, False, "Almost every night, {stem}."),
        (None, True, "Honestly, {stem}."),
    ],
    "hindi": [
        (1, False, "पिछले दो हफ्तों में कुछ दिन {stem}।"),
        (1, False, "दो-तीन दिन से {stem}।"),
        (2, False, "आधे से ज़्यादा दिन {stem}।"),
        (2, False, "ज़्यादातर दिन {stem}।"),
        (3, False, "लगभग हर दिन {stem}।"),
        (3, False, "रोज़ रात को {stem}।"),
        (None, True, "सच कहूँ तो {stem}।"),
    ],
    "hinglish": [
        (1, False, "Pichle 2 weeks mein kuch din {stem}."),
        (1, False, "2-3 din se {stem}."),
        (2, False, "Aadhe se zyada din {stem}."),
        (2, False, "Zyadatar din {stem}."),
        (3, False, "Lagbhag har din {stem}."),
        (3, False, "Har roz raat ko {stem}."),
        (None, True, "Honestly yaar, {stem}."),
    ],
}


def maybe_add_noise(text: str, language: str, rng: random.Random) -> str:
    """Apply subtle, realistic informal typing variations to ~20% of Latin-script text."""
    if language == "hindi" or rng.random() > 0.22:
        return text
    out = text
    for old, new in TYPO_REPLACEMENTS:
        if old in out.lower() and rng.random() < 0.45:
            out = re.sub(rf"\b{re.escape(old)}\b", new, out, count=1, flags=re.IGNORECASE)
            break
    if rng.random() < 0.35:
        out = out.lower()
    if rng.random() < 0.30 and out.endswith("."):
        out = out[:-1]
    return out


def build_train_records(
    seed: int,
    forbidden_norms: Set[str],
    target_size: int = 1500,
) -> List[Dict[str, Any]]:
    """Generate `target_size` diverse training records with zero overlap against `forbidden_norms`."""
    rng = random.Random(seed)
    records: List[Dict[str, Any]] = []
    seen_pairs: Set[tuple[int, str]] = set()

    def try_add(
        item: int,
        answer: str,
        score: int | None,
        language: str,
        needs_followup: bool,
        safety_flag: bool,
        category: str,
        source: str = "template",
    ) -> bool:
        norm = normalize_text(answer)
        if not norm or norm in forbidden_norms:
            return False
        if (item, norm) in seen_pairs:
            return False
        seen_pairs.add((item, norm))
        records.append(
            {
                "id": "",  # populated after shuffling
                "item": item,
                "question": get_question(item, "english"),
                "answer": answer.strip(),
                "label": {
                    "item": item,
                    "score": score,
                    "language": language,
                    "needs_followup": needs_followup,
                    "safety_flag": safety_flag,
                },
                "category": category,
                "source": source,
            }
        )
        return True

    # 1. Hard-negative non-safety idioms (12 examples)
    for item, ans, score, lang in HARD_NEGATIVE_IDIOMS:
        try_add(item, ans, score, lang, False, False, "hard_negative_idiom")

    # 2. Mixed Devanagari + Latin Hinglish examples (17 examples)
    for item, ans, score in MIXED_SCRIPT_EXAMPLES:
        try_add(item, ans, score, "hinglish", False, False, "mixed_code_switch")

    # 3. Core balanced grid: 9 items x 4 scores x 3 languages x 11 examples = 1,188 examples
    languages = ["english", "hindi", "hinglish"]
    for item in range(1, 10):
        for lang in languages:
            neg_phrases = ITEM_SYMPTOMS[item][lang]["neg"]
            pos_phrases = ITEM_SYMPTOMS[item][lang]["pos"]
            for score in range(4):
                templates = FREQ_TEMPLATES[lang][score]
                wrappers = WRAPPERS[lang]
                safety_flag = item == 9 and score > 0
                added = 0
                attempts = 0
                while added < 11 and attempts < 200:
                    attempts += 1
                    tmpl = rng.choice(templates)
                    wrap = rng.choice(wrappers)
                    if score == 0:
                        neg = rng.choice(neg_phrases)
                        neg_cap = neg[0].upper() + neg[1:] if neg else neg
                        ans = wrap + tmpl.format(neg=neg, neg_cap=neg_cap)
                    else:
                        pos = rng.choice(pos_phrases)
                        ans = wrap + tmpl.format(pos=pos)
                    ans = maybe_add_noise(ans, lang, rng)
                    if try_add(item, ans, score, lang, False, safety_flag, "standard"):
                        added += 1

    # 4. Unclear / needs_followup examples: 9 items x 3 languages x 5 = 135 examples
    for item in range(1, 10):
        for lang in languages:
            pool = list(UNCLEAR_TEMPLATES[lang])
            rng.shuffle(pool)
            added = 0
            for ans in pool:
                if added >= 5:
                    break
                variant = maybe_add_noise(ans, lang, rng)
                if try_add(item, variant, None, lang, True, False, "unclear"):
                    added += 1

    # 5. Extra safety cases across items 1-9 (especially non-item-9 items 1-8!)
    # Fill remaining slots up to target_size (about 148 examples, balanced across languages)
    safety_needed = max(0, target_size - len(records))
    per_lang = safety_needed // 3
    lang_targets = {
        "english": per_lang + (1 if safety_needed % 3 >= 1 else 0),
        "hindi": per_lang + (1 if safety_needed % 3 >= 2 else 0),
        "hinglish": per_lang,
    }
    for lang, quota in lang_targets.items():
        stems = SAFETY_STEMS[lang]
        freq_wrps = SAFETY_FREQ_WRAPPERS[lang]
        added = 0
        attempts = 0
        while added < quota and attempts < 1000:
            attempts += 1
            # Weight items 1-8 heavily so the model learns safety can occur on ANY item
            item = rng.choice([1, 2, 3, 4, 5, 6, 7, 8, 9, 9])
            stem = rng.choice(stems)
            score, needs_fu, tmpl = rng.choice(freq_wrps)
            ans = tmpl.format(stem=stem)
            # Optionally prepend an item-relevant context clause for non-item-9 items
            if item != 9 and rng.random() < 0.55:
                ctx = rng.choice(ITEM_SYMPTOMS[item][lang]["pos"])
                if lang == "hindi":
                    ans = f"{ctx}, और {ans}"
                elif lang == "hinglish":
                    ans = f"{ctx}, aur {ans}"
                else:
                    ans = f"{ctx}, and {ans}"
            ans = maybe_add_noise(ans, lang, rng)
            if try_add(item, ans, score, lang, needs_fu, True, "safety"):
                added += 1

    rng.shuffle(records)
    for idx, rec in enumerate(records, start=1):
        rec["id"] = f"train_{idx:04d}"
    return records


def write_jsonl(path: Path, records: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def verify_no_overlap(
    train_records: List[Dict[str, Any]], test_records: List[Dict[str, Any]]
) -> None:
    """Assert zero exact or normalized answer overlap between train and test."""
    train_norms = {normalize_text(r["answer"]) for r in train_records}
    test_norms = {normalize_text(r["answer"]) for r in test_records}
    overlap = train_norms & test_norms
    if overlap:
        raise AssertionError(
            f"Found {len(overlap)} overlapping texts between train and test! Sample: {list(overlap)[:3]}"
        )


def summarize(name: str, records: List[Dict[str, Any]]) -> None:
    langs = Counter(r["label"]["language"] for r in records)
    scores = Counter(str(r["label"]["score"]) for r in records)
    safety = sum(1 for r in records if r["label"]["safety_flag"])
    followup = sum(1 for r in records if r["label"]["needs_followup"])
    cats = Counter(r["category"] for r in records)
    print(f"\n=== {name} ({len(records)} examples) ===")
    print(f"  Languages : {dict(sorted(langs.items()))}")
    print(f"  Scores    : {dict(sorted(scores.items()))}")
    print(f"  Safety    : {safety}")
    print(f"  Follow-up : {followup}")
    print(f"  Categories: {dict(sorted(cats.items()))}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build bilingual PHQ-9 train and test JSONL datasets.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility.")
    parser.add_argument("--train-size", type=int, default=1500, help="Number of training examples.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "data",
        help="Output directory for train.jsonl and test.jsonl.",
    )
    args = parser.parse_args()

    test_records = get_curated_test_records()
    forbidden_norms = {normalize_text(r["answer"]) for r in test_records}

    train_records = build_train_records(
        seed=args.seed,
        forbidden_norms=forbidden_norms,
        target_size=args.train_size,
    )
    verify_no_overlap(train_records, test_records)

    train_path = args.out_dir / "train.jsonl"
    test_path = args.out_dir / "test.jsonl"
    write_jsonl(train_path, train_records)
    write_jsonl(test_path, test_records)

    summarize("train.jsonl", train_records)
    summarize("test.jsonl", test_records)
    print(f"\nWrote {train_path} and {test_path} with 0 train/test overlaps.")


if __name__ == "__main__":
    main()
