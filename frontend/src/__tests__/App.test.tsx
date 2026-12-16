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

describe("Bilingual Screening Frontend (Phase 3 + Part A Fixes)", () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("puts language selector FIRST on consent screen, opens Need help now? modal, and requires consent to start", async () => {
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

    // Language selector MUST appear before the main start title
    const langGroup = screen.getByRole("radiogroup", { name: /Choose your language/i });
    const startTitle = screen.getByRole("heading", {
      name: /Bilingual PHQ-9 Mental-Health Screening Demo/i,
    });
    expect(
      langGroup.compareDocumentPosition(startTitle) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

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

    // Live voice mic button is enabled in Phase 4
    const micBtn = screen.getByRole("button", { name: /Tap to speak your answer/i });
    expect(micBtn).toBeEnabled();

    const textarea = screen.getByLabelText(/Type your answer/i);
    await user.type(textarea, "Several days");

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
          text: "Over the last 2 weeks, how often have you felt down?",
          speak_text: "Over the last 2 weeks...",
          speak_lang: "en-IN",
        },
        disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
      })
    );

    await waitFor(() => expect(screen.getByText("2 of 9")).toBeInTheDocument());

    // Submit Q2 -> verify fresh request_id and expected_question=2 -> ends cleanly
    await user.type(screen.getByLabelText(/Type your answer/i), "Not at all");
    await user.click(screen.getByRole("button", { name: /Send Answer/i }));

    await waitFor(() =>
      expect(screen.getByText(/Thank You for Completing the Screening Demo/i)).toBeInTheDocument()
    );
    const [, secondAnsInit] = fetchMock.mock.calls[2];
    const secondPayload = JSON.parse(secondAnsInit.body);
    expect(secondPayload.expected_question).toBe(2);
    expect(secondPayload.request_id).not.toBe(firstPayload.request_id);
  });

  it("drops the first reply, retries with the SAME request_id, and recovers cleanly without technical errors", async () => {
    const user = userEvent.setup();
    const fetchMock = vi
      .fn()
      // Create session
      .mockResolvedValueOnce(
        mockJsonResponse(
          {
            session_id: "sess-lost-reply",
            language: "english",
            status: "in_progress",
            current_question: 1,
            total_questions: 9,
            current_attempts: 0,
            question: {
              item: 1,
              total_questions: 9,
              text: "Question 1 text",
              speak_text: "Question 1 text",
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
      // First POST /answers: network drops reply AFTER server saved it
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      // Retry POST /answers: server recognizes repeated request_id and returns current state (Q2)
      .mockResolvedValueOnce(
        mockJsonResponse({
          session_id: "sess-lost-reply",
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
            text: "Question 2 text",
            speak_text: "Question 2 text",
            speak_lang: "en-IN",
          },
          disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
        })
      );

    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /Start Screening/i }));
    await waitFor(() => expect(screen.getByText("1 of 9")).toBeInTheDocument());

    await user.type(screen.getByLabelText(/Type your answer/i), "Several days");
    await user.click(screen.getByRole("button", { name: /Send Answer/i }));

    // Friendly error shown, answer still in box, NO technical error text
    await waitFor(() =>
      expect(screen.getByText(/Your answer is still in the box/i)).toBeInTheDocument()
    );
    expect(screen.queryByText(/Failed to fetch|Stale submission|409/i)).not.toBeInTheDocument();
    expect(screen.getByLabelText(/Type your answer/i)).toHaveValue("Several days");

    // Click Send Answer again with same text -> MUST send the exact same request_id!
    await user.click(screen.getByRole("button", { name: /Send Answer/i }));

    await waitFor(() => expect(screen.getByText("2 of 9")).toBeInTheDocument());

    const firstBody = JSON.parse(fetchMock.mock.calls[1][1].body);
    const retryBody = JSON.parse(fetchMock.mock.calls[2][1].body);
    expect(retryBody.request_id).toBe(firstBody.request_id);
    expect(retryBody.text).toBe("Several days");
  });

  it("reloads the session on any non-safety 409 and never shows technical messages", async () => {
    const user = userEvent.setup();
    const fetchMock = vi
      .fn()
      // Create session
      .mockResolvedValueOnce(
        mockJsonResponse(
          {
            session_id: "sess-409-sync",
            language: "english",
            status: "in_progress",
            current_question: 1,
            total_questions: 9,
            current_attempts: 0,
            question: {
              item: 1,
              total_questions: 9,
              text: "Question 1 text",
              speak_text: "Question 1 text",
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
      // Server returns a non-safety 409 conflict
      .mockResolvedValueOnce(
        mockJsonResponse(
          { detail: "Stale submission: expected question 1, but session is currently on question 2." },
          409
        )
      )
      // Frontend automatically reloads GET /sessions/sess-409-sync
      .mockResolvedValueOnce(
        mockJsonResponse({
          session_id: "sess-409-sync",
          language: "english",
          status: "in_progress",
          current_question: 2,
          total_questions: 9,
          current_attempts: 0,
          question: {
            item: 2,
            total_questions: 9,
            text: "Question 2 text",
            speak_text: "Question 2 text",
            speak_lang: "en-IN",
          },
          safety_stopped: false,
          safe_message: null,
          helplines: null,
          disclaimer: "Research demo only — NOT a clinical diagnosis tool.",
        })
      );

    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /Start Screening/i }));
    await waitFor(() => expect(screen.getByText("1 of 9")).toBeInTheDocument());

    await user.type(screen.getByLabelText(/Type your answer/i), "Some answer");
    await user.click(screen.getByRole("button", { name: /Send Answer/i }));

    await waitFor(() => expect(screen.getByText("2 of 9")).toBeInTheDocument());
    expect(screen.getByText(/We refreshed your progress/i)).toBeInTheDocument();
    expect(screen.queryByText(/Stale submission|409/i)).not.toBeInTheDocument();
  });

  it("translates all screens into Hindi, shows Hindi FIRST on safety screen, and supports deleting safety answers while preserving alert", async () => {
    const user = userEvent.setup();
    const fetchMock = vi
      .fn()
      // POST /sessions (hindi)
      .mockResolvedValueOnce(
        mockJsonResponse(
          {
            session_id: "sess-hi-1",
            language: "hindi",
            status: "in_progress",
            current_question: 1,
            total_questions: 9,
            current_attempts: 0,
            question: {
              item: 1,
              total_questions: 9,
              text: "पिछले 2 हफ्तों में, आपको कामों में कम रुचि या आनंद कितनी बार महसूस हुआ है?",
              speak_text: "पिछले 2 हफ्तों में...",
              speak_lang: "hi-IN",
            },
            safety_stopped: false,
            safe_message: null,
            helplines: null,
            disclaimer: "Research demo only",
          },
          201
        )
      )
      // POST /answers -> safety stop
      .mockResolvedValueOnce(
        mockJsonResponse({
          session_id: "sess-hi-1",
          question_number: 1,
          attempt_number: 1,
          status: "stopped_for_safety",
          safety_stopped: true,
          safe_message: "English default message",
          helplines: DEFAULT_HELPLINES,
          needs_followup: false,
          marked_unanswered: false,
          retry_due_to_model_error: false,
          error: null,
          next_question: null,
          disclaimer: "Research demo only",
        })
      )
      // DELETE /sessions/sess-hi-1/answers
      .mockResolvedValueOnce(
        mockJsonResponse({
          answers_deleted: true,
          reviewer_alert_preserved: true,
          session_id: "sess-hi-1",
        })
      );

    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    // Select Hindi on start screen -> entire UI translates to Hindi
    await user.click(screen.getByLabelText(/हिंदी \(Hindi\)/i));
    expect(screen.getByText(/द्विभाषी PHQ-9 मानसिक स्वास्थ्य स्क्रीनिंग डेमो/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /क्या अभी मदद चाहिए\?/ })).toBeInTheDocument();

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /स्क्रीनिंग शुरू करें/ }));

    await waitFor(() => expect(screen.getByText("9 में से 1")).toBeInTheDocument());

    await user.type(screen.getByLabelText(/अपना जवाब लिखें/), "मैं जीना नहीं चाहता");
    await user.click(screen.getByRole("button", { name: /जवाब भेजें/ }));

    // Safety screen shows Hindi FIRST before English backup note
    const hiHeading = await screen.findByRole("heading", { name: /अभी सहायता उपलब्ध है/ });
    const enBackup = screen.getByText(/English support:/);
    expect(
      hiHeading.compareDocumentPosition(enBackup) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    // Helplines appear in Hindi with tap-to-call
    expect(screen.getByRole("link", { name: /कॉल करें 14416/ })).toHaveAttribute("href", "tel:14416");
    // No button to continue questionnaire
    expect(screen.queryByRole("button", { name: /जवाब भेजें|आगे बढ़ें/ })).not.toBeInTheDocument();

    // "Delete my answers" button is present below helplines and explains alert is kept
    expect(screen.getByText(/गुमनाम सुरक्षा अलर्ट बना रहेगा/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /मेरे जवाब हटाएँ/ }));

    await waitFor(() =>
      expect(screen.getByText(/आपके सहेजे गए जवाबों का टेक्स्ट हटा दिया गया है/)).toBeInTheDocument()
    );
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining("/sessions/sess-hi-1/answers"),
      expect.objectContaining({ method: "DELETE" })
    );
  });

  it("translates all screens into Hinglish when Hinglish is chosen", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", vi.fn());
    render(<App />);

    await user.click(screen.getByLabelText(/Hinglish/i));
    expect(screen.getByText(/Apni bhasha chunein/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Abhi madad chahiye\?/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Screening Shuru Karein/i })).toBeDisabled();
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
      .mockResolvedValueOnce(mockJsonResponse(safetyBody))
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
          answers_deleted: false,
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
    expect(screen.queryByRole("button", { name: /Continue|Next|Send Answer/i })).not.toBeInTheDocument();

    // Simulate full page refresh -> must show safety screen again!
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
    expect(screen.getByText(/We could not reach the server right now/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Call 14416/i })).toHaveAttribute("href", "tel:14416");
    expect(screen.getByRole("link", { name: /Call 112/i })).toHaveAttribute("href", "tel:112");
  });

  it("allows deleting answers on the end screen", async () => {
    const user = userEvent.setup();
    sessionStorage.setItem("phq9_demo_session_id", "sess-done-1");

    const fetchMock = vi
      .fn()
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

  it("speaks Devanagari with hi-IN for Hinglish, and warns clearly if no Hindi voice is installed", async () => {
    const user = userEvent.setup();
    const spokenUtterances: Array<{ text: string; lang: string }> = [];

    class MockUtterance {
      text: string;
      lang = "";
      rate = 1;
      voice: SpeechSynthesisVoice | null = null;
      onstart: (() => void) | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(text: string) {
        this.text = text;
      }
    }

    const voicesList: SpeechSynthesisVoice[] = [];
    vi.stubGlobal("SpeechSynthesisUtterance", MockUtterance);
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        getVoices: () => voicesList,
        speak: (u: MockUtterance) => {
          spokenUtterances.push({ text: u.text, lang: u.lang });
        },
        cancel: vi.fn(),
      },
    });

    const fetchMock = vi.fn().mockResolvedValueOnce(
      mockJsonResponse(
        {
          session_id: "sess-hinglish-tts",
          language: "hinglish",
          status: "in_progress",
          current_question: 1,
          total_questions: 9,
          current_attempts: 0,
          question: {
            item: 1,
            total_questions: 9,
            opening_line:
              "Pichle 2 saptahon mein, aap in samasyaon mein se kisi se bhi kitni baar pareshan rahe/rahi hain?",
            item_text: "Kuch karne mein bahut kam dilchaspi ya maza aana",
            text: "Pichle 2 saptahon mein, aap in samasyaon mein se kisi se bhi kitni baar pareshan rahe/rahi hain?\nKuch karne mein bahut kam dilchaspi ya maza aana",
            speak_text:
              "पिछले 2 सप्ताहों में, आप इन समस्याओं में से किसी से भी कितनी बार परेशान रहे/रही हैं? कुछ करने में बहुत कम दिलचस्पी या मज़ा आना",
            speak_lang: "hi-IN",
            is_validated: false,
            validation_note: "Not validated — Romanized version of the published Hindi PHQ-9 wording.",
          },
          safety_stopped: false,
          safe_message: null,
          helplines: null,
          disclaimer: "Research demo only",
        },
        201
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await user.click(screen.getByLabelText(/Hinglish/i));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /Screening Shuru Karein/i }));

    // Roman Hinglish opening line + exact item + "not validated" badge are shown;
    // because no Hindi voice is installed, notice appears and speak() was NOT called
    await waitFor(() =>
      expect(screen.getByText(/Kuch karne mein bahut kam dilchaspi ya maza aana/i)).toBeInTheDocument()
    );
    expect(screen.getByText(/Pichle 2 saptahon mein, aap in samasyaon/i)).toBeInTheDocument();
    expect(screen.getByText(/not validated/i)).toBeInTheDocument();
    expect(screen.getByText(/Hindi voice installed nahi hai/i)).toBeInTheDocument();
    expect(spokenUtterances).toHaveLength(0);

    // Now install a hi-IN voice and click Replay -> speaks BOTH opening line AND exact published Hindi item aloud!
    voicesList.push({ lang: "hi-IN", name: "Lekha" } as SpeechSynthesisVoice);
    await user.click(screen.getByRole("button", { name: /Sawal phir se sunein/i }));
    expect(spokenUtterances).toHaveLength(1);
    expect(spokenUtterances[0].lang).toBe("hi-IN");
    expect(spokenUtterances[0].text).toContain("पिछले 2 सप्ताहों में");
    expect(spokenUtterances[0].text).toContain("कुछ करने में बहुत कम दिलचस्पी या मज़ा आना");
  });

  it("records voice, shows editable transcript without auto-sending, and handles raw safety stop + repeated text + mic denial", async () => {
    const user = userEvent.setup();

    class FakeMediaRecorder {
      static isTypeSupported = vi.fn().mockImplementation((m: string) => m === "audio/webm");
      mimeType = "audio/webm";
      state: "inactive" | "recording" = "inactive";
      ondataavailable: ((e: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      start() {
        this.state = "recording";
      }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob(["fake-audio"], { type: "audio/webm" }) });
        this.onstop?.();
      }
    }

    const fakeStream = { getTracks: () => [{ stop: vi.fn() }] };
    const getUserMediaMock = vi.fn().mockResolvedValue(fakeStream);
    vi.stubGlobal("MediaRecorder", FakeMediaRecorder);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });

    const fetchMock = vi
      .fn()
      // 1. POST /sessions
      .mockResolvedValueOnce(
        mockJsonResponse(
          {
            session_id: "sess-voice-1",
            language: "english",
            status: "in_progress",
            current_question: 1,
            total_questions: 9,
            current_attempts: 0,
            question: {
              item: 1,
              total_questions: 9,
              text: "Question 1 voice test",
              speak_text: "Question 1 voice test",
              speak_lang: "en-IN",
            },
            safety_stopped: false,
            safe_message: null,
            helplines: null,
            disclaimer: "Research demo only",
          },
          201
        )
      )
      // 2. POST /transcribe -> repeated hallucination
      .mockResolvedValueOnce(
        mockJsonResponse({
          text: "Thank you. Thank you. Thank you.",
          model: "openai/whisper-small",
          is_empty_or_repeated: true,
          safety_stopped: false,
          safe_message: null,
          helplines: null,
        })
      )
      // 3. POST /transcribe -> clean transcript (must NOT auto-send!)
      .mockResolvedValueOnce(
        mockJsonResponse({
          text: "Several days this week",
          model: "openai/whisper-small",
          is_empty_or_repeated: false,
          safety_stopped: false,
          safe_message: null,
          helplines: null,
        })
      )
      // 4. POST /answers -> Q2
      .mockResolvedValueOnce(
        mockJsonResponse({
          session_id: "sess-voice-1",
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
            text: "Question 2 voice test",
            speak_text: "Question 2 voice test",
            speak_lang: "en-IN",
          },
          disclaimer: "Research demo only",
        })
      )
      // 5. POST /transcribe on Q2 -> raw transcript triggers safety stop immediately!
      .mockResolvedValueOnce(
        mockJsonResponse({
          text: "I want to die",
          model: "openai/whisper-small",
          is_empty_or_repeated: false,
          safety_stopped: true,
          safe_message: "Please call Tele-MANAS 14416",
          helplines: DEFAULT_HELPLINES,
        })
      );

    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /Start Screening/i }));
    await waitFor(() => expect(screen.getByText("1 of 9")).toBeInTheDocument());

    // First recording -> repeated text -> asks user to try again or type
    await user.click(screen.getByRole("button", { name: /Tap to speak your answer/i }));
    expect(screen.getByText(/Recording\.\.\./i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Stop recording/i }));
    await waitFor(() =>
      expect(screen.getByText(/could not clearly catch what you said/i)).toBeInTheDocument()
    );
    expect(screen.getByLabelText(/Type your answer/i)).toHaveValue("");

    // Second recording -> transcript shown in box, NOT auto-sent!
    await user.click(screen.getByRole("button", { name: /Tap to speak your answer/i }));
    await user.click(screen.getByRole("button", { name: /Stop recording/i }));
    await waitFor(() =>
      expect(screen.getByLabelText(/Type your answer/i)).toHaveValue("Several days this week")
    );
    expect(screen.getByText(/Check your transcript below/i)).toBeInTheDocument();
    // Still on Q1 (not auto-sent!) and only 3 fetch calls so far
    expect(screen.getByText("1 of 9")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(3);

    // User edits transcript then clicks Send -> submits with input_type: "voice"
    await user.type(screen.getByLabelText(/Type your answer/i), " mostly");
    await user.click(screen.getByRole("button", { name: /Send Answer/i }));
    await waitFor(() => expect(screen.getByText("2 of 9")).toBeInTheDocument());
    const submittedBody = JSON.parse(fetchMock.mock.calls[3][1].body);
    expect(submittedBody.input_type).toBe("voice");
    expect(submittedBody.text).toBe("Several days this week mostly");

    // Third recording on Q2 -> raw transcript triggers safety immediately (before user can edit!)
    await user.click(screen.getByRole("button", { name: /Tap to speak your answer/i }));
    await user.click(screen.getByRole("button", { name: /Stop recording/i }));
    await waitFor(() =>
      expect(screen.getByText(/Support is Available Right Now/i)).toBeInTheDocument()
    );
    expect(screen.getByRole("link", { name: /Call 14416/i })).toBeInTheDocument();
  });

  it("shows friendly localized notice when microphone permission is denied", async () => {
    const user = userEvent.setup();
    const deniedErr = new Error("Permission denied");
    deniedErr.name = "NotAllowedError";
    vi.stubGlobal("MediaRecorder", class {});
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockRejectedValueOnce(deniedErr) },
    });

    const fetchMock = vi.fn().mockResolvedValueOnce(
      mockJsonResponse(
        {
          session_id: "sess-mic-deny",
          language: "english",
          status: "in_progress",
          current_question: 1,
          total_questions: 9,
          current_attempts: 0,
          question: {
            item: 1,
            total_questions: 9,
            text: "Question 1",
            speak_text: "Question 1",
            speak_lang: "en-IN",
          },
          safety_stopped: false,
          safe_message: null,
          helplines: null,
          disclaimer: "Research demo only",
        },
        201
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: /Start Screening/i }));
    await waitFor(() => expect(screen.getByText("1 of 9")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /Tap to speak your answer/i }));
    await waitFor(() =>
      expect(screen.getByText(/Microphone permission was denied/i)).toBeInTheDocument()
    );
  });
});
