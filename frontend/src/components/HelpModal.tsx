import { useEffect } from "react";
import { TRANSLATIONS } from "../i18n";
import type { ScreeningLanguage } from "../types";
import { HelplineList } from "./HelplineList";

interface HelpModalProps {
  open: boolean;
  onClose: () => void;
  language: ScreeningLanguage;
}

export function HelpModal({ open, onClose, language }: HelpModalProps) {
  const t = TRANSLATIONS[language];

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="help-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-card">
        <div className="modal-header">
          <h2 id="help-modal-title">{t.helpModalTitle}</h2>
          <button
            type="button"
            className="btn-ghost"
            onClick={onClose}
            aria-label={t.helpModalCloseAria}
          >
            {t.helpModalClose}
          </button>
        </div>
        <p className="modal-intro">{t.helpModalIntro}</p>
        <HelplineList language={language} />
        <p className="modal-hindi">{t.helpModalBackupNote}</p>
      </div>
    </div>
  );
}
