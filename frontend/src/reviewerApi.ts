import { ApiError } from "./api";
import type {
  QuestionCatalogItem,
  ReviewerAlertItem,
  ReviewerAnswerItem,
  ReviewerSessionDetail,
  ReviewerSessionSummary,
} from "./types";

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ||
  "http://127.0.0.1:8000";

async function reviewerRequestJson<T>(
  path: string,
  opts: {
    method?: string;
    token?: string | null;
    body?: unknown;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (opts.token) {
    headers["Authorization"] = `Bearer ${opts.token}`;
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      method: opts.method || "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new ApiError("Could not reach the screening server. Please check your connection.", {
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
    const detail = data?.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : `Request failed (${resp.status}).`;
    throw new ApiError(msg, {
      status: resp.status,
      isNetworkError: resp.status >= 500,
    });
  }

  return data as unknown as T;
}

export function reviewerLogin(
  password: string
): Promise<{ access_token: string; token_type: string; expires_in: number }> {
  return reviewerRequestJson("/reviewer/login", {
    method: "POST",
    body: { password },
  });
}

export function reviewerLogout(token: string): Promise<{ logged_out: boolean }> {
  return reviewerRequestJson("/reviewer/logout", {
    method: "POST",
    token,
  });
}

export function reviewerListSessions(
  token: string
): Promise<{ count: number; sessions: ReviewerSessionSummary[]; disclaimer: string }> {
  return reviewerRequestJson("/reviewer/sessions", { token });
}

export function reviewerGetSession(
  token: string,
  sessionId: string
): Promise<ReviewerSessionDetail> {
  return reviewerRequestJson(`/reviewer/sessions/${encodeURIComponent(sessionId)}`, { token });
}

export function reviewerCorrectScore(
  token: string,
  sessionId: string,
  answerId: number,
  reviewerScore: number | null
): Promise<{
  session_id: string;
  screening_total_score: number | null;
  score_complete: boolean;
  answer: ReviewerAnswerItem;
}> {
  return reviewerRequestJson(
    `/reviewer/sessions/${encodeURIComponent(sessionId)}/answers/${answerId}`,
    {
      method: "PATCH",
      token,
      body: { reviewer_score: reviewerScore },
    }
  );
}

export function reviewerMarkAlertSeen(
  token: string,
  sessionId: string,
  alertId: number
): Promise<{
  session_id: string;
  alert: ReviewerAlertItem;
  unseen_alerts_count: number;
}> {
  return reviewerRequestJson(
    `/reviewer/sessions/${encodeURIComponent(sessionId)}/alerts/${alertId}/seen`,
    {
      method: "PATCH",
      token,
    }
  );
}

export function reviewerDeleteSession(
  token: string,
  sessionId: string
): Promise<{ deleted: boolean; session_id: string }> {
  return reviewerRequestJson(`/reviewer/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    token,
  });
}

export async function reviewerExportCsv(token: string): Promise<string> {
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}/reviewer/export.csv`, {
      method: "GET",
      headers: { Authorization: `Bearer ${token}` },
    });
  } catch {
    throw new ApiError("Could not reach the server to download CSV.", { isNetworkError: true });
  }
  if (!resp.ok) {
    throw new ApiError(`CSV export failed (${resp.status}).`, { status: resp.status });
  }
  return resp.text();
}

export function fetchQuestionsCatalog(): Promise<{ items: QuestionCatalogItem[] }> {
  return reviewerRequestJson("/questions");
}
