import { useDeferredValue, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { Archive } from "./types";
import { count, Empty, External, Panel, SearchBox } from "./ui";

const pageSize = 30;
const statusLabel = {
  sitemap: "Sitemap only",
  fetched: "Fetched",
  blocked: "Access denied",
  error: "Fetch error",
} as const;

export function Catalogue({
  pages,
  prompts,
}: {
  pages: Archive["catalog"];
  prompts: Archive["candidate_prompts"];
}) {
  const [mode, setMode] = useState<"pages" | "prompts">("pages");
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [index, setIndex] = useState(0);
  const search = useDeferredValue(query.trim().toLowerCase());
  const changeMode = (value: "pages" | "prompts") => {
    setMode(value);
    setKind("");
    setStatus("");
    setQuery("");
    setIndex(0);
  };
  const filteredPages =
    mode === "pages"
      ? pages.filter(
          (page) =>
            (!kind || kind === page.kind) &&
            (!status || status === page.status) &&
            (!search ||
              `${page.title} ${page.url} ${page.sku ?? ""}`
                .toLowerCase()
                .includes(search)),
        )
      : [];
  const filteredPrompts =
    mode === "prompts"
      ? prompts.filter(
          (prompt) =>
            (!kind || kind === prompt.cohort) &&
            (!search ||
              `${prompt.text} ${prompt.category} ${prompt.intent}`
                .toLowerCase()
                .includes(search)),
        )
      : [];
  const resultCount = filteredPages.length + filteredPrompts.length;
  const page = Math.min(
    index,
    Math.max(0, Math.ceil(resultCount / pageSize) - 1),
  );
  const first = page * pageSize;
  const last = Math.min(first + pageSize, resultCount);

  return (
    <Panel
      title={
        mode === "pages" ? "BISSELL URL inventory" : "Generated prompt bank"
      }
      subtitle={
        mode === "pages"
          ? `${count(pages.length)} captured US catalogue URLs across product, category and content pages`
          : `${count(prompts.length)} candidate questions generated from the saved inventory. Executed questions appear in Conversations.`
      }
      action={
        <div className="segmented" aria-label="Catalogue view">
          <button
            aria-pressed={mode === "pages"}
            onClick={() => changeMode("pages")}
          >
            URLs
          </button>
          <button
            aria-pressed={mode === "prompts"}
            onClick={() => changeMode("prompts")}
          >
            Candidate prompts
          </button>
        </div>
      }
    >
      <div className="table-tools">
        <SearchBox
          label={
            mode === "pages"
              ? "Find a page, URL or SKU"
              : "Search candidate prompts"
          }
          value={query}
          onChange={(value) => {
            setQuery(value);
            setIndex(0);
          }}
        />
        <label>
          <span className="sr-only">
            {mode === "pages" ? "Page type" : "Prompt cohort"}
          </span>
          <select
            value={kind}
            onChange={(event) => {
              setKind(event.target.value);
              setIndex(0);
            }}
          >
            {mode === "pages" ? (
              <>
                <option value="">All page types</option>
                <option value="product">Product</option>
                <option value="category">Category</option>
                <option value="content">Content</option>
              </>
            ) : (
              <>
                <option value="">All cohorts</option>
                <option value="branded">Branded</option>
                <option value="unbranded">Unbranded</option>
              </>
            )}
          </select>
        </label>
        {mode === "pages" && (
          <label>
            <span className="sr-only">Fetch status</span>
            <select
              value={status}
              onChange={(event) => {
                setStatus(event.target.value);
                setIndex(0);
              }}
            >
              <option value="">All fetch statuses</option>
              {Object.entries(statusLabel).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {!resultCount ? (
        <Empty>No records match these filters.</Empty>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            {mode === "pages" ? (
              <>
                <thead>
                  <tr>
                    <th scope="col">Page and URL</th>
                    <th scope="col">Type</th>
                    <th scope="col">SKU</th>
                    <th scope="col">Fetch status</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPages.slice(first, last).map((entry) => (
                    <tr key={entry.url}>
                      <td>
                        <External href={entry.url}>{entry.title}</External>
                        <small className="table-sub">{entry.url}</small>
                        {entry.summary && (
                          <small className="table-sub">{entry.summary}</small>
                        )}
                      </td>
                      <td className="capitalize">{entry.kind}</td>
                      <td>{entry.sku || "—"}</td>
                      <td>
                        <span className={`page-status ${entry.status}`}>
                          {statusLabel[entry.status]}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </>
            ) : (
              <>
                <thead>
                  <tr>
                    <th scope="col">Candidate question</th>
                    <th scope="col">Category</th>
                    <th scope="col">Cohort</th>
                    <th scope="col">Evidence</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPrompts.slice(first, last).map((prompt) => (
                    <tr key={prompt.key}>
                      <td>
                        <strong>{prompt.text}</strong>
                        <small className="table-sub">
                          {prompt.intent} · {prompt.basis}
                        </small>
                      </td>
                      <td>{prompt.category}</td>
                      <td className="capitalize">{prompt.cohort}</td>
                      <td>
                        {prompt.evidence.length > 0 ? (
                          <details>
                            <summary>
                              {count(prompt.evidence.length)}{" "}
                              {prompt.evidence.length === 1 ? "URL" : "URLs"}
                            </summary>
                            <ul className="url-list">
                              {prompt.evidence.map((url) => (
                                <li key={url}>
                                  <External href={url}>{url}</External>
                                </li>
                              ))}
                            </ul>
                          </details>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </>
            )}
          </table>
        </div>
      )}
      <div className="pagination">
        <span>
          {resultCount
            ? `${count(first + 1)}–${count(last)} of ${count(resultCount)}`
            : "0 records"}
        </span>
        <div>
          <button
            className="secondary-button"
            disabled={page === 0}
            onClick={() => setIndex(page - 1)}
          >
            <ChevronLeft size={16} />
            Previous
          </button>
          <button
            className="secondary-button"
            disabled={last >= resultCount}
            onClick={() => setIndex(page + 1)}
          >
            Next
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
    </Panel>
  );
}
