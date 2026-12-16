import type {
  Helpline,
  ScreeningLanguage,
  SessionResponse,
  SubmitAnswerResponse,
  TranscribeResponse,
} from "./types";

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ||
  "http://127.0.0.1:8000";

export class ApiError extends Error {
  status: number;
  isNetworkError: boolean;
  safetyStopped: boolean;
  safeMessage?: string;
  helplines?: Helpline[];

  constructor(
    message: string,
    opts: {
      status?: number;
      isNetworkError?: boolean;
      safetyStopped?: boolean;
      safeMessage?: string;
      helplines?: Helpline[];
    } = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = opts.status ?? 0;
    this.isNetworkError = opts.isNetworkError ?? false;
    this.safetyStopped = opts.safetyStopped ?? false;
    this.safeMessage = opts.safeMessage;
    this.helplines = opts.helplines;
  }
}

export function generateRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });
  } catch {
    throw new ApiError(
      "Could not reach the screening server. Please check your connection and try again.",
      { isNetworkError: true }
    );
  }

  let data: Record<string, unknown> | null = null;
  try {
    data = (await resp.json()) as Record<string, unknown>;
  } catch {
    data = null;
  }

  if (!resp.ok) {
    const detail = data?.detail;
    if (detail && typeof detail === "object") {
      const obj = detail as Record<string, unknown>;
      const isSafety = obj.status === "stopped_for_safety";
      throw new ApiError(
        typeof obj.message === "string" ? obj.message : `Request failed (${resp.status})`,
        {
          status: resp.status,
          safetyStopped: isSafety,
          safeMessage: typeof obj.safe_message === "string" ? obj.safe_message : undefined,
          helplines: Array.isArray(obj.helplines) ? (obj.helplines as Helpline[]) : undefined,
        }
      );
    }
    throw new ApiError(
      typeof detail === "string"
        ? detail
        : `Server returned an error (${resp.status}). Please try again.`,
      { status: resp.status, isNetworkError: resp.status >= 500 }
    );
  }

  return data as unknown as T;
}

export function createSession(language: ScreeningLanguage, consent: boolean): Promise<SessionResponse> {
  return requestJson<SessionResponse>("/sessions", {
    method: "POST",
    body: JSON.stringify({ language, consent }),
  });
}

export function getSession(sessionId: string): Promise<SessionResponse> {
  return requestJson<SessionResponse>(`/sessions/${encodeURIComponent(sessionId)}`, {
    method: "GET",
  });
}

export function submitAnswer(
  sessionId: string,
  payload: {
    text: string;
    input_type: "text" | "voice";
    expected_question: number;
    request_id: string;
  }
): Promise<SubmitAnswerResponse> {
  return requestJson<SubmitAnswerResponse>(
    `/sessions/${encodeURIComponent(sessionId)}/answers`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export function abandonSession(sessionId: string): Promise<SessionResponse> {
  return requestJson<SessionResponse>(
    `/sessions/${encodeURIComponent(sessionId)}/abandon`,
    { method: "POST" }
  );
}

export function deleteSession(sessionId: string): Promise<{ deleted: boolean; session_id: string }> {
  return requestJson<{ deleted: boolean; session_id: string }>(
    `/sessions/${encodeURIComponent(sessionId)}`,
    { method: "DELETE" }
  );
}

export function deleteSessionAnswers(
  sessionId: string
): Promise<{ answers_deleted: boolean; reviewer_alert_preserved: boolean; session_id: string }> {
  return requestJson<{
    answers_deleted: boolean;
    reviewer_alert_preserved: boolean;
    session_id: string;
  }>(`/sessions/${encodeURIComponent(sessionId)}/answers`, { method: "DELETE" });
}

export async function transcribeAudio(
  audioBlob: Blob,
  opts: {
    filename: string;
    language?: ScreeningLanguage;
    sessionId?: string | null;
    questionNumber?: number | null;
  }
): Promise<TranscribeResponse> {
  const form = new FormData();
  form.append("audio", audioBlob, opts.filename);
  // Send session language so the server routes English -> openai/whisper-small
  // and Hindi/Hinglish -> collabora/whisper-small-hindi
  if (opts.language) {
    form.append("language", opts.language);
  }
  if (opts.sessionId) {
    form.append("session_id", opts.sessionId);
  }
  if (typeof opts.questionNumber === "number") {
    form.append("question_number", String(opts.questionNumber));
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}/transcribe`, {
      method: "POST",
      body: form,
    });
  } catch {
    throw new ApiError("Could not reach the server to transcribe voice.", {
      isNetworkError: true,
    });
  }

  let data: Record<string, unknown> | null = null;
  try {
    data = (await resp.json()) as Record<string, unknown>;
  } catch {
    data = null;
  }

  if (!resp.ok) {
    throw new ApiError(`Voice transcription failed (${resp.status}).`, {
      status: resp.status,
      isNetworkError: resp.status >= 500,
    });
  }

  return data as unknown as TranscribeResponse;
}
