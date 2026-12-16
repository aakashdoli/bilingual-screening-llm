import { FormEvent, useEffect, useState } from "react";
import {
  ApiError,
  abandonSession,
  createSession,
  deleteSession,
  generateRequestId,
  getSession,
  submitAnswer,
} from "./api";
import { HelpModal } from "./components/HelpModal";
import { HelplineList } from "./components/HelplineList";
import { DEFAULT_HELPLINES, DEFAULT_SAFE_MESSAGE } from "./helplines";
import type { Helpline, QuestionPayload, ScreeningLanguage } from "./types";

type Screen = "loading" | "start" | "question" | "safety" | "end";

const STORAGE_SESSION_ID = "phq9_demo_session_id";
const STORAGE_SAFETY_LOCK = "phq9_demo_safety_locked";

const LANGUAGE_OPTIONS: { value: ScreeningLanguage; title: string; subtitle: string }[] = [
  { value: "english", title: "English", subtitle: "Questions in English" },
  { value: "hindi", title: "हिंदी (Hindi)", subtitle: "देवनागरी में प्रश्न" },
  { value: "hinglish", title: "Hinglish", subtitle: "Hindi in Roman script" },
];

export default function App() {
  const [screen, setScreen] = useState<Screen>("loading");
  const [language, setLanguage] = useState<ScreeningLanguage>("hinglish");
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

  const [safeMessage, setSafeMessage] = useState<string>(DEFAULT_SAFE_MESSAGE);
  const [helplines, setHelplines] = useState<Helpline[]>(DEFAULT_HELPLINES);

  const [deleting, setDeleting] = useState(false);
  const [deletedDone, setDeletedDone] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  const enterSafetyScreen = (msg?: string | null, lines?: Helpline[] | null) => {
    setSafeMessage(msg || DEFAULT_SAFE_MESSAGE);
    setHelplines(lines && lines.length > 0 ? lines : DEFAULT_HELPLINES);
    setErrorMessage(null);
    setServerUnreachable(false);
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
        setLanguage(sess.language);

        if (sess.safety_stopped || sess.status === "stopped_for_safety") {
          enterSafetyScreen(sess.safe_message, sess.helplines);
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
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Could not reconnect to the screening server."
        );
        setScreen("start");
      }
    };

    void restore();
    return () => {
      cancelled = true;
    };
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
        sessionStorage.removeItem(STORAGE_SAFETY_LOCK);
      } catch {
        // ignore
      }
      setSessionId(sess.session_id);
      setDeletedDone(false);
      if (sess.safety_stopped || sess.status === "stopped_for_safety") {
        enterSafetyScreen(sess.safe_message, sess.helplines);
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
        enterSafetyScreen(apiErr.safeMessage, apiErr.helplines);
      } else {
        setServerUnreachable(apiErr ? apiErr.isNetworkError : true);
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Could not start the screening session. Please try again."
        );
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitAnswer = async (e: FormEvent) => {
    e.preventDefault();
    if (!sessionId || !question || submitting) return;

    const trimmed = answerText.trim();
    if (!trimmed) {
      setErrorMessage("Please type your answer before sending.");
      setServerUnreachable(false);
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);
    setServerUnreachable(false);
    setInfoNotice(null);

    const requestId = generateRequestId();

    try {
      const resp = await submitAnswer(sessionId, {
        text: trimmed,
        input_type: "text",
        expected_question: question.item,
        request_id: requestId,
      });

      // On ANY response with safety_stopped true, immediately show the safety screen
      if (resp.safety_stopped || resp.status === "stopped_for_safety") {
        enterSafetyScreen(resp.safe_message, resp.helplines);
        return;
      }

      if (resp.retry_due_to_model_error && resp.error) {
        setErrorMessage(resp.error);
        setServerUnreachable(false);
        return;
      }

      if (resp.needs_followup && resp.next_question) {
        setQuestion(resp.next_question);
        setFollowupPrompt(
          resp.followup_prompt ||
            "Could you clarify roughly how often this happened over the last 2 weeks?"
        );
        setAnswerText("");
        return;
      }

      setFollowupPrompt(null);
      setAnswerText("");

      if (resp.marked_unanswered) {
        setInfoNotice(
          "Your previous question was saved as unanswered for a reviewer to check, and we moved to the next step."
        );
      }

      if (resp.status === "completed" || !resp.next_question) {
        setQuestion(null);
        setScreen("end");
        return;
      }

      setQuestion(resp.next_question);
    } catch (err) {
      if (err instanceof ApiError && err.safetyStopped) {
        enterSafetyScreen(err.safeMessage, err.helplines);
        return;
      }
      const isNet = err instanceof ApiError ? err.isNetworkError : true;
      setServerUnreachable(isNet);
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Could not reach the server. Your answer was not lost — please try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleExitEarly = async () => {
    if (!sessionId || submitting) return;
    try {
      const resp = await abandonSession(sessionId);
      if (resp.safety_stopped || resp.status === "stopped_for_safety") {
        enterSafetyScreen(resp.safe_message, resp.helplines);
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
    setSessionId(null);
    setQuestion(null);
    setAnswerText("");
    setFollowupPrompt(null);
    setInfoNotice(null);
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
      setErrorMessage(
        err instanceof Error ? err.message : "Could not delete your answers right now."
      );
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
    setSessionId(null);
    setQuestion(null);
    setAnswerText("");
    setFollowupPrompt(null);
    setInfoNotice(null);
    setErrorMessage(null);
    setServerUnreachable(false);
    setDeletedDone(false);
    setConsent(false);
    setScreen("start");
  };

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-inner">
          <div className="disclaimer-pill" role="note">
            <span>Research demo only — NOT a clinical diagnosis tool</span>
          </div>
          <button
            type="button"
            className="help-link-btn"
            onClick={() => setHelpOpen(true)}
          >
            Need help now?
          </button>
        </div>
      </header>

      <main className="main-content">
        {screen === "loading" && (
          <section className="card" aria-busy="true">
            <h1>Loading screening session...</h1>
            <p className="lead">Please wait a moment.</p>
          </section>
        )}

        {screen === "start" && (
          <section className="card" aria-labelledby="start-title">
            <h1 id="start-title">Bilingual PHQ-9 Mental-Health Screening Demo</h1>
            <p className="lead">
              Answer 9 short questions about the past 2 weeks in English, Hindi, or Hinglish.
            </p>

            <div className="notice-box" role="note">
              <strong>Before you begin (Research Demo Notice):</strong>
              <ul>
                <li>
                  This is a <strong>research demo only — NOT a diagnosis tool</strong> and cannot
                  replace a doctor or mental health professional.
                </li>
                <li>
                  We do <strong>not</strong> ask for your name, phone number, or email.
                </li>
                <li>
                  Your answers are saved anonymously so a human reviewer can check the AI prototype,
                  and you can delete your answers at the end.
                </li>
              </ul>
            </div>

            {errorMessage && (
              <div className="banner-error" role="alert">
                <div className="banner-error-title">Unable to connect</div>
                <p>{errorMessage}</p>
                {serverUnreachable && (
                  <div className="error-helplines">
                    <p>
                      <strong>If you need support right now, please call a helpline directly:</strong>
                    </p>
                    <HelplineList compact />
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleStart}>
              <fieldset className="fieldset-reset">
                <legend className="fieldset-legend">1. Choose your preferred language</legend>
                <div className="lang-grid" role="radiogroup" aria-label="Preferred language">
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
                          onChange={() => setLanguage(opt.value)}
                        />
                        <span className="lang-title">{opt.title}</span>
                        <span className="lang-sub">{opt.subtitle}</span>
                      </label>
                    );
                  })}
                </div>
              </fieldset>

              <label className="consent-label">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                />
                <span>
                  I understand that this is a <strong>research demo, not a diagnosis tool</strong>,
                  and I consent to answer these 9 screening questions anonymously.
                </span>
              </label>

              <button
                type="submit"
                className="btn-primary btn-full"
                disabled={!consent || submitting}
              >
                {submitting ? "Starting session..." : "Start Screening"}
              </button>
            </form>
          </section>
        )}

        {screen === "question" && question && (
          <section className="card" aria-labelledby="question-heading">
            <div className="progress-row">
              <span className="progress-label" aria-live="polite">
                {question.item} of {question.total_questions}
              </span>
              <button
                type="button"
                className="btn-ghost"
                onClick={handleExitEarly}
                disabled={submitting}
              >
                Exit without finishing
              </button>
            </div>
            <div
              className="progress-track"
              role="progressbar"
              aria-valuenow={question.item}
              aria-valuemin={1}
              aria-valuemax={question.total_questions}
              aria-label={`Question ${question.item} of ${question.total_questions}`}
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
                  title="Voice playback is coming in Phase 4"
                >
                  Replay question (voice coming soon)
                </button>
              </div>
            </div>

            {followupPrompt && (
              <div className="banner-followup" role="status" aria-live="polite">
                <strong>Quick clarification:</strong> {followupPrompt}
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
              <span>Record voice answer</span>
              <span className="mic-badge">coming soon</span>
            </button>

            {errorMessage && (
              <div className="banner-error" role="alert">
                <div className="banner-error-title">Something went wrong</div>
                <p>{errorMessage}</p>
                {serverUnreachable && (
                  <div className="error-helplines">
                    <p>
                      <strong>
                        The server could not be reached. If you need support right now, call a
                        helpline directly:
                      </strong>
                    </p>
                    <HelplineList compact />
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleSubmitAnswer}>
              <label htmlFor="answer-input" className="answer-label">
                Type your answer in English, Hindi, or Hinglish (you can edit before sending):
              </label>
              <textarea
                id="answer-input"
                className="answer-textarea"
                value={answerText}
                onChange={(e) => setAnswerText(e.target.value)}
                placeholder="For example: Not at all / Kuch din aisa laga / लगभग हर दिन..."
                disabled={submitting}
                rows={4}
              />

              {slowHint && submitting && (
                <div className="banner-info" role="status" aria-live="polite">
                  Still checking your answer — local AI scoring can take a few seconds. Please wait.
                </div>
              )}

              <div className="answer-actions">
                <span className="lead" style={{ fontSize: "0.9rem", margin: 0 }}>
                  Answer naturally about the past 2 weeks.
                </span>
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={submitting}
                  aria-busy={submitting}
                >
                  {submitting ? "Checking your answer..." : "Send Answer"}
                </button>
              </div>
            </form>
          </section>
        )}

        {screen === "safety" && (
          <section className="card card--safety" role="alert" aria-labelledby="safety-title">
            <h1 id="safety-title" className="safety-heading">
              Support is Available Right Now
            </h1>
            <p>
              {safeMessage.split("\n\n")[0].replace(/\*\*/g, "")}
            </p>

            <h2>Free, Confidential Helplines (Tap to Call)</h2>
            <HelplineList helplines={helplines} />

            <p className="safety-note">
              हिंदी सहायता: यदि आप बहुत कठिन समय से गुज़र रहे हैं या खुद को नुकसान पहुँचाने के
              विचार आ रहे हैं, तो कृपया अभी <strong>Tele-MANAS (14416 / 1800-891-4416)</strong> पर
              निःशुल्क और गोपनीय सहायता के लिए कॉल करें।
            </p>
            <p className="safety-note">
              This screening questionnaire has stopped and will not continue. Research demo only —
              NOT a clinical diagnosis tool.
            </p>
          </section>
        )}

        {screen === "end" && (
          <section className="card" aria-labelledby="end-title">
            <h1 id="end-title">Thank You for Completing the Screening Demo</h1>
            <p className="lead">
              Your responses have been recorded anonymously for review in this research prototype.
            </p>
            <div className="notice-box" role="note">
              <strong>Reminder:</strong> This is a <strong>research demo only — NOT a diagnosis tool</strong>.
              Scores are not shown here and cannot diagnose any mental health condition. If you
              would like to talk to someone about how you have been feeling, please reach out to a
              qualified professional or tap <strong>Need help now?</strong> above.
            </div>

            {errorMessage && (
              <div className="banner-error" role="alert">
                <p>{errorMessage}</p>
                {serverUnreachable && (
                  <div className="error-helplines">
                    <HelplineList compact />
                  </div>
                )}
              </div>
            )}

            {deletedDone ? (
              <div className="deleted-banner" role="status">
                Your saved answers for this session have been permanently deleted.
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
                    {deleting ? "Deleting your answers..." : "Delete my answers"}
                  </button>
                </div>
              )
            )}

            <div className="end-actions">
              <button type="button" className="btn-secondary" onClick={handleStartFresh}>
                Start a new demo session
              </button>
            </div>
          </section>
        )}
      </main>

      <footer className="footer-note">
        Research demo only — NOT a clinical diagnosis tool. In an emergency in India, call{" "}
        <a href="tel:112">112</a> or <a href="tel:14416">Tele-MANAS 14416</a>.
      </footer>

      <HelpModal open={helpOpen} onClose={() => setHelpOpen(false)} />
    </div>
  );
}
