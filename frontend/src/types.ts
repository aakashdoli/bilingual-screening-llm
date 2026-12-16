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
