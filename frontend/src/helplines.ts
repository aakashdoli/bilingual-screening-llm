import type { Helpline } from "./types";

/**
 * Verified Indian mental health & emergency helplines (matches app/safety.py).
 * Stored client-side too so helplines remain visible even if the backend server is unreachable.
 */
export const DEFAULT_HELPLINES: Helpline[] = [
  {
    name: "Tele-MANAS (Government of India, MoHFW)",
    number: "14416 / 1800-891-4416",
    tel: "14416",
    alt_tel: "18008914416",
    hours: "24x7, free & confidential (Hindi, English & regional languages)",
    source: "https://telemanas.mohfw.gov.in",
  },
  {
    name: "Vandrevala Foundation",
    number: "+91 9999 666 555",
    tel: "+919999666555",
    hours: "24x7, free & confidential (Call / WhatsApp)",
    source: "https://vandrevalafoundation.com",
  },
  {
    name: "iCALL (Tata Institute of Social Sciences)",
    number: "+91 9152987821",
    tel: "+919152987821",
    hours: "Mon-Sat, hours may vary",
    source: "https://icallhelpline.org",
  },
  {
    name: "Emergency Services (India ERSS)",
    number: "112",
    tel: "112",
    hours: "24x7 nationwide emergency response",
    source: "https://112.gov.in",
  },
];

export const DEFAULT_DISCLAIMER =
  "Research demo only — NOT a clinical diagnosis tool. This prototype cannot diagnose any medical or mental health condition. Please consult a qualified professional for clinical advice.";

export const DEFAULT_SAFE_MESSAGE =
  "I'm really glad you shared this, and you don't have to carry it alone. " +
  "This screening demo has stopped here because it is not equipped to handle a crisis. " +
  "Please reach out to a mental health professional, a trusted person near you, or call a free, confidential helpline right now.";
