import { useEffect } from "react";
import { HelplineList } from "./HelplineList";

interface HelpModalProps {
  open: boolean;
  onClose: () => void;
}

export function HelpModal({ open, onClose }: HelpModalProps) {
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
          <h2 id="help-modal-title">Free, Confidential Support in India</h2>
          <button
            type="button"
            className="btn-ghost"
            onClick={onClose}
            aria-label="Close helpline information"
          >
            Close
          </button>
        </div>
        <p className="modal-intro">
          If you are feeling overwhelmed, unsafe, or having thoughts of self-harm, please speak with
          a trusted person, a qualified professional, or call one of these verified helplines:
        </p>
        <HelplineList />
        <p className="modal-hindi">
          हिंदी सहायता: यदि आप कठिन समय से गुज़र रहे हैं, तो कृपया निःशुल्क और गोपनीय सहायता के लिए{" "}
          <strong>Tele-MANAS (14416 / 1800-891-4416)</strong> पर कॉल करें।
        </p>
      </div>
    </div>
  );
}
