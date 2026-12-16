import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./api";
import {
  fetchQuestionsCatalog,
  reviewerCorrectScore,
  reviewerDeleteSession,
  reviewerExportCsv,
  reviewerGetSession,
  reviewerListSessions,
  reviewerLogin,
  reviewerLogout,
  reviewerMarkAlertSeen,
} from "./reviewerApi";
import type {
  QuestionCatalogItem,
  ReviewerAlertItem,
  ReviewerAnswerItem,
  ReviewerSessionDetail,
  ReviewerSessionSummary,
  ScreeningLanguage,
} from "./types";

export const REVIEWER_IDLE_TIMEOUT_MS = 30 * 60 * 1000; // 30 minutes
const STORAGE_TOKEN_KEY = "phq9_reviewer_token";
const STORAGE_LAST_ACTIVITY_KEY = "phq9_reviewer_last_activity";

const REASON_LABELS: Record<string, string> = {
  word_list: "Safety word list match",
  model: "AI model safety flag",
  question_9_score: "Question 9 score ≥ 1",
  item9_unanswered_after_2_reasks: "Question 9 left unanswered after 2 re-asks",
  item9_scoring_failed_after_retries: "Question 9 scoring failed after retries",
};

const ALERT_TYPE_LABELS: Record<string, string> = {
  safety_stop: "Safety stop alert",
  item9_unanswered: "Question 9 unanswered alert",
  item9_model_error: "Question 9 model error alert",
};

const STATUS_LABELS: Record<string, string> = {
  stopped_for_safety: "Stopped for safety",
  completed: "Completed",
  in_progress: "In progress",
  abandoned: "Abandoned",
};

const LANGUAGE_LABELS: Record<ScreeningLanguage, string> = {
  english: "English",
  hindi: "Hindi",
  hinglish: "Hinglish",
};

function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatReason(reason: string): string {
  return REASON_LABELS[reason] || reason.replace(/_/g, " ");
}

function formatScreeningScore(score: number | null, complete: boolean): string {
  if (score === null || score === undefined) {
    return "— (incomplete)";
  }
  return complete ? `${score} / 27` : `${score} / 27 (incomplete)`;
}

function readStoredAuth(): { token: string | null; expired: boolean } {
  try {
    const token = sessionStorage.getItem(STORAGE_TOKEN_KEY);
    if (!token) return { token: null, expired: false };
    const lastRaw = sessionStorage.getItem(STORAGE_LAST_ACTIVITY_KEY);
    const lastTs = lastRaw ? Number(lastRaw) : 0;
    if (!lastTs || Date.now() - lastTs >= REVIEWER_IDLE_TIMEOUT_MS) {
      sessionStorage.removeItem(STORAGE_TOKEN_KEY);
      sessionStorage.removeItem(STORAGE_LAST_ACTIVITY_KEY);
      return { token: null, expired: true };
    }
    return { token, expired: false };
  } catch {
    return { token: null, expired: false };
  }
}

export default function ReviewerApp() {
  const initialAuth = readStoredAuth();
  const [token, setToken] = useState<string | null>(initialAuth.token);
  const [password, setPassword] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const [authNotice, setAuthNotice] = useState<string | null>(
    initialAuth.expired
      ? "You were logged out after 30 minutes without activity. Please sign in again."
      : null
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [sessions, setSessions] = useState<ReviewerSessionSummary[]>([]);
  const [loadingList, setLoadingList] = useState(false);

  const [selectedSession, setSelectedSession] = useState<ReviewerSessionDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [questionsCatalog, setQuestionsCatalog] = useState<QuestionCatalogItem[]>([]);

  // Per-answer draft reviewer score values (`""` means clear/unset, `"0"`..`"3"` means numeric)
  const [scoreDrafts, setScoreDrafts] = useState<Record<number, string>>({});
  const [savingAnswerId, setSavingAnswerId] = useState<number | null>(null);
  const [markingAlertId, setMarkingAlertId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [exportingCsv, setExportingCsv] = useState(false);
  const [actionBanner, setActionBanner] = useState<string | null>(null);

  const lastActivityRef = useRef<number>(Date.now());
  const idleTimerRef = useRef<number | null>(null);

  const clearAuthAndLogout = useCallback((reasonNotice?: string) => {
    if (idleTimerRef.current !== null) {
      window.clearTimeout(idleTimerRef.current);
      idleTimerRef.current = null;
    }
    try {
      sessionStorage.removeItem(STORAGE_TOKEN_KEY);
      sessionStorage.removeItem(STORAGE_LAST_ACTIVITY_KEY);
    } catch {
      // ignore storage errors
    }
    setToken(null);
    setSessions([]);
    setSelectedSession(null);
    setScoreDrafts({});
    setConfirmDeleteId(null);
    setErrorMessage(null);
    setActionBanner(null);
    setAuthNotice(reasonNotice || null);
  }, []);

  const ensureActiveSession = useCallback((): string | null => {
    if (!token) return null;
    const elapsed = Date.now() - lastActivityRef.current;
    if (elapsed >= REVIEWER_IDLE_TIMEOUT_MS) {
      clearAuthAndLogout(
        "You were logged out after 30 minutes without activity. Please sign in again."
      );
      return null;
    }
    return token;
  }, [token, clearAuthAndLogout]);

  const recordActivity = useCallback(() => {
    if (!token) return;
    const now = Date.now();
    lastActivityRef.current = now;
    try {
      sessionStorage.setItem(STORAGE_LAST_ACTIVITY_KEY, String(now));
    } catch {
      // ignore
    }
    if (idleTimerRef.current !== null) {
      window.clearTimeout(idleTimerRef.current);
    }
    idleTimerRef.current = window.setTimeout(() => {
      clearAuthAndLogout(
        "You were logged out after 30 minutes without activity. Please sign in again."
      );
    }, REVIEWER_IDLE_TIMEOUT_MS);
  }, [token, clearAuthAndLogout]);

  // Set up 30-minute inactivity auto-logout listeners whenever signed in
  useEffect(() => {
    if (!token) return;
    recordActivity();
    const events: (keyof WindowEventMap)[] = ["mousedown", "keydown", "touchstart", "scroll"];
    const onActivity = () => recordActivity();
    for (const ev of events) {
      window.addEventListener(ev, onActivity, { passive: true });
    }
    return () => {
      for (const ev of events) {
        window.removeEventListener(ev, onActivity);
      }
      if (idleTimerRef.current !== null) {
        window.clearTimeout(idleTimerRef.current);
        idleTimerRef.current = null;
      }
    };
  }, [token, recordActivity]);

  const handleApiFailure = useCallback(
    (err: unknown, fallback: string) => {
      if (err instanceof ApiError && err.status === 401) {
        clearAuthAndLogout("Your reviewer session expired. Please sign in again.");
        return;
      }
      setErrorMessage(err instanceof Error ? err.message : fallback);
    },
    [clearAuthAndLogout]
  );

  const loadSessions = useCallback(
    async (overrideToken?: string) => {
      const activeToken = overrideToken || ensureActiveSession();
      if (!activeToken) return;
      setLoadingList(true);
      setErrorMessage(null);
      try {
        const res = await reviewerListSessions(activeToken);
        setSessions(res.sessions);
      } catch (err) {
        handleApiFailure(err, "Could not load screening sessions.");
      } finally {
        setLoadingList(false);
      }
    },
    [ensureActiveSession, handleApiFailure]
  );

  // Load questions catalog & sessions once authenticated
  useEffect(() => {
    if (!token) return;
    void loadSessions(token);
    void fetchQuestionsCatalog()
      .then((res) => setQuestionsCatalog(res.items || []))
      .catch(() => {
        // fallback question numbers still render cleanly if catalog fails
      });
  }, [token, loadSessions]);

  const handleExplicitLogout = () => {
    const activeTok = token;
    if (activeTok) {
      void reviewerLogout(activeTok).catch(() => {
        // Still complete client logout even if server is unreachable
      });
    }
    clearAuthAndLogout("You have been logged out.");
  };

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    if (!password.trim() || loginBusy) return;
    setLoginBusy(true);
    setErrorMessage(null);
    setAuthNotice(null);
    try {
      const res = await reviewerLogin(password);
      const now = Date.now();
      lastActivityRef.current = now;
      try {
        sessionStorage.setItem(STORAGE_TOKEN_KEY, res.access_token);
        sessionStorage.setItem(STORAGE_LAST_ACTIVITY_KEY, String(now));
      } catch {
        // ignore
      }
      setPassword("");
      setToken(res.access_token);
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        setErrorMessage("Too many wrong password attempts. Please wait 30 seconds and try again.");
      } else if (err instanceof ApiError && err.status === 401) {
        setErrorMessage("Incorrect reviewer password. Please try again.");
      } else {
        setErrorMessage(err instanceof Error ? err.message : "Could not sign in right now.");
      }
    } finally {
      setLoginBusy(false);
    }
  };

  const handleOpenSession = async (sessionId: string) => {
    const activeToken = ensureActiveSession();
    if (!activeToken) return;
    recordActivity();
    setLoadingDetail(true);
    setErrorMessage(null);
    setActionBanner(null);
    setConfirmDeleteId(null);
    try {
      const detail = await reviewerGetSession(activeToken, sessionId);
      const drafts: Record<number, string> = {};
      for (const ans of detail.answers) {
        drafts[ans.id] = ans.reviewer_score !== null ? String(ans.reviewer_score) : "";
      }
      setScoreDrafts(drafts);
      setSelectedSession(detail);
    } catch (err) {
      handleApiFailure(err, "Could not open session details.");
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleSaveScore = async (ans: ReviewerAnswerItem) => {
    const activeToken = ensureActiveSession();
    if (!activeToken || !selectedSession) return;
    recordActivity();
    const raw = scoreDrafts[ans.id] ?? "";
    const parsedScore = raw === "" ? null : Number(raw);
    setSavingAnswerId(ans.id);
    setErrorMessage(null);
    setActionBanner(null);
    try {
      const res = await reviewerCorrectScore(activeToken, selectedSession.id, ans.id, parsedScore);
      setSelectedSession((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          screening_total_score: res.screening_total_score,
          score_complete: res.score_complete,
          answers: prev.answers.map((a) => (a.id === ans.id ? res.answer : a)),
        };
      });
      setSessions((prev) =>
        prev.map((s) =>
          s.id === selectedSession.id
            ? {
                ...s,
                screening_total_score: res.screening_total_score,
                score_complete: res.score_complete,
              }
            : s
        )
      );
      setActionBanner(`Saved corrected score for Question ${ans.question_number}. AI score preserved.`);
    } catch (err) {
      handleApiFailure(err, "Could not save corrected score.");
    } finally {
      setSavingAnswerId(null);
    }
  };

  const handleMarkAlertSeen = async (alert: ReviewerAlertItem) => {
    const activeToken = ensureActiveSession();
    if (!activeToken || !selectedSession) return;
    recordActivity();
    setMarkingAlertId(alert.id);
    setErrorMessage(null);
    setActionBanner(null);
    try {
      const res = await reviewerMarkAlertSeen(activeToken, selectedSession.id, alert.id);
      setSelectedSession((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          unseen_alerts_count: res.unseen_alerts_count,
          alerts: prev.alerts.map((al) => (al.id === alert.id ? res.alert : al)),
        };
      });
      setSessions((prev) =>
        prev.map((s) =>
          s.id === selectedSession.id
            ? { ...s, unseen_alerts_count: res.unseen_alerts_count }
            : s
        )
      );
    } catch (err) {
      handleApiFailure(err, "Could not mark alert as seen.");
    } finally {
      setMarkingAlertId(null);
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    const activeToken = ensureActiveSession();
    if (!activeToken) return;
    recordActivity();
    setDeletingId(sessionId);
    setErrorMessage(null);
    try {
      await reviewerDeleteSession(activeToken, sessionId);
      setSessions((prev) => prev.filter((s) => s.id !== sessionId));
      if (selectedSession?.id === sessionId) {
        setSelectedSession(null);
      }
      setConfirmDeleteId(null);
      setActionBanner("Session permanently deleted.");
    } catch (err) {
      handleApiFailure(err, "Could not delete session.");
    } finally {
      setDeletingId(null);
    }
  };

  const handleDownloadCsv = async () => {
    const activeToken = ensureActiveSession();
    if (!activeToken || exportingCsv) return;
    recordActivity();
    setExportingCsv(true);
    setErrorMessage(null);
    try {
      const csvText = await reviewerExportCsv(activeToken);
      const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "screening_sessions.csv";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      setActionBanner("Downloaded screening_sessions.csv.");
    } catch (err) {
      handleApiFailure(err, "Could not download CSV.");
    } finally {
      setExportingCsv(false);
    }
  };

  const getQuestionTextForSession = (itemNum: number, lang: ScreeningLanguage): string => {
    const found = questionsCatalog.find((q) => q.item === itemNum);
    if (!found) return `PHQ-9 Question ${itemNum}`;
    if (lang === "hindi") return found.hindi;
    if (lang === "hinglish") return found.hinglish;
    return found.english;
  };

  const alertSessionsCount = sessions.filter((s) => s.has_reviewer_alert).length;
  const totalUnseenAlerts = sessions.reduce((acc, s) => acc + (s.unseen_alerts_count || 0), 0);

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-inner top-bar-inner--wide">
          <div className="disclaimer-pill" role="note">
            <span>Research demo only — NOT a clinical diagnosis tool</span>
          </div>
          <div className="reviewer-top-links">
            <a className="btn-ghost" href="/">
              Respondent Demo
            </a>
            {token && (
              <button
                type="button"
                className="help-link-btn"
                onClick={handleExplicitLogout}
              >
                Log out
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="main-content main-content--wide">
        {/* 1. LOGIN SCREEN (shown whenever not logged in OR after 30 min inactivity) */}
        {!token && (
          <section className="card reviewer-login-card" aria-labelledby="reviewer-login-title">
            <h1 id="reviewer-login-title">Reviewer Portal Sign In</h1>
            <p className="lead">
              Sign in with your reviewer password to inspect screening sessions, safety alerts, and
              AI vs corrected screening scores.
            </p>
            <div className="notice-box" role="note">
              <strong>Security &amp; research notice:</strong> All reviewer endpoints are protected
              on the server. For safety, you are automatically logged out after{" "}
              <strong>30 minutes without activity</strong>. Totals are{" "}
              <strong>screening scores only</strong> — never a clinical diagnosis.
            </div>

            {authNotice && (
              <div className="banner-info" role="status" style={{ marginBottom: "1rem" }}>
                {authNotice}
              </div>
            )}

            {errorMessage && (
              <div className="banner-error" role="alert">
                <p style={{ margin: 0 }}>{errorMessage}</p>
              </div>
            )}

            <form onSubmit={handleLogin}>
              <label htmlFor="reviewer-password" className="answer-label">
                Reviewer password
              </label>
              <input
                id="reviewer-password"
                type="password"
                className="reviewer-input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                placeholder="Enter reviewer password"
                disabled={loginBusy}
              />
              <button
                type="submit"
                className="btn-primary btn-full"
                style={{ marginTop: "1rem" }}
                disabled={!password.trim() || loginBusy}
              >
                {loginBusy ? "Signing in..." : "Sign In"}
              </button>
            </form>
          </section>
        )}

        {/* 2. SESSION LIST VIEW */}
        {token && !selectedSession && (
          <section className="card" aria-labelledby="reviewer-list-title">
            <div className="reviewer-header-row">
              <div>
                <h1 id="reviewer-list-title" style={{ marginBottom: "0.25rem" }}>
                  Reviewer Dashboard — Screening Sessions
                </h1>
                <p className="lead" style={{ margin: 0 }}>
                  Safety alerts are listed first. Totals shown are{" "}
                  <strong>screening scores</strong> only (never a diagnosis).
                </p>
              </div>
              <div className="reviewer-toolbar">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => void loadSessions()}
                  disabled={loadingList}
                >
                  {loadingList ? "Refreshing..." : "Refresh"}
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => void handleDownloadCsv()}
                  disabled={exportingCsv}
                >
                  {exportingCsv ? "Downloading..." : "Download CSV"}
                </button>
              </div>
            </div>

            <div className="reviewer-stats-grid">
              <div className="reviewer-stat">
                <span className="reviewer-stat-label">Total sessions</span>
                <strong className="reviewer-stat-value">{sessions.length}</strong>
              </div>
              <div className="reviewer-stat reviewer-stat--alert">
                <span className="reviewer-stat-label">Sessions with alerts</span>
                <strong className="reviewer-stat-value">{alertSessionsCount}</strong>
              </div>
              <div className="reviewer-stat reviewer-stat--warn">
                <span className="reviewer-stat-label">Unseen alerts</span>
                <strong className="reviewer-stat-value">{totalUnseenAlerts}</strong>
              </div>
            </div>

            {actionBanner && (
              <div className="banner-info" role="status" style={{ marginBottom: "1rem" }}>
                {actionBanner}
              </div>
            )}
            {errorMessage && (
              <div className="banner-error" role="alert">
                <p style={{ margin: 0 }}>{errorMessage}</p>
              </div>
            )}

            {loadingList && sessions.length === 0 ? (
              <p className="lead">Loading sessions...</p>
            ) : sessions.length === 0 ? (
              <div className="notice-box">No screening sessions recorded yet.</div>
            ) : (
              <div className="reviewer-table-wrap">
                <table className="reviewer-table">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Language</th>
                      <th>Status</th>
                      <th>Screening score</th>
                      <th>Alerts</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sessions.map((s) => (
                      <tr
                        key={s.id}
                        className={s.has_reviewer_alert ? "reviewer-row--alert" : ""}
                      >
                        <td>
                          <div className="reviewer-cell-main">{formatDateTime(s.started_at)}</div>
                          <div className="reviewer-cell-sub">ID: {s.id.slice(0, 10)}…</div>
                        </td>
                        <td>{LANGUAGE_LABELS[s.language] || s.language}</td>
                        <td>
                          <span className={`status-pill status-pill--${s.status}`}>
                            {STATUS_LABELS[s.status] || s.status}
                          </span>
                        </td>
                        <td>
                          <span className={s.score_complete ? "score-complete" : "score-incomplete"}>
                            {formatScreeningScore(s.screening_total_score, s.score_complete)}
                          </span>
                        </td>
                        <td>
                          {s.has_reviewer_alert ? (
                            <div className="alert-cell">
                              <span className="alert-pill">
                                {s.unseen_alerts_count > 0
                                  ? `${s.unseen_alerts_count} unseen`
                                  : `${s.alerts_count} seen`}
                              </span>
                              <span className="reviewer-cell-sub">
                                {s.alert_reasons.map(formatReason).join(", ")}
                              </span>
                            </div>
                          ) : (
                            <span className="reviewer-cell-sub">None</span>
                          )}
                        </td>
                        <td>
                          <div className="reviewer-row-actions">
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => void handleOpenSession(s.id)}
                              disabled={loadingDetail}
                            >
                              View details
                            </button>
                            {confirmDeleteId === s.id ? (
                              <>
                                <button
                                  type="button"
                                  className="btn-danger btn-sm"
                                  onClick={() => void handleDeleteSession(s.id)}
                                  disabled={deletingId === s.id}
                                >
                                  {deletingId === s.id ? "Deleting..." : "Confirm delete"}
                                </button>
                                <button
                                  type="button"
                                  className="btn-ghost btn-sm"
                                  onClick={() => setConfirmDeleteId(null)}
                                >
                                  Cancel
                                </button>
                              </>
                            ) : (
                              <button
                                type="button"
                                className="btn-danger btn-sm"
                                onClick={() => setConfirmDeleteId(s.id)}
                              >
                                Delete
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {/* 3. SESSION DETAILS VIEW */}
        {token && selectedSession && (
          <section className="card" aria-labelledby="reviewer-detail-title">
            <div className="reviewer-header-row">
              <div>
                <button
                  type="button"
                  className="btn-ghost"
                  style={{ paddingLeft: 0, marginBottom: "0.35rem" }}
                  onClick={() => {
                    recordActivity();
                    setSelectedSession(null);
                    setActionBanner(null);
                    setErrorMessage(null);
                    void loadSessions();
                  }}
                >
                  ← Back to session list
                </button>
                <h1 id="reviewer-detail-title" style={{ marginBottom: "0.2rem" }}>
                  Session Details
                </h1>
                <p className="lead" style={{ margin: 0 }}>
                  ID: <code>{selectedSession.id}</code> • Started{" "}
                  {formatDateTime(selectedSession.started_at)}
                </p>
              </div>
              <div className="reviewer-toolbar">
                {confirmDeleteId === selectedSession.id ? (
                  <>
                    <button
                      type="button"
                      className="btn-danger"
                      onClick={() => void handleDeleteSession(selectedSession.id)}
                      disabled={deletingId === selectedSession.id}
                    >
                      {deletingId === selectedSession.id ? "Deleting..." : "Confirm delete session"}
                    </button>
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={() => setConfirmDeleteId(null)}
                    >
                      Cancel
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn-danger"
                    onClick={() => setConfirmDeleteId(selectedSession.id)}
                  >
                    Delete session
                  </button>
                )}
              </div>
            </div>

            <div className="reviewer-stats-grid">
              <div className="reviewer-stat">
                <span className="reviewer-stat-label">Language</span>
                <strong className="reviewer-stat-value">
                  {LANGUAGE_LABELS[selectedSession.language] || selectedSession.language}
                </strong>
              </div>
              <div className="reviewer-stat">
                <span className="reviewer-stat-label">Status</span>
                <strong className="reviewer-stat-value">
                  {STATUS_LABELS[selectedSession.status] || selectedSession.status}
                </strong>
              </div>
              <div className="reviewer-stat">
                <span className="reviewer-stat-label">Screening score (not a diagnosis)</span>
                <strong
                  className={`reviewer-stat-value ${
                    selectedSession.score_complete ? "score-complete" : "score-incomplete"
                  }`}
                >
                  {formatScreeningScore(
                    selectedSession.screening_total_score,
                    selectedSession.score_complete
                  )}
                </strong>
              </div>
            </div>

            {actionBanner && (
              <div className="banner-info" role="status" style={{ marginBottom: "1rem" }}>
                {actionBanner}
              </div>
            )}
            {errorMessage && (
              <div className="banner-error" role="alert">
                <p style={{ margin: 0 }}>{errorMessage}</p>
              </div>
            )}

            {/* ALERTS PANEL */}
            {selectedSession.alerts.length > 0 && (
              <div className="reviewer-alerts-box" role="region" aria-label="Reviewer alerts">
                <h2>Safety &amp; Review Alerts ({selectedSession.alerts.length})</h2>
                <ul className="reviewer-alerts-list">
                  {selectedSession.alerts.map((al) => (
                    <li key={al.id} className="reviewer-alert-item">
                      <div className="reviewer-alert-info">
                        <strong>
                          {ALERT_TYPE_LABELS[al.alert_type] || al.alert_type} — Question{" "}
                          {al.question_number}
                        </strong>
                        <p className="reviewer-alert-why">
                          <strong>Why:</strong>{" "}
                          {al.reasons.length > 0
                            ? al.reasons.map(formatReason).join(" • ")
                            : "Flagged for human review"}
                        </p>
                        <span className="reviewer-cell-sub">
                          Triggered: {formatDateTime(al.created_at)}
                        </span>
                      </div>
                      <div className="reviewer-alert-action">
                        {al.seen_at ? (
                          <span className="seen-pill">
                            Seen at {formatDateTime(al.seen_at)}
                          </span>
                        ) : (
                          <button
                            type="button"
                            className="btn-primary btn-sm"
                            onClick={() => void handleMarkAlertSeen(al)}
                            disabled={markingAlertId === al.id}
                          >
                            {markingAlertId === al.id ? "Saving..." : "Mark as seen"}
                          </button>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {selectedSession.answers_deleted && (
              <div className="banner-followup" role="status">
                <strong>Answers deleted by respondent:</strong> Answer text was removed at the
                respondent&apos;s request; anonymous alert metadata remains above.
              </div>
            )}

            {/* QUESTIONS & ANSWERS (AI SCORE + CORRECTED SCORE SIDE BY SIDE) */}
            <h2 style={{ marginTop: "1.5rem" }}>Questions &amp; Screening Scores (PHQ-9 Items 1–9)</h2>
            <p className="lead" style={{ fontSize: "0.94rem" }}>
              Correcting a score updates the screening score while keeping the original AI score
              preserved side by side. Unanswered questions are never counted as 0.
            </p>

            <div className="reviewer-qa-list">
              {[1, 2, 3, 4, 5, 6, 7, 8, 9].map((itemNum) => {
                const itemAnswers = selectedSession.answers.filter(
                  (a) => a.question_number === itemNum
                );
                const qText = getQuestionTextForSession(itemNum, selectedSession.language);

                return (
                  <article key={itemNum} className="reviewer-qa-card">
                    <div className="reviewer-qa-head">
                      <span className="progress-label">Question {itemNum}</span>
                      {itemAnswers.length === 0 && (
                        <span className="unanswered-pill">Unanswered</span>
                      )}
                    </div>
                    <p className="reviewer-qa-question">{qText}</p>

                    {itemAnswers.length === 0 ? (
                      <p className="reviewer-cell-sub" style={{ margin: 0 }}>
                        {selectedSession.answers_deleted
                          ? "Answer text deleted by respondent."
                          : "No answer recorded for this question (not counted as 0)."}
                      </p>
                    ) : (
                      <div className="reviewer-attempts">
                        {itemAnswers.map((ans) => (
                          <div
                            key={ans.id}
                            className={`reviewer-attempt ${
                              ans.safety_flag ? "reviewer-attempt--safety" : ""
                            }`}
                          >
                            <div className="reviewer-attempt-meta">
                              <span>
                                {ans.is_late_answer
                                  ? "Late safety submission"
                                  : `Attempt ${ans.attempt_number}`}
                                {" • "}
                                Input: <strong>{ans.input_type}</strong>
                                {ans.detected_language ? ` • Lang: ${ans.detected_language}` : ""}
                              </span>
                              <div className="reviewer-attempt-badges">
                                {ans.unanswered && (
                                  <span className="unanswered-pill">Unanswered</span>
                                )}
                                {ans.safety_flag && (
                                  <span className="alert-pill">
                                    Safety:{" "}
                                    {ans.safety_reasons.map(formatReason).join(", ") || "flagged"}
                                  </span>
                                )}
                              </div>
                            </div>

                            <p className="reviewer-attempt-text">&ldquo;{ans.answer_text}&rdquo;</p>

                            {ans.model_error && (
                              <p className="reviewer-cell-sub" style={{ color: "var(--error-text)" }}>
                                Model error: {ans.model_error}
                              </p>
                            )}

                            {/* Side-by-side AI score and Corrected score */}
                            <div className="score-compare-row">
                              <div className="score-box">
                                <span className="score-box-label">
                                  {ans.score_source === "official_answer"
                                    ? "Official answer score"
                                    : "AI score"}
                                </span>
                                <strong className="score-box-val">
                                  {ans.model_score !== null ? ans.model_score : "Unanswered / —"}
                                </strong>
                              </div>

                              <div className="score-box">
                                <span className="score-box-label">Corrected score</span>
                                <strong className="score-box-val">
                                  {ans.reviewer_score !== null
                                    ? ans.reviewer_score
                                    : "Not corrected"}
                                </strong>
                              </div>

                              <div className="score-edit-controls">
                                <label
                                  htmlFor={`score-select-${ans.id}`}
                                  className="score-box-label"
                                >
                                  Set corrected score
                                </label>
                                <div className="score-edit-inline">
                                  <select
                                    id={`score-select-${ans.id}`}
                                    aria-label={`Corrected score for question ${ans.question_number} attempt ${ans.attempt_number}`}
                                    className="reviewer-select"
                                    value={scoreDrafts[ans.id] ?? ""}
                                    onChange={(e) => {
                                      recordActivity();
                                      setScoreDrafts((prev) => ({
                                        ...prev,
                                        [ans.id]: e.target.value,
                                      }));
                                    }}
                                  >
                                    <option value="">Keep AI score (unset)</option>
                                    <option value="0">0 — Not at all</option>
                                    <option value="1">1 — Several days</option>
                                    <option value="2">2 — More than half the days</option>
                                    <option value="3">3 — Nearly every day</option>
                                  </select>
                                  <button
                                    type="button"
                                    className="btn-primary btn-sm"
                                    onClick={() => void handleSaveScore(ans)}
                                    disabled={savingAnswerId === ans.id}
                                  >
                                    {savingAnswerId === ans.id ? "Saving..." : "Save"}
                                  </button>
                                </div>
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          </section>
        )}
      </main>

      <footer className="footer-note">
        Research demo only — NOT a clinical diagnosis tool. Screening scores are for research review
        only and never constitute a medical diagnosis.
      </footer>
    </div>
  );
}
