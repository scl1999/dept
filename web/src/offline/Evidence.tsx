import { useDeferredValue, useState } from "react";
import {
  ArrowRight,
  ChevronRight,
  ClipboardList,
  Link2,
  MessageSquareText,
} from "lucide-react";
import { AnswerText } from "../AnswerText";
import type { State } from "../types";
import type { Stats } from "./analytics";
import type { Observation, Source } from "./types";
import {
  count,
  date,
  Empty,
  External,
  Link,
  outcome,
  Panel,
  SearchBox,
  shortUrl,
  Status,
} from "./ui";

export function CitationCard({ source }: { source: Source }) {
  const values = source.entities.map((entity) => {
    const name = [entity.brand, entity.product].filter(Boolean).join(" ");
    return entity.reasons.length
      ? `${name} · ${entity.reasons.join(", ")}`
      : name;
  });
  return (
    <article className="citation">
      <div className="small-icon">
        <Link2 size={15} aria-hidden="true" />
      </div>
      <div>
        <External href={source.url}>
          {source.title || shortUrl(source.url)}
        </External>
        <div className="source-meta">
          {shortUrl(source.url)} · {source.source_type} ·{" "}
          {source.inline ? "Linked in answer" : "Provider annotation"}
          {source.matched_search ? " · Search list match" : ""}
        </div>
        {source.excerpt && <blockquote>{source.excerpt}</blockquote>}
        {values.length > 0 && <p>{values.join("; ")}</p>}
      </div>
    </article>
  );
}

function LinkList({ links }: { links: string[] }) {
  return (
    <ol className="url-list">
      {links.map((url, i) => (
        <li key={`${url}/${i}`}>
          <Link href={url}>{url}</Link>
        </li>
      ))}
    </ol>
  );
}

function passLabel(row: Observation) {
  if (row.dataset.card_version >= 3) {
    return row.cell.repeat_no === 2
      ? "Page opening requested"
      : "Standard search";
  }
  return row.cell.repeat_no > 1 ? `Repeat ${row.cell.repeat_no}` : "";
}

function Conversation({
  row,
  openRuns,
}: {
  row: Observation;
  openRuns: () => void;
}) {
  const { cell, model, prompt, dataset } = row;
  const { answer } = cell;
  return (
    <article className="panel transcript">
      <header className="transcript-header">
        <div>
          <p className="eyebrow">
            {model.family} · {dataset.label}
          </p>
          <h2>{model.label}</h2>
          {model.id && <p className="technical">{model.id}</p>}
        </div>
        <Status value={cell.state} />
      </header>
      <section className="prompt-block">
        <h3>
          <ClipboardList size={15} />
          Exact shopper question
        </h3>
        <p>{prompt.text}</p>
        <small>
          {prompt.basis} · {prompt.cohort}
          {passLabel(row) ? ` · ${passLabel(row)}` : ""}
        </small>
        {prompt.evidence.length > 0 && (
          <details>
            <summary>
              {count(prompt.evidence.length)}{" "}
              {prompt.evidence.length === 1
                ? "prompt source"
                : "prompt sources"}
            </summary>
            <LinkList links={prompt.evidence} />
          </details>
        )}
      </section>
      {answer ? (
        <>
          <section className="reply-block">
            <h3>
              <MessageSquareText size={16} />
              Captured answer
            </h3>
            <AnswerText text={answer.text} />
            <p className="source-meta">
              {answer.provenance}
              {answer.observed_at ? ` · ${date(answer.observed_at)}` : ""}
            </p>
            <details className="disclosure">
              <summary>Original answer Markdown</summary>
              <pre>{answer.text}</pre>
            </details>
          </section>
          <section className="reply-block">
            <h3>
              {count(answer.citations.length)} counted{" "}
              {answer.citations.length === 1 ? "citation" : "citations"}
            </h3>
            {answer.citations.length ? (
              answer.citations.map((source) => (
                <CitationCard key={source.canonical} source={source} />
              ))
            ) : (
              <Empty>This answer has no counted citations.</Empty>
            )}
            {answer.retrieved_results.length > 0 && (
              <details className="disclosure">
                <summary>
                  Provider-retrieved links (
                  {count(answer.retrieved_results.length)})
                </summary>
                <LinkList links={answer.retrieved_results} />
              </details>
            )}
            {answer.search_results.length > 0 && (
              <details className="disclosure">
                <summary>
                  Matched search list ({count(answer.search_results.length)})
                </summary>
                <p className="panel-note">
                  {answer.search_basis ||
                    "Comparison results for this question"}
                </p>
                <LinkList links={answer.search_results} />
              </details>
            )}
          </section>
        </>
      ) : (
        <Empty>{cell.error ?? "This pairing has no saved answer."}</Empty>
      )}
      <button className="text-button transcript-audit" onClick={openRuns}>
        View run details <ArrowRight size={14} />
      </button>
    </article>
  );
}

export function Conversations({
  rows,
  chosen,
  pick,
  openRuns,
}: {
  rows: Observation[];
  chosen: string;
  pick: (id: string) => void;
  openRuns: () => void;
}) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<State | "">("");
  const search = useDeferredValue(query.toLowerCase().trim());
  const filtered = rows.filter(
    (row) =>
      (!status || row.cell.state === status) &&
      (!search ||
        `${row.model.label} ${row.prompt.text} ${row.cell.answer?.text ?? ""} ${row.cell.error ?? ""}`
          .toLowerCase()
          .includes(search)),
  );
  const active =
    filtered.find((row) => row.id === chosen) ??
    filtered.find((row) => row.cell.answer?.citations.length) ??
    filtered.find((row) => row.cell.answer) ??
    filtered[0];
  const states = [...new Set(rows.map((row) => row.cell.state))];
  return (
    <div className="conversation-grid">
      <Panel
        title="Question–model pairs"
        subtitle={`${count(filtered.length)} of ${count(rows.length)} results`}
        className="conversation-index"
      >
        <div className="index-filters">
          <SearchBox
            label="Search conversations"
            value={query}
            onChange={setQuery}
          />
          <label className="sr-only" htmlFor="conversation-status">
            Response status
          </label>
          <select
            id="conversation-status"
            value={status}
            onChange={(event) => setStatus(event.target.value as State | "")}
          >
            <option value="">All response statuses</option>
            {states.map((state) => (
              <option key={state} value={state}>
                {outcome[state]}
              </option>
            ))}
          </select>
        </div>
        <div className="conversation-list">
          {filtered.map((row) => (
            <button
              key={row.id}
              aria-current={active?.id === row.id ? "true" : undefined}
              onClick={() => pick(row.id)}
            >
              <span className="conversation-label">
                <strong>{row.model.label}</strong>
                <ChevronRight size={15} aria-hidden="true" />
              </span>
              <span className="conversation-category" title={row.prompt.text}>
                {row.dataset.card_version >= 3
                  ? row.prompt.text
                  : row.prompt.category}
              </span>
              <span className="conversation-status">
                <Status value={row.cell.state} />
                {passLabel(row) && <small>{passLabel(row)}</small>}
                {row.cell.answer && (
                  <small>
                    {count(row.cell.answer.citations.length)} citations
                  </small>
                )}
              </span>
            </button>
          ))}
        </div>
        {!filtered.length && (
          <Empty>No conversations match these filters.</Empty>
        )}
      </Panel>
      {active ? (
        <Conversation key={active.id} row={active} openRuns={openRuns} />
      ) : (
        <Panel title="Captured answer">
          <Empty>
            Choose a question or change the filters to find a response.
          </Empty>
        </Panel>
      )}
    </div>
  );
}

export function Sources({
  stats,
  entity,
  clearEntity,
  openConversation,
}: {
  stats: Stats;
  entity: string;
  clearEntity: () => void;
  openConversation: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [type, setType] = useState("");
  const [visible, setVisible] = useState(28);
  const search = useDeferredValue(query.trim().toLowerCase());
  const filtered = stats.sourceGroups
    .flatMap(([key, group]) => {
      const instances = group.instances.filter(({ source }) => {
        const names = source.entities.flatMap((item) => [
          item.brand,
          [item.brand, item.product].filter(Boolean).join(" "),
        ]);
        return (
          (!type || type === source.source_type) &&
          (!entity || names.includes(entity)) &&
          (!search ||
            `${source.url} ${source.title} ${source.excerpt} ${names.join(" ")}`
              .toLowerCase()
              .includes(search))
        );
      });
      return instances.length
        ? [
            {
              key,
              source: instances[0]?.source ?? group.representative,
              instances,
            },
          ]
        : [];
    })
    .sort((a, b) => b.instances.length - a.instances.length);
  return (
    <Panel
      title="Ranked cited URLs"
      subtitle={`${count(filtered.length)} distinct URLs covering ${count(filtered.reduce((sum, group) => sum + group.instances.length, 0))} counted citations`}
    >
      <div className="table-tools">
        <SearchBox
          label="Search sources or excerpts"
          value={query}
          onChange={(value) => {
            setQuery(value);
            setVisible(28);
          }}
        />
        <label>
          <span className="sr-only">Source type</span>
          <select
            value={type}
            onChange={(event) => {
              setType(event.target.value);
              setVisible(28);
            }}
          >
            <option value="">All source types</option>
            {stats.types.map((item) => (
              <option key={item.key}>{item.label}</option>
            ))}
          </select>
        </label>
        {entity && (
          <button
            className="filter-chip"
            onClick={clearEntity}
            aria-label={`Clear ${entity} filter`}
          >
            {entity} ×
          </button>
        )}
      </div>
      {filtered.slice(0, visible).map(({ key, source, instances }) => (
        <details className="source-group" key={key}>
          <summary>
            <span>
              <strong>{source.title || shortUrl(source.url)}</strong>
              <small>
                {shortUrl(source.url)} · {source.source_type}
              </small>
            </span>
            <b>{count(instances.length)}</b>
          </summary>
          <div className="source-group-body">
            <External href={source.url}>{source.url}</External>
            {instances.map(({ row, source: ref }) => (
              <div key={row.id} className="source-instance">
                <button
                  className="text-button"
                  onClick={() => openConversation(row.id)}
                >
                  {row.model.label} · {row.prompt.category}{" "}
                  <ArrowRight size={14} />
                </button>
                <CitationCard source={ref} />
              </div>
            ))}
          </div>
        </details>
      ))}
      {!filtered.length && <Empty>No sources match these filters.</Empty>}
      {visible < filtered.length && (
        <button
          className="secondary-button more"
          onClick={() => setVisible(visible + 28)}
        >
          Show more sources
        </button>
      )}
    </Panel>
  );
}
