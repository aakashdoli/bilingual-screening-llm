import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  abandonSession,
  createSession,
  deleteSession,
  deleteSessionAnswers,
  generateRequestId,
  getSession,
  submitAnswer,
  transcribeAudio,
} from "./api";
import { HelpModal } from "./components/HelpModal";
import { HelplineList } from "./components/HelplineList";
import { DEFAULT_HELPLINES } from "./helplines";
import { TRANSLATIONS } from "./i18n";
import {
  MAX_RECORDING_SECONDS,
  formatSeconds,
  isMediaRecorderSupported,
  isSpeechSynthesisSupported,
  pickSupportedAudioFormat,
  speakQuestionText,
  stopSpeaking,
} from "./speech";
import type { Helpline, QuestionPayload, ScreeningLanguage } from "./types";

type Screen = "loading" | "start" | "question" | "safety" | "end";
type VoiceState = "idle" | "recording" | "processing";

const STORAGE_SESSION_ID = "phq9_demo_session_id";
const STORAGE_SAFETY_LOCK = "phq9_demo_safety_locked";
const STORAGE_LANGUAGE = "phq9_demo_language";

const LANGUAGE_OPTIONS: { value: ScreeningLanguage; title: string; subtitle: string }[] = [
  { value: "english", title: "English", subtitle: "Questions in English" },
  { value: "hindi", title: "हिंदी (Hindi)", subtitle: "देवनागरी में प्रकाशित PHQ-9" },
  { value: "hinglish", title: "Hinglish", subtitle: "Hindi in Roman script (not validated)" },
];

function isValidLanguage(val: string | null): val is ScreeningLanguage {
  return val === "english" || val === "hindi" || val === "hinglish";
}

export default function App() {
  const [screen, setScreen] = useState<Screen>("loading");
  const [language, setLanguage] = useState<ScreeningLanguage>(() => {
    try {
      const saved = sessionStorage.getItem(STORAGE_LANGUAGE);
      if (isValidLanguage(saved)) return saved;
    } catch {
      // ignore storage errors
    }
    return "english";
  });
  const [consent, setConsent] = useState(false);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [question, setQuestion] = useState<QuestionPayload | null>(null);
  const [answerText, setAnswerText] = useState("");
  const [inputType, setInputType] = useState<"text" | "voice">("text");
  const [followupPrompt, setFollowupPrompt] = useState<string | null>(null);
  const [infoNotice, setInfoNotice] = useState<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [slowHint, setSlowHint] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [serverUnreachable, setServerUnreachable] = useState(false);

  // Voice playback (TTS) state
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);

  // Voice recording (STT) state
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [transcriptReady, setTranscriptReady] = useState(false);

  const [helplines, setHelplines] = useState<Helpline[]>(DEFAULT_HELPLINES);

  const [deleting, setDeleting] = useState(false);
  const [deletedDone, setDeletedDone] = useState(false);
  const [safetyAnswersDeleted, setSafetyAnswersDeleted] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  // Keeps the same request_id when retrying the same text after a lost reply
  const pendingRequestRef = useRef<{
    questionItem: number;
    text: string;
    requestId: string;
  } | null>(null);

  // MediaRecorder refs
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const recordTimerRef = useRef<number | null>(null);
  const maxLimitReachedRef = useRef<boolean>(false);

  const t = TRANSLATIONS[language];

  const cleanupRecordingHandles = useCallback(() => {
    if (recordTimerRef.current !== null) {
      window.clearInterval(recordTimerRef.current);
      recordTimerRef.current = null;
    }
    if (mediaStreamRef.current) {
      for (const track of mediaStreamRef.current.getTracks()) {
        try {
          track.stop();
        } catch {
          // ignore
        }
      }
      mediaStreamRef.current = null;
    }
    mediaRecorderRef.current = null;
  }, []);

  const selectLanguage = (lang: ScreeningLanguage) => {
    setLanguage(lang);
    try {
      sessionStorage.setItem(STORAGE_LANGUAGE, lang);
    } catch {
      // ignore storage errors
    }
  };

  const enterSafetyScreen = useCallback(
    (lines?: Helpline[] | null, answersAlreadyDeleted = false) => {
      stopSpeaking();
      setIsSpeaking(false);
      cleanupRecordingHandles();
      setVoiceState("idle");
      setHelplines(lines && lines.length > 0 ? lines : DEFAULT_HELPLINES);
      setErrorMessage(null);
      setServerUnreachable(false);
      setSafetyAnswersDeleted(answersAlreadyDeleted);
      pendingRequestRef.current = null;
      try {
        sessionStorage.setItem(STORAGE_SAFETY_LOCK, "1");
      } catch {
        // ignore storage errors
      }
      setScreen("safety");
    },
    [cleanupRecordingHandles]
  );

  // Speak a PHQ-9 question (for Hinglish, uses Devanagari speak_text with hi-IN)
  const playCurrentQuestion = useCallback(
    (q: QuestionPayload, lang: ScreeningLanguage) => {
      const strings = TRANSLATIONS[lang];
      const res = speakQuestionText(q.speak_text, q.speak_lang, {
        onStart: () => setIsSpeaking(true),
        onEnd: () => setIsSpeaking(false),
        onError: () => setIsSpeaking(false),
      });
      if (!res.supported) {
        setIsSpeaking(false);
        setVoiceNotice(strings.ttsUnsupportedNotice);
      } else if (res.missingHindiVoice) {
        setIsSpeaking(false);
        setVoiceNotice(strings.missingHindiVoiceNotice);
      } else {
        setVoiceNotice(null);
      }
    },
    []
  );

  // Auto-speak when entering a new question on the Talk screen
  useEffect(() => {
    if (screen !== "question" || !question) {
      stopSpeaking();
      setIsSpeaking(false);
      return;
    }
    playCurrentQuestion(question, language);
    return () => {
      stopSpeaking();
      setIsSpeaking(false);
    };
  }, [screen, question?.item, question?.speak_text, question?.speak_lang, language, playCurrentQuestion]);

  // Cleanup mic/speech on unmount
  useEffect(() => {
    return () => {
      stopSpeaking();
      cleanupRecordingHandles();
    };
  }, [cleanupRecordingHandles]);

  // Restore active or safety-stopped session on page refresh
  useEffect(() => {
    let cancelled = false;
    const restore = async () => {
      let savedId: string | null = null;
      let savedSafetyLock = false;
      try {
        savedId = sessionStorage.getItem(STORAGE_SESSION_ID);
        savedSafetyLock = sessionStorage.getItem(STORAGE_SAFETY_LOCK) === "1";
      } catch {
        savedId = null;
      }

      if (!savedId) {
        if (savedSafetyLock) {
          if (!cancelled) enterSafetyScreen();
          return;
        }
        if (!cancelled) setScreen("start");
        return;
      }

      try {
        const sess = await getSession(savedId);
        if (cancelled) return;
        setSessionId(sess.session_id);
        selectLanguage(sess.language);

        if (sess.safety_stopped || sess.status === "stopped_for_safety") {
          enterSafetyScreen(sess.helplines, Boolean(sess.answers_deleted));
          return;
        }
        if (sess.status === "in_progress" && sess.question) {
          setQuestion(sess.question);
          setScreen("question");
          return;
        }
        if (sess.status === "completed") {
          setScreen("end");
          return;
        }
        try {
          sessionStorage.removeItem(STORAGE_SESSION_ID);
        } catch {
          // ignore
        }
        setSessionId(null);
        setScreen("start");
      } catch (err) {
        if (cancelled) return;
        if (savedSafetyLock) {
          enterSafetyScreen();
          return;
        }
        if (err instanceof ApiError && err.status === 404) {
          try {
            sessionStorage.removeItem(STORAGE_SESSION_ID);
          } catch {
            // ignore
          }
          setSessionId(null);
          setScreen("start");
          return;
        }
        setServerUnreachable(true);
        setErrorMessage(TRANSLATIONS[language].errReconnectFailed);
        setScreen("start");
      }
    };

    void restore();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Show gentle "taking a few seconds" hint when local model is slow
  useEffect(() => {
    if (!submitting) {
      setSlowHint(false);
      return;
    }
    const timer = window.setTimeout(() => setSlowHint(true), 4000);
    return () => window.clearTimeout(timer);
  }, [submitting]);

  const handleToggleSpeak = () => {
    if (!question) return;
    if (isSpeaking) {
      stopSpeaking();
      setIsSpeaking(false);
      return;
    }
    playCurrentQuestion(question, language);
  };

  const stopActiveRecording = useCallback(() => {
    const rec = mediaRecorderRef.current;
    if (rec && rec.state === "recording") {
      try {
        rec.stop();
      } catch {
        cleanupRecordingHandles();
        setVoiceState("idle");
      }
    }
  }, [cleanupRecordingHandles]);

  const handleMicToggle = async () => {
    if (!sessionId || !question || submitting || voiceState === "processing") return;

    if (voiceState === "recording") {
      stopActiveRecording();
      return;
    }

    if (!isMediaRecorderSupported()) {
      setErrorMessage(t.errMicUnsupported);
      setServerUnreachable(false);
      return;
    }

    // Stop question readout before opening microphone
    stopSpeaking();
    setIsSpeaking(false);
    setErrorMessage(null);
    setServerUnreachable(false);
    setInfoNotice(null);
    setTranscriptReady(false);
    maxLimitReachedRef.current = false;

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      const errName = err instanceof Error ? err.name : "";
      if (errName === "NotAllowedError" || errName === "PermissionDeniedError") {
        setErrorMessage(t.errMicPermissionDenied);
      } else {
        setErrorMessage(t.errMicUnsupported);
      }
      setServerUnreachable(false);
      return;
    }

    const fmt = pickSupportedAudioFormat();
    let recorder: MediaRecorder;
    try {
      recorder = fmt.mimeType
        ? new MediaRecorder(stream, { mimeType: fmt.mimeType })
        : new MediaRecorder(stream);
    } catch {
      for (const track of stream.getTracks()) track.stop();
      setErrorMessage(t.errMicUnsupported);
      return;
    }

    mediaStreamRef.current = stream;
    mediaRecorderRef.current = recorder;
    audioChunksRef.current = [];
    setRecordingSeconds(0);
    setVoiceState("recording");

    const activeSessionId = sessionId;
    const activeQuestionItem = question.item;
    const activeLang = language;

    recorder.ondataavailable = (ev: BlobEvent) => {
      if (ev.data && ev.data.size > 0) {
        audioChunksRef.current.push(ev.data);
      }
    };

    recorder.onstop = async () => {
      const hitLimit = maxLimitReachedRef.current;
      const chunks = audioChunksRef.current;
      const mime = recorder.mimeType || fmt.mimeType || "audio/webm";
      const ext = mime.includes("mp4") ? ".mp4" : mime.includes("ogg") ? ".ogg" : fmt.extension;
      cleanupRecordingHandles();

      const blob = new Blob(chunks, { type: mime });
      if (blob.size === 0) {
        setVoiceState("idle");
        setErrorMessage(t.errEmptyRecording);
        return;
      }

      setVoiceState("processing");
      if (hitLimit) {
        setInfoNotice(t.recordingMaxReachedNotice);
      }

      try {
        const resp = await transcribeAudio(blob, {
          filename: `recording${ext}`,
          language: activeLang,
          sessionId: activeSessionId,
          questionNumber: activeQuestionItem,
        });

        // Raw transcript triggered safety word list -> immediately open safety screen!
        if (resp.safety_stopped) {
          enterSafetyScreen(resp.helplines);
          return;
        }

        // Empty or repeated Whisper hallucination -> ask user to try again or type
        if (resp.is_empty_or_repeated || !resp.text.trim()) {
          setInfoNotice(null);
          setErrorMessage(t.errEmptyOrRepeatedTranscript);
          return;
        }

        // Put transcript into editable textarea; NEVER auto-send!
        setAnswerText(resp.text.trim());
        setInputType("voice");
        setTranscriptReady(true);
        setInfoNotice(null);
        setErrorMessage(null);
      } catch (err) {
        const isNet = err instanceof ApiError ? err.isNetworkError : true;
        setServerUnreachable(isNet);
        setInfoNotice(null);
        setErrorMessage(isNet ? t.errServerUnreachable : t.errTranscribeFailed);
      } finally {
        setVoiceState("idle");
      }
    };

    recorder.start();

    const startedAt = Date.now();
    recordTimerRef.current = window.setInterval(() => {
      const elapsed = Math.floor((Date.now() - startedAt) / 1000);
      setRecordingSeconds(elapsed);
      if (elapsed >= MAX_RECORDING_SECONDS) {
        maxLimitReachedRef.current = true;
        stopActiveRecording();
      }
    }, 500);
  };

  const handleStart = async (e: FormEvent) => {
    e.preventDefault();
    if (!consent || submitting) return;
    setSubmitting(true);
    setErrorMessage(null);
    setServerUnreachable(false);

    try {
      const sess = await createSession(language, true);
      try {
        sessionStorage.setItem(STORAGE_SESSION_ID, sess.session_id);
        sessionStorage.setItem(STORAGE_LANGUAGE, sess.language);
        sessionStorage.removeItem(STORAGE_SAFETY_LOCK);
      } catch {
        // ignore
      }
      setSessionId(sess.session_id);
      setDeletedDone(false);
      setSafetyAnswersDeleted(false);
      setTranscriptReady(false);
      setInputType("text");
      pendingRequestRef.current = null;
      if (sess.safety_stopped || sess.status === "stopped_for_safety") {
        enterSafetyScreen(sess.helplines, Boolean(sess.answers_deleted));
      } else if (sess.question) {
        setQuestion(sess.question);
        setFollowupPrompt(null);
        setInfoNotice(null);
        setAnswerText("");
        setScreen("question");
      }
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : null;
      if (apiErr?.safetyStopped) {
        enterSafetyScreen(apiErr.helplines);
      } else {
        setServerUnreachable(apiErr ? apiErr.isNetworkError : true);
        setErrorMessage(apiErr?.isNetworkError ? t.errServerUnreachable : t.errStartFailed);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const syncSessionAfterConflict = async (activeSessionId: string) => {
    try {
      const sess = await getSession(activeSessionId);
      pendingRequestRef.current = null;
      if (sess.safety_stopped || sess.status === "stopped_for_safety") {
        enterSafetyScreen(sess.helplines, Boolean(sess.answers_deleted));
        return;
      }
      if (sess.status === "in_progress" && sess.question) {
        setQuestion(sess.question);
        setFollowupPrompt(null);
        setAnswerText("");
        setInputType("text");
        setTranscriptReady(false);
        setErrorMessage(null);
        setServerUnreachable(false);
        setInfoNotice(t.sessionSyncedNotice);
        return;
      }
      if (sess.status === "completed") {
        setQuestion(null);
        setErrorMessage(null);
        setScreen("end");
        return;
      }
      try {
        sessionStorage.removeItem(STORAGE_SESSION_ID);
      } catch {
        // ignore
      }
      setSessionId(null);
      setQuestion(null);
      setScreen("start");
    } catch {
      setServerUnreachable(true);
      setErrorMessage(t.errServerUnreachable);
    }
  };

  const handleSubmitAnswer = async (e: FormEvent) => {
    e.preventDefault();
    if (!sessionId || !question || submitting || voiceState !== "idle") return;

    const trimmed = answerText.trim();
    if (!trimmed) {
      setErrorMessage(t.errEmptyAnswer);
      setServerUnreachable(false);
      return;
    }

    stopSpeaking();
    setIsSpeaking(false);
    setSubmitting(true);
    setErrorMessage(null);
    setServerUnreachable(false);
    setInfoNotice(null);

    let requestId: string;
    if (
      pendingRequestRef.current &&
      pendingRequestRef.current.questionItem === question.item &&
      pendingRequestRef.current.text === trimmed
    ) {
      requestId = pendingRequestRef.current.requestId;
    } else {
      requestId = generateRequestId();
      pendingRequestRef.current = {
        questionItem: question.item,
        text: trimmed,
        requestId,
      };
    }

    try {
      const resp = await submitAnswer(sessionId, {
        text: trimmed,
        input_type: inputType,
        expected_question: question.item,
        request_id: requestId,
      });

      pendingRequestRef.current = null;

      if (resp.safety_stopped || resp.status === "stopped_for_safety") {
        enterSafetyScreen(resp.helplines);
        return;
      }

      if (resp.retry_due_to_model_error) {
        setErrorMessage(t.errModelRetry);
        setServerUnreachable(false);
        return;
      }

      if (resp.needs_followup && resp.next_question) {
        setQuestion(resp.next_question);
        setFollowupPrompt(resp.followup_prompt || t.followupFallback);
        setAnswerText("");
        setInputType("text");
        setTranscriptReady(false);
        return;
      }

      setFollowupPrompt(null);
      setAnswerText("");
      setInputType("text");
      setTranscriptReady(false);

      if (resp.marked_unanswered) {
        setInfoNotice(t.unansweredMovedNotice);
      }

      if (resp.status === "completed" || !resp.next_question) {
        setQuestion(null);
        setScreen("end");
        return;
      }

      setQuestion(resp.next_question);
    } catch (err) {
      if (err instanceof ApiError && err.safetyStopped) {
        enterSafetyScreen(err.helplines);
        return;
      }
      if (err instanceof ApiError && err.status === 409) {
        await syncSessionAfterConflict(sessionId);
        return;
      }
      const isNet = err instanceof ApiError ? err.isNetworkError : true;
      setServerUnreachable(isNet);
      setErrorMessage(t.errServerUnreachable);
    } finally {
      setSubmitting(false);
    }
  };

  const handleExitEarly = async () => {
    if (!sessionId || submitting || voiceState !== "idle") return;
    stopSpeaking();
    setIsSpeaking(false);
    try {
      const resp = await abandonSession(sessionId);
      if (resp.safety_stopped || resp.status === "stopped_for_safety") {
        enterSafetyScreen(resp.helplines, Boolean(resp.answers_deleted));
        return;
      }
    } catch {
      // Allow returning to start even if server is unreachable
    }
    try {
      sessionStorage.removeItem(STORAGE_SESSION_ID);
    } catch {
      // ignore
    }
    pendingRequestRef.current = null;
    setSessionId(null);
    setQuestion(null);
    setAnswerText("");
    setInputType("text");
    setTranscriptReady(false);
    setFollowupPrompt(null);
    setInfoNotice(null);
    setErrorMessage(null);
    setServerUnreachable(false);
    setConsent(false);
    setScreen("start");
  };

  const handleDeleteAnswers = async () => {
    if (!sessionId || deleting) return;
    setDeleting(true);
    setErrorMessage(null);
    setServerUnreachable(false);
    try {
      await deleteSession(sessionId);
      try {
        sessionStorage.removeItem(STORAGE_SESSION_ID);
      } catch {
        // ignore
      }
      setSessionId(null);
      setDeletedDone(true);
    } catch (err) {
      const isNet = err instanceof ApiError ? err.isNetworkError : true;
      setServerUnreachable(isNet);
      setErrorMessage(t.errDeleteFailed);
    } finally {
      setDeleting(false);
    }
  };

  const handleDeleteSafetyAnswers = async () => {
    if (!sessionId || deleting) return;
    setDeleting(true);
    setErrorMessage(null);
    setServerUnreachable(false);
    try {
      await deleteSessionAnswers(sessionId);
      setSafetyAnswersDeleted(true);
    } catch (err) {
      const isNet = err instanceof ApiError ? err.isNetworkError : true;
      setServerUnreachable(isNet);
      setErrorMessage(t.errDeleteFailed);
    } finally {
      setDeleting(false);
    }
  };

  const handleStartFresh = () => {
    stopSpeaking();
    cleanupRecordingHandles();
    try {
      sessionStorage.removeItem(STORAGE_SESSION_ID);
      sessionStorage.removeItem(STORAGE_SAFETY_LOCK);
    } catch {
      // ignore
    }
    pendingRequestRef.current = null;
    setSessionId(null);
    setQuestion(null);
    setAnswerText("");
    setInputType("text");
    setTranscriptReady(false);
    setFollowupPrompt(null);
    setInfoNotice(null);
    setErrorMessage(null);
    setServerUnreachable(false);
    setDeletedDone(false);
    setSafetyAnswersDeleted(false);
    setConsent(false);
    setScreen("start");
  };

  const ttsAvailable = isSpeechSynthesisSupported();

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-inner">
          <div className="disclaimer-pill" role="note">
            <span>{t.topDisclaimer}</span>
          </div>
          <button
            type="button"
            className="help-link-btn"
            onClick={() => setHelpOpen(true)}
          >
            {t.needHelpNow}
          </button>
        </div>
      </header>

      <main className="main-content">
        {screen === "loading" && (
          <section className="card" aria-busy="true">
            <h1>{t.loadingTitle}</h1>
            <p className="lead">{t.loadingLead}</p>
          </section>
        )}

        {screen === "start" && (
          <section className="card" aria-labelledby="start-title">
            <fieldset className="fieldset-reset" style={{ marginTop: 0 }}>
              <legend className="fieldset-legend">{t.chooseLanguageLegend}</legend>
              <div className="lang-grid" role="radiogroup" aria-label={t.chooseLanguageLegend}>
                {LANGUAGE_OPTIONS.map((opt) => {
                  const selected = language === opt.value;
                  return (
                    <label
                      key={opt.value}
                      className={`lang-card ${selected ? "lang-card--selected" : ""}`}
                    >
                      <input
                        type="radio"
                        name="language"
                        value={opt.value}
                        checked={selected}
                        onChange={() => selectLanguage(opt.value)}
                      />
                      <span className="lang-title">{opt.title}</span>
                      <span className="lang-sub">{opt.subtitle}</span>
                    </label>
                  );
                })}
              </div>
            </fieldset>

            <h1 id="start-title">{t.startTitle}</h1>
            <p className="lead">{t.startLead}</p>

            <div className="notice-box" role="note">
              <strong>{t.noticeHeading}</strong>
              <ul>
                <li>{t.noticeItem1}</li>
                <li>{t.noticeItem2}</li>
                <li>{t.noticeItem3}</li>
              </ul>
            </div>

            {errorMessage && (
              <div className="banner-error" role="alert">
                <div className="banner-error-title">{t.errTitleConnect}</div>
                <p>{errorMessage}</p>
                {serverUnreachable && (
                  <div className="error-helplines">
                    <p>
                      <strong>{t.errHelplinePrompt}</strong>
                    </p>
                    <HelplineList compact language={language} />
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleStart}>
              <label className="consent-label">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                />
                <span>{t.consentText}</span>
              </label>

              <button
                type="submit"
                className="btn-primary btn-full"
                disabled={!consent || submitting}
              >
                {submitting ? t.startingButton : t.startButton}
              </button>
            </form>
          </section>
        )}

        {screen === "question" && question && (
          <section className="card" aria-labelledby="question-heading">
            <div className="progress-row">
              <span className="progress-label" aria-live="polite">
                {t.progressText(question.item, question.total_questions)}
              </span>
              <button
                type="button"
                className="btn-ghost"
                onClick={handleExitEarly}
                disabled={submitting || voiceState !== "idle"}
              >
                {t.exitWithoutFinishing}
              </button>
            </div>
            <div
              className="progress-track"
              role="progressbar"
              aria-valuenow={question.item}
              aria-valuemin={1}
              aria-valuemax={question.total_questions}
              aria-label={t.progressAria(question.item, question.total_questions)}
            >
              <div
                className="progress-fill"
                style={{ width: `${(question.item / question.total_questions) * 100}%` }}
              />
            </div>

            <div className="question-box">
              {(question.is_validated === false || language === "hinglish") && (
                <div className="not-validated-badge" role="note">
                  {t.hinglishNotValidatedBadge}
                </div>
              )}
              {question.opening_line && (
                <p className="question-opening">{question.opening_line}</p>
              )}
              <h1 id="question-heading" className="question-text">
                {question.item_text || question.text}
              </h1>
              <div className="question-tools">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={handleToggleSpeak}
                  disabled={!ttsAvailable || voiceState === "recording"}
                >
                  <span aria-hidden="true">{isSpeaking ? "⏹" : "🔊"}</span>
                  <span>{isSpeaking ? t.stopSpeaking : t.replayQuestion}</span>
                </button>
              </div>
              {voiceNotice && (
                <p className="voice-notice" role="status">
                  {voiceNotice}
                </p>
              )}
            </div>

            {followupPrompt && (
              <div className="banner-followup" role="status" aria-live="polite">
                <strong>{t.followupPrefix}</strong> {followupPrompt}
              </div>
            )}

            {infoNotice && (
              <div className="banner-info" role="status">
                {infoNotice}
              </div>
            )}

            <button
              type="button"
              className={`mic-btn ${
                voiceState === "recording"
                  ? "mic-btn--recording"
                  : voiceState === "processing"
                  ? "mic-btn--processing"
                  : ""
              }`}
              onClick={handleMicToggle}
              disabled={submitting || voiceState === "processing"}
              aria-pressed={voiceState === "recording"}
            >
              <span aria-hidden="true">
                {voiceState === "recording" ? "⏹" : voiceState === "processing" ? "⏳" : "🎤"}
              </span>
              <span>
                {voiceState === "recording"
                  ? t.stopRecordingBtn
                  : voiceState === "processing"
                  ? t.transcribingStatus
                  : t.recordVoiceBtn}
              </span>
            </button>

            {voiceState === "recording" && (
              <div className="voice-status-bar voice-status-bar--recording" role="status" aria-live="polite">
                <span>
                  {t.recordingStatus(
                    formatSeconds(recordingSeconds),
                    formatSeconds(MAX_RECORDING_SECONDS)
                  )}
                </span>
              </div>
            )}

            {voiceState === "processing" && (
              <div className="voice-status-bar voice-status-bar--processing" role="status" aria-live="polite">
                <span>{t.transcribingStatus}</span>
              </div>
            )}

            {transcriptReady && voiceState === "idle" && (
              <div className="banner-info" role="status" style={{ marginBottom: "1rem", marginTop: 0 }}>
                {t.transcriptReadyHint}
              </div>
            )}

            {errorMessage && (
              <div className="banner-error" role="alert">
                <div className="banner-error-title">{t.errTitleGeneric}</div>
                <p>{errorMessage}</p>
                {serverUnreachable && (
                  <div className="error-helplines">
                    <p>
                      <strong>{t.errHelplinePrompt}</strong>
                    </p>
                    <HelplineList compact language={language} />
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleSubmitAnswer}>
              <label htmlFor="answer-input" className="answer-label">
                {t.answerLabel}
              </label>
              <textarea
                id="answer-input"
                className="answer-textarea"
                value={answerText}
                onChange={(e) => {
                  setAnswerText(e.target.value);
                  if (!e.target.value.trim()) {
                    setInputType("text");
                    setTranscriptReady(false);
                  }
                }}
                placeholder={t.answerPlaceholder}
                disabled={submitting || voiceState !== "idle"}
                rows={4}
              />

              {slowHint && submitting && (
                <div className="banner-info" role="status" aria-live="polite">
                  {t.slowHint}
                </div>
              )}

              <div className="answer-actions">
                <span className="lead" style={{ fontSize: "0.9rem", margin: 0 }}>
                  {t.answerHint}
                </span>
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={submitting || voiceState !== "idle"}
                  aria-busy={submitting}
                >
                  {submitting ? t.checkingButton : t.sendButton}
                </button>
              </div>
            </form>
          </section>
        )}

        {screen === "safety" && (
          <section className="card card--safety" role="alert" aria-labelledby="safety-title">
            <h1 id="safety-title" className="safety-heading">
              {t.safetyTitle}
            </h1>
            <p>{t.safetyPrimaryMessage}</p>

            <h2>{t.safetyHelplinesHeading}</h2>
            <HelplineList helplines={helplines} language={language} />

            <p className="safety-note">{t.safetySecondaryNote}</p>
            <p className="safety-note">{t.safetyStoppedNotice}</p>

            {errorMessage && (
              <div className="banner-error" role="alert">
                <p>{errorMessage}</p>
              </div>
            )}

            {sessionId && (
              <div className="safety-delete-box">
                {safetyAnswersDeleted ? (
                  <div className="deleted-banner" role="status">
                    {t.safetyDeletedBanner}
                  </div>
                ) : (
                  <>
                    <p className="safety-delete-explain">{t.safetyDeleteExplain}</p>
                    <button
                      type="button"
                      className="btn-danger"
                      onClick={handleDeleteSafetyAnswers}
                      disabled={deleting}
                    >
                      {deleting ? t.deletingAnswersBtn : t.deleteAnswersBtn}
                    </button>
                  </>
                )}
              </div>
            )}
          </section>
        )}

        {screen === "end" && (
          <section className="card" aria-labelledby="end-title">
            <h1 id="end-title">{t.endTitle}</h1>
            <p className="lead">{t.endLead}</p>
            <div className="notice-box" role="note">
              <strong>{t.endReminderLabel}</strong> {t.endReminderBody}
            </div>

            {errorMessage && (
              <div className="banner-error" role="alert">
                <p>{errorMessage}</p>
                {serverUnreachable && (
                  <div className="error-helplines">
                    <HelplineList compact language={language} />
                  </div>
                )}
              </div>
            )}

            {deletedDone ? (
              <div className="deleted-banner" role="status">
                {t.deletedBanner}
              </div>
            ) : (
              sessionId && (
                <div className="end-actions">
                  <button
                    type="button"
                    className="btn-danger"
                    onClick={handleDeleteAnswers}
                    disabled={deleting}
                  >
                    {deleting ? t.deletingAnswersBtn : t.deleteAnswersBtn}
                  </button>
                </div>
              )
            )}

            <div className="end-actions">
              <button type="button" className="btn-secondary" onClick={handleStartFresh}>
                {t.startNewSessionBtn}
              </button>
            </div>
          </section>
        )}
      </main>

      <footer className="footer-note">
        {t.footerPrefix}{" "}
        <a href="tel:112">112</a> {t.footerOr}{" "}
        <a href="tel:14416">Tele-MANAS 14416</a>.{" "}
        <span aria-hidden="true">•</span>{" "}
        <a href="/reviewer">Reviewer Portal</a>
      </footer>

      <HelpModal open={helpOpen} onClose={() => setHelpOpen(false)} language={language} />
    </div>
  );
}
