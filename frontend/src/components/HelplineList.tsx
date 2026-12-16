import type { Helpline } from "../types";
import { DEFAULT_HELPLINES } from "../helplines";

interface HelplineListProps {
  helplines?: Helpline[] | null;
  compact?: boolean;
}

export function HelplineList({ helplines, compact = false }: HelplineListProps) {
  const items = helplines && helplines.length > 0 ? helplines : DEFAULT_HELPLINES;

  return (
    <ul className={`helpline-list ${compact ? "helpline-list--compact" : ""}`}>
      {items.map((h) => (
        <li key={h.name} className="helpline-item">
          <div className="helpline-info">
            <strong className="helpline-name">{h.name}</strong>
            <span className="helpline-hours">{h.hours}</span>
          </div>
          <div className="helpline-actions">
            <a className="helpline-call-btn" href={`tel:${h.tel}`}>
              Call {h.tel}
            </a>
            {h.alt_tel && (
              <a className="helpline-call-btn helpline-call-btn--secondary" href={`tel:${h.alt_tel}`}>
                Call 1800-891-4416
              </a>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
