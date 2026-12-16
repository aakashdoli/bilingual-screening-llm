import type { Helpline, ScreeningLanguage } from "../types";
import { DEFAULT_HELPLINES } from "../helplines";
import { TRANSLATIONS, localizeHelpline } from "../i18n";

interface HelplineListProps {
  helplines?: Helpline[] | null;
  compact?: boolean;
  language?: ScreeningLanguage;
}

export function HelplineList({
  helplines,
  compact = false,
  language = "english",
}: HelplineListProps) {
  const items = helplines && helplines.length > 0 ? helplines : DEFAULT_HELPLINES;
  const t = TRANSLATIONS[language];

  return (
    <ul className={`helpline-list ${compact ? "helpline-list--compact" : ""}`}>
      {items.map((h) => {
        const loc = localizeHelpline(h, language);
        return (
          <li key={h.name} className="helpline-item">
            <div className="helpline-info">
              <strong className="helpline-name">{loc.name}</strong>
              <span className="helpline-hours">{loc.hours}</span>
            </div>
            <div className="helpline-actions">
              <a className="helpline-call-btn" href={`tel:${h.tel}`}>
                {t.callPrefix} {h.tel}
              </a>
              {h.alt_tel && (
                <a
                  className="helpline-call-btn helpline-call-btn--secondary"
                  href={`tel:${h.alt_tel}`}
                >
                  {t.callPrefix} 1800-891-4416
                </a>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
