import type { Helpline, ScreeningLanguage } from "./types";

export interface UIStrings {
  topDisclaimer: string;
  needHelpNow: string;
  loadingTitle: string;
  loadingLead: string;

  chooseLanguageLegend: string;
  startTitle: string;
  startLead: string;
  noticeHeading: string;
  noticeItem1: string;
  noticeItem2: string;
  noticeItem3: string;
  consentText: string;
  startButton: string;
  startingButton: string;

  progressText: (item: number, total: number) => string;
  progressAria: (item: number, total: number) => string;
  hinglishNotValidatedBadge: string;
  exitWithoutFinishing: string;
  replayQuestion: string;
  stopSpeaking: string;
  ttsUnsupportedNotice: string;
  missingHindiVoiceNotice: string;
  recordVoiceBtn: string;
  stopRecordingBtn: string;
  recordingStatus: (elapsed: string, max: string) => string;
  recordingMaxReachedNotice: string;
  transcribingStatus: string;
  transcriptReadyHint: string;
  followupPrefix: string;
  followupFallback: string;
  unansweredMovedNotice: string;
  sessionSyncedNotice: string;
  answerLabel: string;
  answerPlaceholder: string;
  answerHint: string;
  sendButton: string;
  checkingButton: string;
  slowHint: string;

  safetyTitle: string;
  safetyPrimaryMessage: string;
  safetyHelplinesHeading: string;
  safetySecondaryNote: string;
  safetyStoppedNotice: string;
  safetyDeleteExplain: string;
  safetyDeletedBanner: string;

  endTitle: string;
  endLead: string;
  endReminderLabel: string;
  endReminderBody: string;
  deleteAnswersBtn: string;
  deletingAnswersBtn: string;
  deletedBanner: string;
  startNewSessionBtn: string;

  helpModalTitle: string;
  helpModalClose: string;
  helpModalCloseAria: string;
  helpModalIntro: string;
  helpModalBackupNote: string;
  callPrefix: string;

  errTitleConnect: string;
  errTitleGeneric: string;
  errServerUnreachable: string;
  errHelplinePrompt: string;
  errEmptyAnswer: string;
  errStartFailed: string;
  errModelRetry: string;
  errDeleteFailed: string;
  errReconnectFailed: string;
  errMicPermissionDenied: string;
  errMicUnsupported: string;
  errEmptyRecording: string;
  errEmptyOrRepeatedTranscript: string;
  errTranscribeFailed: string;

  footerPrefix: string;
  footerOr: string;
}

export const TRANSLATIONS: Record<ScreeningLanguage, UIStrings> = {
  english: {
    topDisclaimer: "Research demo only — NOT a clinical diagnosis tool",
    needHelpNow: "Need help now?",
    loadingTitle: "Loading screening session...",
    loadingLead: "Please wait a moment.",

    chooseLanguageLegend: "Choose your language",
    startTitle: "Bilingual PHQ-9 Mental-Health Screening Demo",
    startLead: "Answer 9 short questions about the past 2 weeks in English, Hindi, or Hinglish.",
    noticeHeading: "Before you begin (Research Demo Notice):",
    noticeItem1:
      "This is a research demo only — NOT a diagnosis tool and cannot replace a doctor or mental health professional.",
    noticeItem2: "We do not ask for your name, phone number, or email.",
    noticeItem3:
      "Your answers are saved anonymously so a human reviewer can check the AI prototype, and you can delete your answers at the end.",
    consentText:
      "I understand that this is a research demo, not a diagnosis tool, and I consent to answer these 9 screening questions anonymously.",
    startButton: "Start Screening",
    startingButton: "Starting session...",

    progressText: (item, total) => `${item} of ${total}`,
    progressAria: (item, total) => `Question ${item} of ${total}`,
    hinglishNotValidatedBadge: "Hinglish wording (not validated)",
    exitWithoutFinishing: "Exit without finishing",
    replayQuestion: "Replay question",
    stopSpeaking: "Stop speaking",
    ttsUnsupportedNotice: "Voice readout is not available in this browser, so questions are shown as text.",
    missingHindiVoiceNotice:
      "No Hindi voice is installed on this device, so questions are shown as text only.",
    recordVoiceBtn: "Tap to speak your answer",
    stopRecordingBtn: "Stop recording",
    recordingStatus: (elapsed, max) => `Recording... ${elapsed} / ${max}`,
    recordingMaxReachedNotice: "Reached the 60-second recording limit. Processing your voice...",
    transcribingStatus: "Processing your voice...",
    transcriptReadyHint: "Check your transcript below — you can edit anything before clicking Send.",
    followupPrefix: "Quick clarification:",
    followupFallback: "Could you clarify roughly how often this happened over the last 2 weeks?",
    unansweredMovedNotice:
      "Your previous question was saved as unanswered for a reviewer to check, and we moved to the next step.",
    sessionSyncedNotice: "We refreshed your progress so you are on the right question.",
    answerLabel: "Type your answer (you can edit before sending):",
    answerPlaceholder: "For example: Not at all / Several days / Nearly every day...",
    answerHint: "Answer naturally about the past 2 weeks.",
    sendButton: "Send Answer",
    checkingButton: "Checking your answer...",
    slowHint: "Still checking your answer — this can take a few seconds. Please wait.",

    safetyTitle: "Support is Available Right Now",
    safetyPrimaryMessage:
      "Thank you for sharing this — you do not have to carry it alone. This screening demo has stopped here because it is not equipped to handle a crisis. Please reach out to a mental health professional, a trusted person near you, or call a free, confidential helpline right now.",
    safetyHelplinesHeading: "Free, Confidential Helplines (Tap to Call)",
    safetySecondaryNote:
      "हिंदी सहायता: यदि आप बहुत कठिन समय से गुज़र रहे हैं या खुद को नुकसान पहुँचाने के विचार आ रहे हैं, तो कृपया अभी Tele-MANAS (14416 / 1800-891-4416) पर निःशुल्क और गोपनीय सहायता के लिए कॉल करें।",
    safetyStoppedNotice:
      "This screening questionnaire has stopped and will not continue. Research demo only — NOT a clinical diagnosis tool.",
    safetyDeleteExplain:
      "You can delete your saved answer text below. Your written answers will be removed, while an anonymous safety alert (without your answer text) will still be kept for the reviewer.",
    safetyDeletedBanner:
      "Your saved answer text has been deleted. An anonymous safety alert (without your answer text) was kept for the reviewer.",

    endTitle: "Thank You for Completing the Screening Demo",
    endLead: "Your responses have been recorded anonymously for review in this research prototype.",
    endReminderLabel: "Reminder:",
    endReminderBody:
      "This is a research demo only — NOT a diagnosis tool. Scores are not shown here and cannot diagnose any mental health condition. If you would like to talk to someone about how you have been feeling, please reach out to a qualified professional or tap Need help now? above.",
    deleteAnswersBtn: "Delete my answers",
    deletingAnswersBtn: "Deleting your answers...",
    deletedBanner: "Your saved answers for this session have been permanently deleted.",
    startNewSessionBtn: "Start a new demo session",

    helpModalTitle: "Free, Confidential Support in India",
    helpModalClose: "Close",
    helpModalCloseAria: "Close helpline information",
    helpModalIntro:
      "If you are feeling overwhelmed, unsafe, or having thoughts of self-harm, please speak with a trusted person, a qualified professional, or call one of these verified helplines:",
    helpModalBackupNote:
      "हिंदी सहायता: यदि आप कठिन समय से गुज़र रहे हैं, तो कृपया निःशुल्क और गोपनीय सहायता के लिए Tele-MANAS (14416 / 1800-891-4416) पर कॉल करें।",
    callPrefix: "Call",

    errTitleConnect: "Unable to connect",
    errTitleGeneric: "Please try again",
    errServerUnreachable:
      "We could not reach the server right now. Your answer is still in the box — please try sending again.",
    errHelplinePrompt: "If you need support right now, please call a helpline directly:",
    errEmptyAnswer: "Please type your answer before sending.",
    errStartFailed: "We could not start the session right now. Please try again.",
    errModelRetry: "We could not read that response clearly. Please try sending your answer again.",
    errDeleteFailed: "We could not delete your answers right now. Please try again.",
    errReconnectFailed: "We could not reconnect to your previous session. Please try again.",
    errMicPermissionDenied:
      "Microphone permission was denied. Please allow microphone access in your browser, or type your answer below.",
    errMicUnsupported: "Voice recording is not supported in this browser. Please type your answer below.",
    errEmptyRecording:
      "We did not hear any audio. Please try recording again or type your answer below.",
    errEmptyOrRepeatedTranscript:
      "We could not clearly catch what you said. Please try recording again or type your answer below.",
    errTranscribeFailed:
      "We could not process your voice recording right now. Please try again or type your answer below.",

    footerPrefix: "Research demo only — NOT a clinical diagnosis tool. In an emergency in India, call",
    footerOr: "or",
  },

  hindi: {
    topDisclaimer: "केवल शोध डेमो — यह कोई चिकित्सीय निदान उपकरण नहीं है",
    needHelpNow: "क्या अभी मदद चाहिए?",
    loadingTitle: "स्क्रीनिंग सत्र लोड हो रहा है...",
    loadingLead: "कृपया एक क्षण प्रतीक्षा करें।",

    chooseLanguageLegend: "अपनी भाषा चुनें",
    startTitle: "द्विभाषी PHQ-9 मानसिक स्वास्थ्य स्क्रीनिंग डेमो",
    startLead: "पिछले 2 हफ्तों के बारे में 9 छोटे सवालों के जवाब अंग्रेज़ी, हिंदी या हिंग्लिश में दें।",
    noticeHeading: "शुरू करने से पहले (शोध डेमो सूचना):",
    noticeItem1:
      "यह केवल एक शोध डेमो है — कोई निदान उपकरण नहीं है, और यह किसी डॉक्टर या मानसिक स्वास्थ्य विशेषज्ञ की जगह नहीं ले सकता।",
    noticeItem2: "हम आपका नाम, फ़ोन नंबर या ईमेल नहीं माँगते हैं।",
    noticeItem3:
      "आपके जवाब बिना किसी पहचान के सहेजे जाते हैं ताकि एक मानव समीक्षक इस AI प्रोटोटाइप की जाँच कर सके, और आप अंत में अपने जवाब हटा सकते हैं।",
    consentText:
      "मैं समझता/समझती हूँ कि यह केवल एक शोध डेमो है, कोई निदान उपकरण नहीं है, और मैं बिना किसी पहचान के इन 9 स्क्रीनिंग सवालों के जवाब देने की सहमति देता/देती हूँ।",
    startButton: "स्क्रीनिंग शुरू करें",
    startingButton: "सत्र शुरू हो रहा है...",

    progressText: (item, total) => `${total} में से ${item}`,
    progressAria: (item, total) => `सवाल ${total} में से ${item}`,
    hinglishNotValidatedBadge: "हिंग्लिश शब्दावली (प्रमाणित नहीं / not validated)",
    exitWithoutFinishing: "पूरा किए बिना बाहर निकलें",
    replayQuestion: "सवाल फिर से सुनें",
    stopSpeaking: "बोलना रोकें",
    ttsUnsupportedNotice: "इस ब्राउज़र में आवाज़ पढ़कर सुनाने की सुविधा उपलब्ध नहीं है, इसलिए सवाल केवल टेक्स्ट में दिखाए जा रहे हैं।",
    missingHindiVoiceNotice:
      "इस डिवाइस पर हिंदी आवाज़ उपलब्ध नहीं है, इसलिए सवाल केवल टेक्स्ट में दिखाए जा रहे हैं।",
    recordVoiceBtn: "बोलकर जवाब देने के लिए टैप करें",
    stopRecordingBtn: "रिकॉर्डिंग रोकें",
    recordingStatus: (elapsed, max) => `रिकॉर्ड हो रहा है... ${elapsed} / ${max}`,
    recordingMaxReachedNotice: "60 सेकंड की रिकॉर्डिंग सीमा पूरी हो गई। आपकी आवाज़ समझी जा रही है...",
    transcribingStatus: "आपकी आवाज़ समझी जा रही है...",
    transcriptReadyHint: "नीचे लिखा हुआ टेक्स्ट जाँच लें — भेजने से पहले आप इसमें कोई भी बदलाव कर सकते हैं।",
    followupPrefix: "थोड़ा और स्पष्ट करें:",
    followupFallback: "क्या आप थोड़ा साफ़ बता सकते हैं कि पिछले 2 हफ्तों में यह लगभग कितनी बार हुआ?",
    unansweredMovedNotice:
      "आपका पिछला सवाल समीक्षक की जाँच के लिए अनुत्तरित रूप में सहेजा गया है, और हम अगले सवाल पर बढ़ गए हैं।",
    sessionSyncedNotice: "हमने आपका सत्र ताज़ा कर दिया है ताकि आप सही सवाल पर रहें।",
    answerLabel: "अपना जवाब लिखें (भेजने से पहले आप इसे बदल सकते हैं):",
    answerPlaceholder: "उदाहरण के लिए: बिल्कुल नहीं / कुछ दिन / लगभग हर दिन...",
    answerHint: "पिछले 2 हफ्तों के बारे में स्वाभाविक रूप से जवाब दें।",
    sendButton: "जवाब भेजें",
    checkingButton: "आपके जवाब की जाँच हो रही है...",
    slowHint: "आपके जवाब की जाँच अभी जारी है — इसमें कुछ सेकंड लग सकते हैं। कृपया प्रतीक्षा करें।",

    safetyTitle: "अभी सहायता उपलब्ध है",
    safetyPrimaryMessage:
      "यह साझा करने के लिए धन्यवाद — आपको इसका सामना अकेले नहीं करना है। यह स्क्रीनिंग डेमो यहीं रोक दिया गया है क्योंकि यह संकट की स्थिति संभालने के लिए नहीं बना है। कृपया अभी किसी मानसिक स्वास्थ्य विशेषज्ञ, अपने किसी भरोसेमंद व्यक्ति, या नीचे दी गई निःशुल्क और गोपनीय हेल्पलाइन से संपर्क करें।",
    safetyHelplinesHeading: "निःशुल्क और गोपनीय हेल्पलाइन (कॉल करने के लिए टैप करें)",
    safetySecondaryNote:
      "English support: If you are going through a difficult time or having thoughts of self-harm, please call Tele-MANAS (14416 / 1800-891-4416) right now for free, confidential support.",
    safetyStoppedNotice:
      "यह स्क्रीनिंग प्रश्नावली रोक दी गई है और आगे नहीं बढ़ेगी। केवल शोध डेमो — यह कोई चिकित्सीय निदान उपकरण नहीं है।",
    safetyDeleteExplain:
      "आप नीचे अपने सहेजे गए जवाबों का टेक्स्ट हटा सकते हैं। आपके लिखे हुए जवाब हटा दिए जाएँगे, लेकिन समीक्षक के लिए बिना आपके जवाब के एक गुमनाम सुरक्षा अलर्ट बना रहेगा।",
    safetyDeletedBanner:
      "आपके सहेजे गए जवाबों का टेक्स्ट हटा दिया गया है। समीक्षक के लिए बिना आपके जवाब के एक गुमनाम सुरक्षा अलर्ट रखा गया है।",

    endTitle: "स्क्रीनिंग डेमो पूरा करने के लिए धन्यवाद",
    endLead: "इस शोध प्रोटोटाइप की समीक्षा के लिए आपके जवाब बिना किसी पहचान के दर्ज किए गए हैं।",
    endReminderLabel: "ध्यान दें:",
    endReminderBody:
      "यह केवल एक शोध डेमो है — कोई निदान उपकरण नहीं है। यहाँ कोई स्कोर नहीं दिखाया जाता है और इससे किसी भी मानसिक स्वास्थ्य स्थिति का निदान नहीं हो सकता। यदि आप अपनी भावनाओं के बारे में किसी से बात करना चाहते हैं, तो कृपया किसी योग्य विशेषज्ञ से संपर्क करें या ऊपर 'क्या अभी मदद चाहिए?' पर टैप करें।",
    deleteAnswersBtn: "मेरे जवाब हटाएँ",
    deletingAnswersBtn: "आपके जवाब हटाए जा रहे हैं...",
    deletedBanner: "इस सत्र के आपके सहेजे गए जवाब स्थायी रूप से हटा दिए गए हैं।",
    startNewSessionBtn: "नया डेमो सत्र शुरू करें",

    helpModalTitle: "भारत में निःशुल्क और गोपनीय सहायता",
    helpModalClose: "बंद करें",
    helpModalCloseAria: "हेल्पलाइन जानकारी बंद करें",
    helpModalIntro:
      "यदि आप बहुत परेशान या असुरक्षित महसूस कर रहे हैं, या खुद को नुकसान पहुँचाने के विचार आ रहे हैं, तो कृपया किसी भरोसेमंद व्यक्ति, योग्य विशेषज्ञ से बात करें, या इन सत्यापित हेल्पलाइन पर कॉल करें:",
    helpModalBackupNote:
      "English support: If you are going through a difficult time, please call Tele-MANAS (14416 / 1800-891-4416) for free, confidential support.",
    callPrefix: "कॉल करें",

    errTitleConnect: "संपर्क नहीं हो सका",
    errTitleGeneric: "कृपया फिर से प्रयास करें",
    errServerUnreachable:
      "अभी सर्वर से संपर्क नहीं हो सका। आपका जवाब बॉक्स में सुरक्षित है — कृपया फिर से भेजने का प्रयास करें।",
    errHelplinePrompt: "यदि आपको अभी सहायता की आवश्यकता है, तो कृपया सीधे हेल्पलाइन पर कॉल करें:",
    errEmptyAnswer: "कृपया भेजने से पहले अपना जवाब लिखें।",
    errStartFailed: "अभी सत्र शुरू नहीं हो सका। कृपया फिर से प्रयास करें।",
    errModelRetry: "हम उस जवाब को ठीक से समझ नहीं सके। कृपया अपना जवाब फिर से भेजने का प्रयास करें।",
    errDeleteFailed: "अभी आपके जवाब हटाए नहीं जा सके। कृपया फिर से प्रयास करें।",
    errReconnectFailed: "हम आपके पिछले सत्र से दोबारा जुड़ नहीं सके। कृपया फिर से प्रयास करें।",
    errMicPermissionDenied:
      "माइक्रोफ़ोन की अनुमति नहीं मिली। कृपया ब्राउज़र में माइक्रोफ़ोन की अनुमति दें, या नीचे अपना जवाब टाइप करें।",
    errMicUnsupported: "इस ब्राउज़र में आवाज़ रिकॉर्डिंग समर्थित नहीं है। कृपया नीचे अपना जवाब टाइप करें।",
    errEmptyRecording:
      "कोई आवाज़ सुनाई नहीं दी। कृपया फिर से रिकॉर्ड करें या नीचे अपना जवाब टाइप करें।",
    errEmptyOrRepeatedTranscript:
      "आपकी बात साफ़ समझ नहीं आई। कृपया फिर से रिकॉर्ड करें या नीचे अपना जवाब टाइप करें।",
    errTranscribeFailed:
      "अभी आपकी आवाज़ रिकॉर्डिंग प्रोसेस नहीं हो सकी। कृपया फिर से प्रयास करें या नीचे अपना जवाब टाइप करें।",

    footerPrefix:
      "केवल शोध डेमो — यह कोई चिकित्सीय निदान उपकरण नहीं है। भारत में आपात स्थिति में कॉल करें:",
    footerOr: "या",
  },

  hinglish: {
    topDisclaimer: "Sirf research demo hai — ye koi medical diagnosis tool nahi hai",
    needHelpNow: "Abhi madad chahiye?",
    loadingTitle: "Screening session load ho raha hai...",
    loadingLead: "Kripya thoda intezaar karein.",

    chooseLanguageLegend: "Apni bhasha chunein",
    startTitle: "Bilingual PHQ-9 Mental-Health Screening Demo",
    startLead:
      "Pichle 2 hafton ke baare mein 9 chhote sawalon ke jawab English, Hindi, ya Hinglish mein dein.",
    noticeHeading: "Shuru karne se pehle (Research Demo Notice):",
    noticeItem1:
      "Ye sirf ek research demo hai — koi diagnosis tool nahi hai, aur ye kisi doctor ya mental health professional ki jagah nahi le sakta.",
    noticeItem2: "Hum aapka naam, phone number, ya email nahi maangte hain.",
    noticeItem3:
      "Aapke jawab bina kisi pehchaan ke save kiye jaate hain taaki ek human reviewer is AI prototype ko check kar sake, aur aap aakhir mein apne jawab delete kar sakte hain.",
    consentText:
      "Main samajhta/samajhti hoon ki ye sirf ek research demo hai, koi diagnosis tool nahi hai, aur main bina kisi pehchaan ke in 9 screening sawalon ke jawab dene ki sahmati deta/deti hoon.",
    startButton: "Screening Shuru Karein",
    startingButton: "Session shuru ho raha hai...",

    progressText: (item, total) => `${total} mein se ${item}`,
    progressAria: (item, total) => `Sawal ${total} mein se ${item}`,
    hinglishNotValidatedBadge: "Hinglish wording (not validated — pramanit nahi)",
    exitWithoutFinishing: "Poora kiye bina bahar niklein",
    replayQuestion: "Sawal phir se sunein",
    stopSpeaking: "Bolna rokein",
    ttsUnsupportedNotice:
      "Is browser mein voice readout available nahi hai, isliye sawal sirf text mein dikhaye ja rahe hain.",
    missingHindiVoiceNotice:
      "Is device par Hindi voice installed nahi hai, isliye sawal sirf text mein dikhaye ja rahe hain.",
    recordVoiceBtn: "Bolkar jawab dene ke liye tap karein",
    stopRecordingBtn: "Recording rokein",
    recordingStatus: (elapsed, max) => `Record ho raha hai... ${elapsed} / ${max}`,
    recordingMaxReachedNotice: "60 second ki recording limit poori ho gayi. Aapki aawaz process ho rahi hai...",
    transcribingStatus: "Aapki aawaz samjhi ja rahi hai...",
    transcriptReadyHint: "Neeche likha transcript check karein — bhejne se pehle aap ise edit kar sakte hain.",
    followupPrefix: "Thoda aur clear karein:",
    followupFallback:
      "Kya aap thoda clear bata sakte hain ki pichle 2 hafton mein ye lagbhag kitni baar hua?",
    unansweredMovedNotice:
      "Aapka pichla sawal reviewer ki jaanch ke liye unanswered save kiya gaya hai, aur hum agle sawal par badh gaye hain.",
    sessionSyncedNotice: "Humne aapka session refresh kar diya hai taaki aap sahi sawal par rahein.",
    answerLabel: "Apna jawab likhein (bhejne se pehle aap ise edit kar sakte hain):",
    answerPlaceholder: "Jaise: Bilkul nahi / Kuch din aisa laga / Lagbhag har roz...",
    answerHint: "Pichle 2 hafton ke baare mein naturally jawab dein.",
    sendButton: "Jawab Bhejein",
    checkingButton: "Aapka jawab check ho raha hai...",
    slowHint: "Aapka jawab abhi check ho raha hai — isme kuch second lag sakte hain. Kripya intezaar karein.",

    safetyTitle: "Abhi Madad Uplabdh Hai",
    safetyPrimaryMessage:
      "Ye share karne ke liye shukriya — aapko iska samna akele nahi karna hai. Ye screening demo yahin rok diya gaya hai kyunki ye crisis handle karne ke liye nahi bana hai. Kripya abhi kisi mental health professional, apne kisi bharosemand vyakti, ya neeche di gayi free aur confidential helpline par baat karein.",
    safetyHelplinesHeading: "Free aur Confidential Helplines (Call karne ke liye tap karein)",
    safetySecondaryNote:
      "हिंदी सहायता: यदि आप बहुत कठिन समय से गुज़र रहे हैं या खुद को नुकसान पहुँचाने के विचार आ रहे हैं, तो कृपया अभी Tele-MANAS (14416 / 1800-891-4416) पर निःशुल्क और गोपनीय सहायता के लिए कॉल करें।",
    safetyStoppedNotice:
      "Ye screening questionnaire rok diya gaya hai aur aage nahi badhega. Sirf research demo hai — ye koi medical diagnosis tool nahi hai.",
    safetyDeleteExplain:
      "Aap neeche apne save kiye gaye jawabon ka text delete kar sakte hain. Aapke likhe hue jawab hata diye jayenge, lekin reviewer ke liye bina aapke jawab ke ek anonymous safety alert bana rahega.",
    safetyDeletedBanner:
      "Aapke save kiye gaye jawabon ka text delete kar diya gaya hai. Reviewer ke liye bina aapke jawab ke ek anonymous safety alert rakha gaya hai.",

    endTitle: "Screening Demo Poora Karne ke Liye Shukriya",
    endLead: "Is research prototype ke review ke liye aapke jawab bina kisi pehchaan ke save kar liye gaye hain.",
    endReminderLabel: "Yaad rakhein:",
    endReminderBody:
      "Ye sirf ek research demo hai — koi diagnosis tool nahi hai. Yahan koi score nahi dikhaya jaata aur ye kisi mental health condition ka diagnosis nahi kar sakta. Agar aap apni feelings ke baare mein kisi se baat karna chahte hain, toh kripya kisi qualified professional se milein ya upar 'Abhi madad chahiye?' par tap karein.",
    deleteAnswersBtn: "Mere jawab delete karein",
    deletingAnswersBtn: "Aapke jawab delete ho rahe hain...",
    deletedBanner: "Is session ke aapke save kiye gaye jawab hamesha ke liye delete kar diye gaye hain.",
    startNewSessionBtn: "Naya demo session shuru karein",

    helpModalTitle: "India mein Free aur Confidential Madad",
    helpModalClose: "Band karein",
    helpModalCloseAria: "Helpline jankari band karein",
    helpModalIntro:
      "Agar aap bahut pareshan ya unsafe feel kar rahe hain, ya khud ko nuksan pahunchane ke khayal aa rahe hain, toh kripya kisi bharosemand vyakti, qualified professional se baat karein, ya in verified helplines par call karein:",
    helpModalBackupNote:
      "हिंदी सहायता: यदि आप कठिन समय से गुज़र रहे हैं, तो कृपया निःशुल्क और गोपनीय सहायता के लिए Tele-MANAS (14416 / 1800-891-4416) पर कॉल करें।",
    callPrefix: "Call karein",

    errTitleConnect: "Connect nahi ho saka",
    errTitleGeneric: "Kripya phir se koshish karein",
    errServerUnreachable:
      "Abhi server se connection nahi ho saka. Aapka jawab box mein safe hai — kripya phir se bhejne ki koshish karein.",
    errHelplinePrompt: "Agar aapko abhi madad chahiye, toh kripya seedhe helpline par call karein:",
    errEmptyAnswer: "Kripya bhejne se pehle apna jawab likhein.",
    errStartFailed: "Abhi session shuru nahi ho saka. Kripya phir se koshish karein.",
    errModelRetry: "Hum us jawab ko theek se padh nahi sake. Kripya apna jawab phir se bhejne ki koshish karein.",
    errDeleteFailed: "Abhi aapke jawab delete nahi ho sake. Kripya phir se koshish karein.",
    errReconnectFailed: "Hum aapke pichle session se dobara connect nahi ho sake. Kripya phir se koshish karein.",
    errMicPermissionDenied:
      "Microphone ki permission nahi mili. Kripya browser mein microphone allow karein, ya neeche apna jawab type karein.",
    errMicUnsupported:
      "Is browser mein voice recording supported nahi hai. Kripya neeche apna jawab type karein.",
    errEmptyRecording:
      "Koi aawaz record nahi hui. Kripya phir se record karein ya neeche apna jawab type karein.",
    errEmptyOrRepeatedTranscript:
      "Aapki baat saaf samajh nahi aayi. Kripya phir se record karein ya neeche apna jawab type karein.",
    errTranscribeFailed:
      "Abhi aapki voice recording process nahi ho saki. Kripya phir se koshish karein ya neeche apna jawab type karein.",

    footerPrefix:
      "Sirf research demo hai — ye koi medical diagnosis tool nahi hai. India mein emergency mein call karein:",
    footerOr: "ya",
  },
};

export function localizeHelpline(h: Helpline, language: ScreeningLanguage): { name: string; hours: string } {
  if (language === "english") {
    return { name: h.name, hours: h.hours };
  }
  if (h.tel === "14416") {
    return language === "hindi"
      ? {
          name: "Tele-MANAS (भारत सरकार, स्वास्थ्य मंत्रालय)",
          hours: "24x7, निःशुल्क और गोपनीय (हिंदी, अंग्रेज़ी और क्षेत्रीय भाषाएँ)",
        }
      : {
          name: "Tele-MANAS (Bharat Sarkar, MoHFW)",
          hours: "24x7, free aur confidential (Hindi, English aur regional languages)",
        };
  }
  if (h.tel === "+919999666555") {
    return language === "hindi"
      ? {
          name: "Vandrevala Foundation",
          hours: "24x7, निःशुल्क और गोपनीय (कॉल / व्हाट्सऐप)",
        }
      : {
          name: "Vandrevala Foundation",
          hours: "24x7, free aur confidential (Call / WhatsApp)",
        };
  }
  if (h.tel === "+919152987821") {
    return language === "hindi"
      ? {
          name: "iCALL (टाटा सामाजिक विज्ञान संस्थान)",
          hours: "सोम-शनि, समय बदल सकता है",
        }
      : {
          name: "iCALL (Tata Institute of Social Sciences)",
          hours: "Mon-Sat, samay badal sakta hai",
        };
  }
  if (h.tel === "112") {
    return language === "hindi"
      ? {
          name: "आपातकालीन सेवाएँ (India ERSS)",
          hours: "24x7 देशव्यापी आपातकालीन सेवा",
        }
      : {
          name: "Emergency Services (India ERSS)",
          hours: "24x7 deshvyapi emergency seva",
        };
  }
  return { name: h.name, hours: h.hours };
}
