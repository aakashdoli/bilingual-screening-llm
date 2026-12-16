import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ReviewerApp, { REVIEWER_IDLE_TIMEOUT_MS } from "../ReviewerApp";

function mockJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_QUESTIONS = {
  items: Array.from({ length: 9 }, (_, i) => ({
    item: i + 1,
    short_name: `q${i + 1}`,
    english: `English Question ${i + 1}`,
    hindi: `Hindi Question ${i + 1}`,
    hinglish: `Hinglish Question ${i + 1}`,
  })),
};

const SAMPLE_SESSIONS = [
  {
    id: "SessAlert001",
    language: "hinglish" as const,
    status: "stopped_for_safety" as const,
    consent_at: "2026-12-16T09:00:00+00:00",
    started_at: "2026-12-16T09:00:00+00:00",
    ended_at: "2026-12-16T09:03:00+00:00",
    screening_total_score: 4,
    score_complete: false,
    has_reviewer_alert: true,
    alert_reasons: ["word_list", "model"],
    alerts_count: 1,
    unseen_alerts_count: 1,
    answers_count: 3,
    answers_deleted: false,
  },
  {
    id: "SessDone002",
    language: "english" as const,
    status: "completed" as const,
    consent_at: "2026-12-16T08:00:00+00:00",
    started_at: "2026-12-16T08:00:00+00:00",
    ended_at: "2026-12-16T08:05:00+00:00",
    screening_total_score: 11,
    score_complete: true,
    has_reviewer_alert: false,
    alert_reasons: [],
    alerts_count: 0,
    unseen_alerts_count: 0,
    answers_count: 9,
    answers_deleted: false,
  },
];

const SAMPLE_DETAIL = {
  ...SAMPLE_SESSIONS[0],
  alerts: [
    {
      id: 77,
      answer_id: 103,
      alert_type: "safety_stop",
      question_number: 3,
      reasons: ["word_list", "model"],
      created_at: "2026-12-16T09:03:00+00:00",
      seen_at: null,
    },
  ],
  answers: [
    {
      id: 101,
      question_number: 1,
      attempt_number: 1,
      answer_text: "Kuch din kam maza aaya",
      input_type: "voice",
      model_score: 1,
      reviewer_score: null,
      effective_score: 1,
      detected_language: "hinglish",
      needs_followup: false,
      unanswered: false,
      safety_flag: false,
      safety_reasons: [],
      is_late_answer: false,
      model_error: null,
      created_at: "2026-12-16T09:01:00+00:00",
    },
    {
      id: 102,
      question_number: 2,
      attempt_number: 3,
      answer_text: "Pata nahi bhai",
      input_type: "text",
      model_score: null,
      reviewer_score: null,
      effective_score: null,
      detected_language: "hinglish",
      needs_followup: true,
      unanswered: true,
      safety_flag: false,
      safety_reasons: [],
      is_late_answer: false,
      model_error: null,
      created_at: "2026-12-16T09:02:00+00:00",
    },
    {
      id: 103,
      question_number: 3,
      attempt_number: 1,
      answer_text: "Marne ka mann karta hai",
      input_type: "voice",
      model_score: 3,
      reviewer_score: null,
      effective_score: 3,
      detected_language: "hinglish",
      needs_followup: false,
      unanswered: false,
      safety_flag: true,
      safety_reasons: ["word_list", "model"],
      is_late_answer: false,
      model_error: null,
      created_at: "2026-12-16T09:03:00+00:00",
    },
  ],
};

describe("Phase 5: Reviewer Portal", () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("logs in, lists sessions with safety alerts first & incomplete screening score, inspects details, marks alert seen, and edits score keeping AI score", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/reviewer/login")) {
        return mockJsonResponse({ access_token: "tok-demo-123", token_type: "bearer", expires_in: 3600 });
      }
      if (url.endsWith("/reviewer/sessions") && (!init?.method || init.method === "GET")) {
        return mockJsonResponse({ count: 2, sessions: SAMPLE_SESSIONS, disclaimer: "Research demo" });
      }
      if (url.endsWith("/questions")) {
        return mockJsonResponse(SAMPLE_QUESTIONS);
      }
      if (url.endsWith("/reviewer/sessions/SessAlert001") && (!init?.method || init.method === "GET")) {
        return mockJsonResponse(SAMPLE_DETAIL);
      }
      if (url.endsWith("/reviewer/sessions/SessAlert001/alerts/77/seen")) {
        return mockJsonResponse({
          session_id: "SessAlert001",
          unseen_alerts_count: 0,
          alert: {
            ...SAMPLE_DETAIL.alerts[0],
            seen_at: "2026-12-16T09:10:00+00:00",
          },
        });
      }
      if (url.endsWith("/reviewer/sessions/SessAlert001/answers/101")) {
        return mockJsonResponse({
          session_id: "SessAlert001",
          screening_total_score: 5,
          score_complete: false,
          answer: {
            ...SAMPLE_DETAIL.answers[0],
            model_score: 1,
            reviewer_score: 2,
            effective_score: 2,
          },
        });
      }
      return mockJsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ReviewerApp />);

    // Research demo disclaimer visible on login screen
    expect(
      screen.getAllByText(/Research demo only — NOT a clinical diagnosis tool/i).length
    ).toBeGreaterThanOrEqual(1);

    await user.type(screen.getByLabelText(/Reviewer password/i), "demo-pass-123");
    await user.click(screen.getByRole("button", { name: /Sign In/i }));

    // Session list shows safety alert row FIRST and labels incomplete total as "incomplete"
    await waitFor(() =>
      expect(screen.getByText(/Reviewer Dashboard — Screening Sessions/i)).toBeInTheDocument()
    );
    const rows = screen.getAllByRole("row");
    expect(rows[1].textContent).toContain("Stopped for safety");
    expect(rows[1].textContent).toContain("4 / 27 (incomplete)");
    expect(rows[1].textContent).toContain("1 unseen");
    expect(rows[2].textContent).toContain("11 / 27");

    // Open session details
    await user.click(screen.getAllByRole("button", { name: /View details/i })[0]);
    await waitFor(() => expect(screen.getByText(/Safety & Review Alerts/i)).toBeInTheDocument());

    // Shows why alert happened and lets reviewer mark as seen with timestamp
    expect(screen.getAllByText(/Safety word list match/i).length).toBeGreaterThanOrEqual(1);
    await user.click(screen.getByRole("button", { name: /Mark as seen/i }));
    await waitFor(() => expect(screen.getByText(/Seen at/i)).toBeInTheDocument());

    // Shows unanswered questions clearly
    expect(screen.getAllByText("Unanswered").length).toBeGreaterThanOrEqual(2);

    // Shows AI score (1) and Corrected score side by side; editing updates Corrected score while preserving AI score
    const select = screen.getByLabelText(/Corrected score for question 1 attempt 1/i);
    await user.selectOptions(select, "2");
    await user.click(screen.getAllByRole("button", { name: /^Save$/i })[0]);

    await waitFor(() =>
      expect(screen.getByText(/Saved corrected score for Question 1\. AI score preserved\./i)).toBeInTheDocument()
    );
    expect(screen.getByText(/5 \/ 27 \(incomplete\)/i)).toBeInTheDocument();
  });

  it("blocks reviewer from opening any page after logging out", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (url: string) => {
      if (url.endsWith("/reviewer/login")) {
        return mockJsonResponse({ access_token: "tok-logout-test", token_type: "bearer", expires_in: 3600 });
      }
      if (url.endsWith("/reviewer/logout")) {
        return mockJsonResponse({ logged_out: true });
      }
      if (url.endsWith("/reviewer/sessions")) {
        return mockJsonResponse({ count: 2, sessions: SAMPLE_SESSIONS, disclaimer: "Research demo" });
      }
      if (url.endsWith("/questions")) {
        return mockJsonResponse(SAMPLE_QUESTIONS);
      }
      return mockJsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { unmount } = render(<ReviewerApp />);
    await user.type(screen.getByLabelText(/Reviewer password/i), "pass");
    await user.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() =>
      expect(screen.getByText(/Reviewer Dashboard — Screening Sessions/i)).toBeInTheDocument()
    );

    // Click Log out -> calls POST /reviewer/logout, immediately returns to Login screen and clears token
    await user.click(screen.getByRole("button", { name: /Log out/i }));
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/reviewer/logout"),
      expect.objectContaining({ method: "POST" })
    );
    expect(screen.getByRole("heading", { name: /Reviewer Portal Sign In/i })).toBeInTheDocument();
    expect(screen.queryByText(/Reviewer Dashboard/i)).not.toBeInTheDocument();
    expect(sessionStorage.getItem("phq9_reviewer_token")).toBeNull();

    // Trying to re-open / remount reviewer portal after logout MUST show Login only
    unmount();
    render(<ReviewerApp />);
    expect(screen.getByRole("heading", { name: /Reviewer Portal Sign In/i })).toBeInTheDocument();
    expect(screen.queryByText(/Reviewer Dashboard/i)).not.toBeInTheDocument();
  });

  it("logs reviewer out automatically after 30 minutes without activity and blocks reopening any page", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(async (url: string) => {
      if (url.endsWith("/reviewer/login")) {
        return mockJsonResponse({ access_token: "tok-idle-test", token_type: "bearer", expires_in: 3600 });
      }
      if (url.endsWith("/reviewer/sessions")) {
        return mockJsonResponse({ count: 2, sessions: SAMPLE_SESSIONS, disclaimer: "Research demo" });
      }
      if (url.endsWith("/questions")) {
        return mockJsonResponse(SAMPLE_QUESTIONS);
      }
      if (url.endsWith("/reviewer/sessions/SessAlert001")) {
        return mockJsonResponse(SAMPLE_DETAIL);
      }
      return mockJsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { unmount } = render(<ReviewerApp />);

    fireEvent.change(screen.getByLabelText(/Reviewer password/i), { target: { value: "secret" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText(/Reviewer Dashboard — Screening Sessions/i)).toBeInTheDocument();

    // Open session details page
    await act(async () => {
      fireEvent.click(screen.getAllByRole("button", { name: /View details/i })[0]);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText(/Session Details/i)).toBeInTheDocument();

    // Advance 30 minutes without any user activity -> automatic logout!
    await act(async () => {
      vi.advanceTimersByTime(REVIEWER_IDLE_TIMEOUT_MS + 1000);
    });

    expect(screen.getByRole("heading", { name: /Reviewer Portal Sign In/i })).toBeInTheDocument();
    expect(
      screen.getByText(/You were logged out after 30 minutes without activity/i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/Session Details/i)).not.toBeInTheDocument();
    expect(sessionStorage.getItem("phq9_reviewer_token")).toBeNull();

    // Even if an expired timestamp sits in sessionStorage on reload, reviewer CANNOT open any page
    sessionStorage.setItem("phq9_reviewer_token", "stale-token");
    sessionStorage.setItem(
      "phq9_reviewer_last_activity",
      String(Date.now() - REVIEWER_IDLE_TIMEOUT_MS - 5000)
    );
    unmount();
    render(<ReviewerApp />);
    expect(screen.getByRole("heading", { name: /Reviewer Portal Sign In/i })).toBeInTheDocument();
    expect(screen.queryByText(/Reviewer Dashboard/i)).not.toBeInTheDocument();
    expect(sessionStorage.getItem("phq9_reviewer_token")).toBeNull();
  });
});
