/**
 * Browser Web Speech API (TTS) and MediaRecorder helpers for Phase 4 voice screening.
 *
 * - English questions speak with `en-IN` (falling back to any `en` voice).
 * - Hindi and Hinglish questions speak the Devanagari `speak_text` with `hi-IN`
 *   (falling back to any `hi` voice). If no Hindi voice is installed, we do NOT
 *   speak Devanagari through an English voice — we fall back to text-only and tell the user.
 * - Supports Chrome (`audio/webm`) and Safari (`audio/mp4`) MediaRecorder formats.
 */

export const MAX_RECORDING_SECONDS = 60;

export interface SpeakResult {
  supported: boolean;
  voiceFound: boolean;
  missingHindiVoice: boolean;
}

export function isSpeechSynthesisSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    typeof window.speechSynthesis !== "undefined" &&
    typeof SpeechSynthesisUtterance !== "undefined"
  );
}

export function findVoiceForLang(
  voices: SpeechSynthesisVoice[],
  targetLang: string
): SpeechSynthesisVoice | null {
  if (!voices.length) return null;
  const lower = targetLang.toLowerCase();
  const base = lower.split("-")[0];

  const exact = voices.find((v) => v.lang.toLowerCase() === lower);
  if (exact) return exact;

  const prefix = voices.find((v) => v.lang.toLowerCase().startsWith(`${base}-`));
  if (prefix) return prefix;

  const baseOnly = voices.find((v) => v.lang.toLowerCase() === base);
  if (baseOnly) return baseOnly;

  return null;
}

export function stopSpeaking(): void {
  if (isSpeechSynthesisSupported()) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore browser cancel errors
    }
  }
}

export function speakQuestionText(
  text: string,
  speakLang: string,
  callbacks?: {
    onStart?: () => void;
    onEnd?: () => void;
    onError?: () => void;
  }
): SpeakResult {
  if (!isSpeechSynthesisSupported()) {
    return { supported: false, voiceFound: false, missingHindiVoice: false };
  }

  const synth = window.speechSynthesis;
  const voices = synth.getVoices();
  const isHindiTarget = speakLang.toLowerCase().startsWith("hi");
  const matchedVoice = findVoiceForLang(voices, speakLang);

  // If voices list is populated (or explicitly empty on Hindi check) and no Hindi voice exists,
  // fall back to text-only rather than reading Devanagari with an English voice.
  if (isHindiTarget && !matchedVoice) {
    return { supported: true, voiceFound: false, missingHindiVoice: true };
  }

  try {
    synth.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = speakLang;
    utterance.rate = 0.95;
    if (matchedVoice) {
      utterance.voice = matchedVoice;
    }
    if (callbacks?.onStart) utterance.onstart = callbacks.onStart;
    if (callbacks?.onEnd) utterance.onend = callbacks.onEnd;
    if (callbacks?.onError) utterance.onerror = callbacks.onError;
    synth.speak(utterance);
    return { supported: true, voiceFound: Boolean(matchedVoice), missingHindiVoice: false };
  } catch {
    return { supported: false, voiceFound: false, missingHindiVoice: false };
  }
}

export interface AudioFormatChoice {
  mimeType: string;
  extension: string;
}

export function isMediaRecorderSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof navigator !== "undefined" &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof MediaRecorder !== "undefined"
  );
}

export function pickSupportedAudioFormat(): AudioFormatChoice {
  const candidates: AudioFormatChoice[] = [
    { mimeType: "audio/webm;codecs=opus", extension: ".webm" },
    { mimeType: "audio/webm", extension: ".webm" },
    { mimeType: "audio/mp4", extension: ".mp4" },
    { mimeType: "audio/mp4;codecs=mp4a.40.2", extension: ".mp4" },
    { mimeType: "audio/ogg;codecs=opus", extension: ".ogg" },
  ];

  if (typeof MediaRecorder !== "undefined" && typeof MediaRecorder.isTypeSupported === "function") {
    for (const c of candidates) {
      try {
        if (MediaRecorder.isTypeSupported(c.mimeType)) {
          return c;
        }
      } catch {
        // continue checking next format
      }
    }
  }
  return { mimeType: "", extension: ".webm" };
}

export function formatSeconds(totalSec: number): string {
  const clamped = Math.max(0, Math.floor(totalSec));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}
