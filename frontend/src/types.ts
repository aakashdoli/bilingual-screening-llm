export type ScreeningLanguage = "english" | "hindi" | "hinglish";

export interface Helpline {
  name: string;
  number: string;
  tel: string;
  alt_tel?: string;
  hours: string;
  source?: string;
}

export interface QuestionPayload {
  item: number;
  total_questions: number;
  opening_line?: string | null;
  item_text?: string | null;
  text: string;
  speak_text: string;
  speak_lang: string;
  is_validated?: boolean;
  validation_note?: string | null;
}

export interface SessionResponse {
  session_id: string;
  language: ScreeningLanguage;
  status: "in_progress" | "completed" | "stopped_for_safety" | "abandoned";
  current_question: number | null;
  total_questions: number;
  current_attempts: number;
  question: QuestionPayload | null;
  safety_stopped: boolean;
  safe_message: string | null;
  helplines: Helpline[] | null;
  answers_deleted?: boolean;
  disclaimer: string;
}

export interface SubmitAnswerResponse {
  session_id: string;
  question_number: number;
  attempt_number: number;
  status: "in_progress" | "completed" | "stopped_for_safety" | "abandoned";
  safety_stopped: boolean;
  safe_message: string | null;
  helplines: Helpline[] | null;
  needs_followup: boolean;
  followup_prompt?: string | null;
  remaining_followups?: number;
  remaining_retries?: number;
  marked_unanswered: boolean;
  retry_due_to_model_error: boolean;
  error: string | null;
  next_question: QuestionPayload | null;
  disclaimer: string;
}

export interface TranscribeResponse {
  text: string;
  model: string;
  is_empty_or_repeated: boolean;
  safety_stopped: boolean;
  safe_message: string | null;
  helplines: Helpline[] | null;
  disclaimer?: string;
}

export interface ReviewerAlertItem {
  id: number;
  answer_id: number | null;
  alert_type: string;
  question_number: number;
  reasons: string[];
  created_at: string | null;
  seen_at: string | null;
}

export interface ReviewerAnswerItem {
  id: number;
  question_number: number;
  attempt_number: number;
  answer_text: string;
  input_type: "text" | "voice" | string;
  model_score: number | null;
  score_source?: "official_answer" | "ai" | string | null;
  reviewer_score: number | null;
  effective_score: number | null;
  detected_language: string | null;
  needs_followup: boolean;
  unanswered: boolean;
  safety_flag: boolean;
  safety_reasons: string[];
  is_late_answer: boolean;
  model_error: string | null;
  created_at: string | null;
}

export interface ReviewerSessionSummary {
  id: string;
  language: ScreeningLanguage;
  status: "in_progress" | "completed" | "stopped_for_safety" | "abandoned";
  consent_at: string | null;
  started_at: string | null;
  ended_at: string | null;
  screening_total_score: number | null;
  score_complete: boolean;
  has_reviewer_alert: boolean;
  alert_reasons: string[];
  alerts_count: number;
  unseen_alerts_count: number;
  answers_count: number;
  answers_deleted: boolean;
}

export interface ReviewerSessionDetail extends ReviewerSessionSummary {
  answers: ReviewerAnswerItem[];
  alerts: ReviewerAlertItem[];
  disclaimer?: string;
}

export interface QuestionCatalogItem {
  item: number;
  short_name: string;
  english: string;
  hindi: string;
  hinglish: string;
}
