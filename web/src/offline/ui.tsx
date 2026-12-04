import type { ReactNode } from "react";
import { ArrowUpRight, Search } from "lucide-react";
import type { Ranking, State } from "../types";

const integer = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const share = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1 });
const london = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "Europe/London",
});
export const count = (value: number) => integer.format(value);
export const percent = (value: number) => `${share.format(value)}%`;
export const date = (value: string | null) =>
  value ? london.format(new Date(value)) : "—";
export const shortUrl = (value: string) => {
  try {
    return new URL(value).hostname.replace(/^www\./, "");
  } catch {
    return value;
  }
};
export const outcome: Record<State, string> = {
  pending: "Pending",
  running: "Running",
  complete: "Complete",
  failed: "Failed",
  unavailable: "Unavailable",
  interrupted: "Interrupted",
};

export function Link({
  href,
  children,
}: {
  href: string;
  children: ReactNode;
}) {
  try {
    const url = new URL(href);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password
    )
      return <span>{children}</span>;
  } catch {
    return <span>{children}</span>;
  }
  return (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  );
}

export function External({
  href,
  children,
}: {
  href: string;
  children: ReactNode;
}) {
  return (
    <Link href={href}>
      <span className="external">
        {children}
        <ArrowUpRight size={13} aria-hidden="true" />
      </span>
    </Link>
  );
}

export function Status({ value }: { value: State }) {
  return (
    <span className={`status ${value}`}>
      <i />
      {outcome[value]}
    </span>
  );
}

export function Panel({
  title,
  subtitle,
  action,
  children,
  className = "",
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-header">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function SearchBox({
  value,
  onChange,
  label,
}: {
  value: string;
  onChange: (value: string) => void;
  label: string;
}) {
  return (
    <label className="searchbox">
      <Search size={17} aria-hidden="true" />
      <input
        type="search"
        aria-label={label}
        placeholder={label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>;
}

export function Bars({
  rows,
  limit,
  onPick,
}: {
  rows: Ranking[];
  limit?: number;
  onPick?: (row: Ranking) => void;
}) {
  const top = rows.length ? (rows[0]?.share ?? 0) : 0;
  const ceiling = Math.min(100, Math.max(25, Math.ceil(top / 25) * 25));
  if (!rows.length)
    return <Empty>No citation credits in this selection.</Empty>;
  return (
    <div className="bars" aria-label="Ranked citation share percentages">
      <div className="bar-scale" aria-hidden="true">
        <span>0%</span>
        <span>{percent(ceiling / 2)}</span>
        <span>{percent(ceiling)}</span>
      </div>
      <ol>
        {rows.slice(0, limit).map((row) => (
          <li
            key={row.key}
            className={row.label.startsWith("BISSELL") ? "bissell" : undefined}
          >
            <div className="bar-label">
              {onPick ? (
                <button className="link-button" onClick={() => onPick(row)}>
                  {row.label}
                </button>
              ) : (
                <span>{row.label}</span>
              )}
              <span className="bar-count">
                {count(row.count)} {row.count === 1 ? "credit" : "credits"}
              </span>
            </div>
            <div className="bar-track" aria-hidden="true">
              <span style={{ width: `${(100 * row.share) / ceiling}%` }} />
            </div>
            <strong className="bar-value">{percent(row.share)}</strong>
          </li>
        ))}
      </ol>
    </div>
  );
}
