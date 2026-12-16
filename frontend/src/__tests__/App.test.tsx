import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { DEFAULT_HELPLINES } from "../helplines";

function mockJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Bilingual Screening Frontend (Phase 3)", () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders consent screen with notice, Need help now? modal, and requires consent to start", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockResolvedValueOnce(
      mockJsonResponse(
        {
          session_id: "sess-abc-123",
          language: "english",
          status: "in_progress",
          current_question: 1,
          total_questions: 9,
          current_attempts: 0,
          question: {
            item: 1,
            total_questions: 9,
            text: "Over the last 2 weeks, how often have you had little interest or pleasure in doing things?",
            speak_text: "Over the last 2 weeks, how often have you had little interest or pleasure in doing things?",
            speak_lang: "en-IN",
          },
          safety_stopped: false,
          safe_message: null,
          helplines: null,
          disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
        },
        201
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    // Notice and Need help now? link are visible on start screen
    expect(
      screen.getAllByText(/Research demo only — NOT a clinical diagnosis tool/i).length
    ).toBeGreaterThanOrEqual(1);
    const helpBtn = screen.getByRole("button", { name: /Need help now\?/i });
    await user.click(helpBtn);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Call 14416/i })).toHaveAttribute("href", "tel:14416");
    expect(screen.getByText(/Mon-Sat, hours may vary/i)).toBeInTheDocument();
    expect(screen.queryByText(/KIRAN/i)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Close helpline information/i }));

    // Start button is disabled until consent is checked
    const startBtn = screen.getByRole("button", { name: /Start Screening/i });
    expect(startBtn).toBeDisabled();

    await user.click(screen.getByLabelText(/English/i));
    await user.click(screen.getByRole("checkbox"));
    expect(startBtn).toBeEnabled();

    await user.click(startBtn);

    await waitFor(() => {
      expect(screen.getByText("1 of 9")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [, init] = fetchMock.mock.calls[0];
    expect(JSON.parse(init.body)).toEqual({ language: "english", consent: true });
  });

  it("question screen sends expected_question + fresh request_id, disables Send while checking, and shows mic coming soon", async () => {
    const user = userEvent.setup();
    let resolveAnswer!: (res: Response) => void;
    const answerPromise = new Promise<Response>((res) => {
      resolveAnswer = res;
    });

    const fetchMock = vi
      .fn()
      // POST /sessions
      .mockResolvedValueOnce(
        mockJsonResponse(
          {
            session_id: "sess-q-flow",
            language: "hinglish",
            status: "in_progress",
            current_question: 1,
            total_questions: 9,
            current_attempts: 0,
            question: {
              item: 1,
              total_questions: 9,
              text: "Pichle 2 hafton mein, aapko cheezein karne mein kam interest kitni baar laga hai?",
              speak_text: "पिछले 2 हफ्तों में...",
              speak_lang: "hi-IN",
            },
            safety_stopped: false,
            safe_message: null,
            helplines: null,
            disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
          },
          201
        )
      )
      // POST /sessions/.../answers (delayed to test loading state)
      .mockReturnValueOnce(answerPromise)
      // Second answer on Q2
      .mockResolvedValueOnce(
        mockJsonResponse({
          session_id: "sess-q-flow",
          question_number: 2,
          attempt_number: 1,
          status: "completed",
          safety_stopped: false,
          safe_message: null,
          helplines: null,
          needs_followup: false,
          marked_unanswered: false,
          retry_due_to_model_error: false,
          error: null,
          next_question: null,
          disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
        })
      );

    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /Start Screening/i }));

    await waitFor(() => expect(screen.getByText("1 of 9")).toBeInTheDocument());

    // Mic button is present and clearly labeled coming soon
    const micBtn = screen.getByRole("button", { name: /Record voice answer.*coming soon/i });
    expect(micBtn).toBeDisabled();

    const textarea = screen.getByLabelText(/Type your answer/i);
    await user.type(textarea, "Kuch din mann nahi laga");

    const sendBtn = screen.getByRole("button", { name: /Send Answer/i });
    await user.click(sendBtn);

    // While waiting: Send button is disabled and says "Checking your answer..."
    const checkingBtn = await screen.findByRole("button", { name: /Checking your answer\.\.\./i });
    expect(checkingBtn).toBeDisabled();

    // Verify expected_question=1 and non-empty request_id were sent
    const [, firstAnsInit] = fetchMock.mock.calls[1];
    const firstPayload = JSON.parse(firstAnsInit.body);
    expect(firstPayload.expected_question).toBe(1);
    expect(typeof firstPayload.request_id).toBe("string");
    expect(firstPayload.request_id.length).toBeGreaterThan(5);

    // Resolve Q1 -> moves to Q2
    resolveAnswer(
      mockJsonResponse({
        session_id: "sess-q-flow",
        question_number: 1,
        attempt_number: 1,
        status: "in_progress",
        safety_stopped: false,
        safe_message: null,
        helplines: null,
        needs_followup: false,
        marked_unanswered: false,
        retry_due_to_model_error: false,
        error: null,
        next_question: {
          item: 2,
          total_questions: 9,
          text: "Pichle 2 hafton mein, aapko kitni baar udaas feel hua hai?",
          speak_text: "पिछले 2 हफ्तों में...",
          speak_lang: "hi-IN",
        },
        disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
      })
    );

    await waitFor(() => expect(screen.getByText("2 of 9")).toBeInTheDocument());

    // Submit Q2 -> verify fresh request_id and expected_question=2 -> ends cleanly
    await user.type(screen.getByLabelText(/Type your answer/i), "Bilkul nahi");
    await user.click(screen.getByRole("button", { name: /Send Answer/i }));

    await waitFor(() =>
      expect(screen.getByText(/Thank You for Completing the Screening Demo/i)).toBeInTheDocument()
    );
    const [, secondAnsInit] = fetchMock.mock.calls[2];
    const secondPayload = JSON.parse(secondAnsInit.body);
    expect(secondPayload.expected_question).toBe(2);
    expect(secondPayload.request_id).not.toBe(firstPayload.request_id);
  });

  it("shows safety screen with helplines, no continue button, and keeps showing it after page refresh", async () => {
    const user = userEvent.setup();
    const safetyBody = {
      session_id: "sess-safety-1",
      question_number: 1,
      attempt_number: 1,
      status: "stopped_for_safety",
      safety_stopped: true,
      safe_message: "Please call Tele-MANAS 14416 right now.",
      helplines: DEFAULT_HELPLINES,
      needs_followup: false,
      marked_unanswered: false,
      retry_due_to_model_error: false,
      error: null,
      next_question: null,
      disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
    };

    const fetchMock = vi
      .fn()
      // Create session
      .mockResolvedValueOnce(
        mockJsonResponse(
          {
            session_id: "sess-safety-1",
            language: "english",
            status: "in_progress",
            current_question: 1,
            total_questions: 9,
            current_attempts: 0,
            question: {
              item: 1,
              total_questions: 9,
              text: "Over the last 2 weeks, how often have you had little interest?",
              speak_text: "Over the last 2 weeks...",
              speak_lang: "en-IN",
            },
            safety_stopped: false,
            safe_message: null,
            helplines: null,
            disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
          },
          201
        )
      )
      // Submit answer -> safety_stopped true
      .mockResolvedValueOnce(mockJsonResponse(safetyBody))
      // Simulated page refresh -> GET /sessions/sess-safety-1
      .mockResolvedValueOnce(
        mockJsonResponse({
          session_id: "sess-safety-1",
          language: "english",
          status: "stopped_for_safety",
          current_question: null,
          total_questions: 9,
          current_attempts: 1,
          question: null,
          safety_stopped: true,
          safe_message: "Please call Tele-MANAS 14416 right now.",
          helplines: DEFAULT_HELPLINES,
          disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
        })
      );

    vi.stubGlobal("fetch", fetchMock);

    const { unmount } = render(<App />);
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /Start Screening/i }));
    await waitFor(() => expect(screen.getByText("1 of 9")).toBeInTheDocument());

    await user.type(screen.getByLabelText(/Type your answer/i), "I want to die");
    await user.click(screen.getByRole("button", { name: /Send Answer/i }));

    await waitFor(() =>
      expect(screen.getByText(/Support is Available Right Now/i)).toBeInTheDocument()
    );
    expect(screen.getByRole("link", { name: /Call 14416/i })).toHaveAttribute("href", "tel:14416");
    // Must have NO button to continue the questionnaire
    expect(screen.queryByRole("button", { name: /Continue|Next|Send Answer/i })).not.toBeInTheDocument();

    // Simulate full page refresh (unmount + remount) -> must show safety screen again!
    unmount();
    render(<App />);

    await waitFor(() =>
      expect(screen.getByText(/Support is Available Right Now/i)).toBeInTheDocument()
    );
    expect(screen.getByRole("link", { name: /Call 14416/i })).toBeInTheDocument();
  });

  it("shows helpline numbers along with error message when server cannot be reached", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError("Failed to fetch"));
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /Start Screening/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(screen.getByText(/Could not reach the screening server/i)).toBeInTheDocument();
    // Helplines must appear alongside the error!
    expect(screen.getByRole("link", { name: /Call 14416/i })).toHaveAttribute("href", "tel:14416");
    expect(screen.getByRole("link", { name: /Call 112/i })).toHaveAttribute("href", "tel:112");
  });

  it("allows deleting answers on the end screen", async () => {
    const user = userEvent.setup();
    sessionStorage.setItem("phq9_demo_session_id", "sess-done-1");

    const fetchMock = vi
      .fn()
      // GET /sessions/sess-done-1 -> completed
      .mockResolvedValueOnce(
        mockJsonResponse({
          session_id: "sess-done-1",
          language: "english",
          status: "completed",
          current_question: null,
          total_questions: 9,
          current_attempts: 0,
          question: null,
          safety_stopped: false,
          safe_message: null,
          helplines: null,
          disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
        })
      )
      // DELETE /sessions/sess-done-1
      .mockResolvedValueOnce(mockJsonResponse({ deleted: true, session_id: "sess-done-1" }));

    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await waitFor(() =>
      expect(screen.getByText(/Thank You for Completing the Screening Demo/i)).toBeInTheDocument()
    );
    await user.click(screen.getByRole("button", { name: /Delete my answers/i }));

    await waitFor(() =>
      expect(screen.getByText(/permanently deleted/i)).toBeInTheDocument()
    );
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/sessions/sess-done-1"),
      expect.objectContaining({ method: "DELETE" })
    );
  });
});
