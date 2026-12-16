import { FormEvent, useEffect, useRef, useState } from "react";
import {
  ApiError,
  abandonSession,
  createSession,
  deleteSession,
  deleteSessionAnswers,
  generateRequestId,
  getSession,
  submitAnswer,
} from "./api";
import { HelpModal } from "./components/HelpModal";
import { HelplineList } from "./components/HelplineList";
import { DEFAULT_HELPLINES } from "./helplines";
import { TRANSLATIONS } from "./i18n";
import type { Helpline, QuestionPayload, ScreeningLanguage } from "./types";

type Screen = "loading" | "start" | "question" | "safety" | "end";

const STORAGE_SESSION_ID = "phq9_demo_session_id";
const STORAGE_SAFETY_LOCK = "phq9_demo_safety_locked";
const STORAGE_LANGUAGE = "phq9_demo_language";

const LANGUAGE_OPTIONS: { value: ScreeningLanguage; title: string; subtitle: string }[] = [
  { value: "english", title: "English", subtitle: "Questions in English" },
  { value: "hindi", title: "हिंदी (Hindi)", subtitle: "देवनागरी में प्रश्न" },
  { value: "hinglish", title: "Hinglish", subtitle: "Hindi in Roman script" },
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
  const [followupPrompt, setFollowupPrompt] = useState<string | null>(null);
  const [infoNotice, setInfoNotice] = useState<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [slowHint, setSlowHint] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [serverUnreachable, setServerUnreachable] = useState(false);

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

  const t = TRANSLATIONS[language];

  const selectLanguage = (lang: ScreeningLanguage) => {
    setLanguage(lang);
    try {
      sessionStorage.setItem(STORAGE_LANGUAGE, lang);
    } catch {
      // ignore storage errors
    }
  };

  const enterSafetyScreen = (
    lines?: Helpline[] | null,
    answersAlreadyDeleted = false
  ) => {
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
  };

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
        // abandoned -> start fresh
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
      // abandoned -> return to start cleanly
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
    if (!sessionId || !question || submitting) return;

    const trimmed = answerText.trim();
    if (!trimmed) {
      setErrorMessage(t.errEmptyAnswer);
      setServerUnreachable(false);
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);
    setServerUnreachable(false);
    setInfoNotice(null);

    // Keep the exact same request_id if retrying the same text for the same question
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
        input_type: "text",
        expected_question: question.item,
        request_id: requestId,
      });

      // Server responded cleanly -> clear pending retry token
      pendingRequestRef.current = null;

      // On ANY response with safety_stopped true, immediately show the safety screen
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
        return;
      }

      setFollowupPrompt(null);
      setAnswerText("");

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
      // On ANY non-safety 409, reload session from server and show the right question
      if (err instanceof ApiError && err.status === 409) {
        await syncSessionAfterConflict(sessionId);
        return;
      }
      // Keep pendingRequestRef intact so retrying sends the same request_id
      const isNet = err instanceof ApiError ? err.isNetworkError : true;
      setServerUnreachable(isNet);
      setErrorMessage(t.errServerUnreachable);
    } finally {
      setSubmitting(false);
    }
  };

  const handleExitEarly = async () => {
    if (!sessionId || submitting) return;
    try {
      const resp = await abandonSession(sessionId);
      if (resp.safety_stopped || resp.status === "stopped_for_safety") {
        enterSafetyScreen(resp.helplines, Boolean(resp.answers_deleted));
        return;
      }
    } catch {
      // Even if server is unreachable, allow returning to start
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
    setFollowupPrompt(null);
    setInfoNotice(null);
    setErrorMessage(null);
    setServerUnreachable(false);
    setDeletedDone(false);
    setSafetyAnswersDeleted(false);
    setConsent(false);
    setScreen("start");
  };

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
                disabled={submitting}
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
              <h1 id="question-heading" className="question-text">
                {question.text}
              </h1>
              <div className="question-tools">
                <button
                  type="button"
                  className="btn-secondary"
                  disabled
                  aria-disabled="true"
                >
                  {t.replayComingSoon}
                </button>
              </div>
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
              className="mic-coming-soon"
              disabled
              aria-disabled="true"
            >
              <span aria-hidden="true">🎤</span>
              <span>{t.micComingSoonLabel}</span>
              <span className="mic-badge">{t.comingSoonBadge}</span>
            </button>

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
                onChange={(e) => setAnswerText(e.target.value)}
                placeholder={t.answerPlaceholder}
                disabled={submitting}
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
                  disabled={submitting}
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
        <a href="tel:14416">Tele-MANAS 14416</a>.
      </footer>

      <HelpModal open={helpOpen} onClose={() => setHelpOpen(false)} language={language} />
    </div>
  );
}
