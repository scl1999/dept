import { useState } from "react";
import type { ReactNode } from "react";
import { ArrowUpRight } from "lucide-react";
import type { Ranking } from "./types";

const formatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
export const n = (value: number) => formatter.format(value);
export const pct = (value: number) => `${n(value)}%`;

export function Panel({
  title,
  description,
  children,
  extra,
}: {
  title: string;
  description?: string;
  children: ReactNode;
  extra?: ReactNode;
}) {
  return (
    <section className="panel">
      <header className="panel-head">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
        {extra}
      </header>
      {children}
    </section>
  );
}

export function Ranks({
  rows,
  onPick,
  maxRows = 6,
}: {
  rows: Ranking[];
  onPick?: (label: string) => void;
  maxRows?: number;
}) {
  const [expanded, setExpanded] = useState(false);
  if (!rows.length)
    return <p className="empty">No eligible evidence for these filters.</p>;
  return (
    <div className="ranks">
      {rows.slice(0, expanded ? rows.length : maxRows).map((row, i) => (
        <div className="rank" key={row.key}>
          <span className="rank-index">{String(i + 1).padStart(2, "0")}</span>
          <div className="rank-body">
            {onPick ? (
              <button className="rank-link" onClick={() => onPick(row.label)}>
                {row.label}
                <ArrowUpRight size={13} />
              </button>
            ) : (
              <strong>{row.label}</strong>
            )}
            <div className="track" aria-hidden="true">
              <div
                className={row.label.startsWith("BISSELL") ? "featured" : ""}
                style={{ width: `${row.share}%` }}
              />
            </div>
          </div>
          <span className="rank-value" title={`${n(row.count)} observations`}>
            {pct(row.share)}
          </span>
        </div>
      ))}
      {rows.length > maxRows && (
        <button className="text-button" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show fewer" : `Show all ${rows.length}`}
        </button>
      )}
    </div>
  );
}
