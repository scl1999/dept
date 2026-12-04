import { useState } from "react";
import { modelIdentity } from "./analytics";
import type { Attempt, Evaluation, Observation } from "./types";
import {
  count,
  date,
  Empty,
  External,
  Panel,
  percent,
  shortUrl,
  Status,
} from "./ui";

const usd = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
  currencyDisplay: "narrowSymbol",
});
const ms = (value: number | null) =>
  value === null ? "—" : `${(value / 1000).toFixed(2)} s`;

interface WebAction {
  id: string;
  type: "search" | "open_page" | "find_in_page";
  status: string;
  queries?: string[];
  query?: string;
  url?: string;
  pattern?: string;
}

function webActions(attempt: Attempt): WebAction[] {
  const actions = attempt.provider_metrics?.web_actions;
  return Array.isArray(actions) ? (actions as WebAction[]) : [];
}

function ToolCoverage({ attempts }: { attempts: Attempt[] }) {
  const groups = new Map<
    string,
    {
      model: string;
      pass: string;
      responses: number;
      searched: number;
      opened: number;
      found: number;
    }
  >();
  for (const attempt of attempts) {
    if (
      attempt.provider !== "OpenAI direct" ||
      attempt.state !== "complete" ||
      !attempt.generation_id
    )
      continue;
    const pass =
      attempt.repeat_no === 2 ? "Page opening requested" : "Standard search";
    const key = `${attempt.requested_model}/${pass}`;
    const group = groups.get(key) ?? {
      model: attempt.requested_model,
      pass,
      responses: 0,
      searched: 0,
      opened: 0,
      found: 0,
    };
    const actions = webActions(attempt).filter(
      (action) => action.status === "completed",
    );
    group.responses += 1;
    group.searched += Number(
      actions.some((action) => action.type === "search"),
    );
    group.opened += Number(
      actions.some((action) => action.type === "open_page"),
    );
    group.found += Number(
      actions.some((action) => action.type === "find_in_page"),
    );
    groups.set(key, group);
  }
  if (!groups.size) return null;
  return (
    <Panel
      title="OpenAI web tool use"
      subtitle="Counts are responses with at least one completed action."
    >
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Model</th>
              <th>Test pass</th>
              <th>Receipts</th>
              <th>Searched</th>
              <th>Opened a page</th>
              <th>Found in page</th>
            </tr>
          </thead>
          <tbody>
            {[...groups].map(([key, row]) => (
              <tr key={key}>
                <th scope="row">{row.model}</th>
                <td>{row.pass}</td>
                <td>{row.responses}</td>
                <td>{row.searched}</td>
                <td>{row.opened}</td>
                <td>{row.found}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function Coverage({
  rows,
  openConversation,
}: {
  rows: Observation[];
  openConversation: (id: string) => void;
}) {
  const prompts = [
    ...new Map(rows.map((row) => [row.prompt.text, row.prompt])).values(),
  ];
  const models = [
    ...new Map(
      rows.map((row) => [modelIdentity(row.model), row.model]),
    ).values(),
  ];
  return (
    <Panel
      title="Question–model coverage"
      subtitle="Select an outcome to open its captured answer or see the recorded limitation."
    >
      {rows.length ? (
        <div className="table-scroll">
          <table className="data-table coverage-table">
            <thead>
              <tr>
                <th scope="col">Model</th>
                {prompts.map((prompt) => (
                  <th scope="col" key={prompt.text} title={prompt.text}>
                    {prompt.category}
                    <small className="table-sub">
                      {prompt.intent} · {prompt.cohort}
                    </small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {models.map((model) => (
                <tr key={modelIdentity(model)}>
                  <th scope="row">
                    {model.label}
                    {model.id && (
                      <small className="table-sub">{model.id}</small>
                    )}
                  </th>
                  {prompts.map((prompt) => (
                    <td key={prompt.text}>
                      <div className="outcome-cell">
                        {rows
                          .filter(
                            (row) =>
                              modelIdentity(row.model) ===
                                modelIdentity(model) &&
                              row.prompt.text === prompt.text,
                          )
                          .map((row) => (
                            <button
                              key={row.id}
                              className="outcome-pill"
                              title={row.dataset.label}
                              onClick={() => openConversation(row.id)}
                            >
                              <Status value={row.cell.state} />
                            </button>
                          ))}
                      </div>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty>No planned pairs match these filters.</Empty>
      )}
    </Panel>
  );
}

function Receipt({
  attempt,
  rows,
  openConversation,
}: {
  attempt: Attempt;
  rows: Observation[];
  openConversation: (id: string) => void;
}) {
  const row = rows.find(
    (record) =>
      record.id ===
      `${attempt.scan_id}/${attempt.prompt_key}/${attempt.model_key}/${attempt.repeat_no}`,
  );
  const info = [
    ["Requested model", attempt.requested_model],
    ["Served model", attempt.served_model],
    ["Provider", attempt.provider],
    [
      "Test pass",
      attempt.provider === "OpenAI direct"
        ? attempt.repeat_no === 2
          ? "Page opening requested"
          : "Standard search"
        : null,
    ],
    ["HTTP status", attempt.http_status],
    ["Finish reason", attempt.finish_reason],
    ["Error", attempt.error],
    ["Input tokens", attempt.input_tokens],
    ["Output tokens", attempt.output_tokens],
    ["Total tokens", attempt.total_tokens],
    ["Reasoning tokens", attempt.reasoning_tokens],
    ["Cost quality", attempt.cost_quality],
    ["Generation ID", attempt.generation_id],
    ["Trace ID", attempt.trace_id],
    ["Dispatched", attempt.sent_at],
    ["Finished", attempt.finished_at],
  ];
  return (
    <details className="source-group receipt">
      <summary>
        <span>
          <strong>{row?.model.label ?? attempt.requested_model}</strong>
          <small>
            {attempt.role === "helper"
              ? `Attribution helper · ${attempt.requested_model}`
              : (row?.prompt.category ?? "Subject")}{" "}
            · Attempt {attempt.attempt_no}
          </small>
        </span>
        <span>
          {attempt.state} · {ms(attempt.duration_ms)} ·{" "}
          {attempt.cost_usd === null
            ? "Cost missing"
            : usd.format(Number(attempt.cost_usd))}
        </span>
      </summary>
      <div className="source-group-body">
        {row && (
          <button
            className="text-button"
            onClick={() => openConversation(row.id)}
          >
            Open conversation
          </button>
        )}
        <dl className="receipt-data">
          {info
            .filter(([, value]) => value !== null)
            .map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
        </dl>
        {webActions(attempt).length > 0 && (
          <details className="disclosure">
            <summary>
              Web tool actions ({count(webActions(attempt).length)})
            </summary>
            <ul className="annotation-list">
              {webActions(attempt).map((action) => (
                <li key={action.id}>
                  <strong>{action.type.replaceAll("_", " ")}</strong> ·{" "}
                  {action.status}
                  {(action.queries?.length || action.query) && (
                    <p>{action.queries?.join(" · ") || action.query}</p>
                  )}
                  {action.url && (
                    <External href={action.url}>
                      {shortUrl(action.url)}
                    </External>
                  )}
                  {action.pattern && <p>{action.pattern}</p>}
                </li>
              ))}
            </ul>
          </details>
        )}
        {attempt.provider_metrics && (
          <details className="disclosure">
            <summary>Provider usage metadata</summary>
            <pre>{JSON.stringify(attempt.provider_metrics, null, 2)}</pre>
          </details>
        )}
        {attempt.annotations.length > 0 && (
          <details className="disclosure">
            <summary>
              Provider annotations ({count(attempt.annotations.length)})
            </summary>
            <ul className="annotation-list">
              {attempt.annotations.map((annotation, index) => (
                <li key={`${annotation.url}/${index}`}>
                  <External href={annotation.url}>
                    {annotation.title || shortUrl(annotation.url)}
                  </External>
                  {annotation.content && (
                    <blockquote>{annotation.content}</blockquote>
                  )}
                  <small>
                    {annotation.uncited
                      ? "Marked retrieved by provider"
                      : "Provider source annotation"}
                    {annotation.end_index
                      ? ` · Position ${annotation.start_index ?? 0}–${annotation.end_index}`
                      : " · No text position supplied"}
                  </small>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </details>
  );
}

export function Audit({
  rows,
  attempts,
  evals,
  openConversation,
}: {
  rows: Observation[];
  attempts: Attempt[];
  evals: Evaluation[];
  openConversation: (id: string) => void;
}) {
  const [visible, setVisible] = useState(16);
  const costs = attempts.filter((attempt) => !attempt.duplicate_cost);
  const confirmed = costs.filter(
    (attempt) =>
      attempt.cost_usd !== null && attempt.cost_quality !== "estimated",
  );
  const spend = confirmed.reduce(
    (sum, attempt) => sum + Number(attempt.cost_usd),
    0,
  );
  const missing = costs.filter((attempt) => attempt.cost_usd === null).length;
  const estimated = costs.filter(
    (attempt) => attempt.cost_quality === "estimated",
  );
  const estimatedSpend = estimated.reduce(
    (sum, attempt) => sum + Number(attempt.cost_usd),
    0,
  );
  const latencies = attempts
    .flatMap((attempt) =>
      attempt.duration_ms === null ? [] : [attempt.duration_ms],
    )
    .sort((a, b) => a - b);
  const percentile = (p: number) => {
    if (!latencies.length) return null;
    const i = (latencies.length - 1) * p;
    const lower = latencies[Math.floor(i)] ?? 0;
    return lower + ((latencies[Math.ceil(i)] ?? lower) - lower) * (i % 1);
  };
  return (
    <div className="stacked">
      <ToolCoverage attempts={attempts} />
      <Coverage rows={rows} openConversation={openConversation} />
      <Panel
        title="API run ledger"
        subtitle="Dispatched calls include subject models and citation-attribution helpers."
      >
        {attempts.length ? (
          <>
            <div className="audit-metrics">
              <div>
                <span>Dispatched attempts</span>
                <strong>{count(attempts.length)}</strong>
              </div>
              <div>
                <span>
                  {estimated.length && !spend
                    ? "Estimated cost USD"
                    : "Confirmed cost USD"}
                </span>
                <strong>
                  {estimated.length && !spend
                    ? usd.format(estimatedSpend)
                    : confirmed.length
                      ? usd.format(spend)
                      : "—"}
                </strong>
                {estimated.length > 0 && spend > 0 && (
                  <small>Estimated {usd.format(estimatedSpend)}</small>
                )}
                <small>{count(missing)} with missing cost</small>
              </div>
              <div>
                <span>Median request time</span>
                <strong>{ms(percentile(0.5))}</strong>
                <small>
                  P95 {ms(percentile(0.95))} · {count(latencies.length)}{" "}
                  attempts
                </small>
              </div>
            </div>
            {attempts.slice(0, visible).map((attempt) => (
              <Receipt
                key={`${attempt.trace_id}/${attempt.role}/${attempt.sent_at}/${attempt.attempt_no}`}
                attempt={attempt}
                rows={rows}
                openConversation={openConversation}
              />
            ))}
            {visible < attempts.length && (
              <button
                className="secondary-button more"
                onClick={() => setVisible(visible + 16)}
              >
                Show more attempts
              </button>
            )}
          </>
        ) : (
          <Empty>There are no API attempts for this selection.</Empty>
        )}
      </Panel>
      {evals.length > 0 && (
        <Panel
          title="Evaluation results"
          subtitle="Local hermetic checks for the citation-attribution rules"
        >
          {evals.map((item) => (
            <details className="source-group" key={item.id}>
              <summary>
                <span>
                  <strong>
                    {item.suite_key} · v{item.version}
                  </strong>
                  <small>
                    {date(item.finished_at)} · {item.mode}
                  </small>
                </span>
                <span>
                  {item.passed_count} / {item.planned_count} passed
                  {item.accuracy_pct
                    ? ` · ${percent(Number(item.accuracy_pct))}`
                    : ""}
                </span>
              </summary>
              <div className="source-group-body">
                <p className="source-meta">
                  Gate {item.gate_result ?? "pending"} · {item.failed_count}{" "}
                  failed · {item.error_count} errors · {item.skipped_count}{" "}
                  skipped
                </p>
                {item.trials.map((trial) => (
                  <details className="disclosure" key={trial.case_key}>
                    <summary>
                      {trial.case_key} · {trial.outcome}
                    </summary>
                    <pre>
                      {JSON.stringify(
                        {
                          input: trial.input,
                          expected: trial.expected,
                          actual: trial.actual,
                          scores: trial.scores,
                        },
                        null,
                        2,
                      )}
                    </pre>
                  </details>
                ))}
              </div>
            </details>
          ))}
        </Panel>
      )}
    </div>
  );
}
