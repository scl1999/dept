import { useState } from "react";
import { ArrowUpRight, ExternalLink, Link2, Search } from "lucide-react";
import type { Cell, Prompt, Report, Snapshot } from "./types";
import { Panel, Ranks } from "./components";
import { AnswerText } from "./AnswerText";

const cellKey = (cell: Cell) =>
  `${cell.prompt_key}/${cell.model_key}/${cell.repeat_no}`;
export function Evidence({
  snapshot,
  prompts,
  modelFilter,
  data,
  product,
  setProduct,
}: {
  snapshot: Snapshot;
  prompts: Prompt[];
  modelFilter: string;
  data: Report;
  product: string;
  setProduct: (choice: string) => void;
}) {
  const [pickedPrompt, setPickedPrompt] = useState("");
  const [pickedCell, setPickedCell] = useState("");
  const supportsProduct = (cell: Cell) =>
    cell.answer?.citations.some((ref) =>
      ref.entities.some(
        (entity) => `${entity.brand} ${entity.product}` === product,
      ),
    );
  const evidenceCells = snapshot.cells.filter(
    (c) => !modelFilter || modelFilter === c.model_key,
  );
  const productCell = product
    ? evidenceCells.find(
        (c) =>
          prompts.some((p) => p.key === c.prompt_key) && supportsProduct(c),
      )
    : undefined;
  const prompt =
    prompts.find((p) => p.key === pickedPrompt) ??
    prompts.find((p) => p.key === productCell?.prompt_key) ??
    prompts[0];
  const choices = evidenceCells.filter((c) => c.prompt_key === prompt?.key);
  const cell =
    choices.find((c) => cellKey(c) === pickedCell) ??
    (product ? choices.find(supportsProduct) : undefined) ??
    choices.find((c) => c.state === "complete" && c.answer?.citations.length) ??
    choices.find((c) => c.state === "complete") ??
    choices[0];
  const refs =
    cell?.answer?.citations.filter(
      (ref) =>
        !product ||
        ref.entities.some(
          (entity) => `${entity.brand} ${entity.product}` === product,
        ),
    ) ?? [];
  const overviewProduct = product || data.products[0]?.key || "";
  const modelLabels = new Map(
    snapshot.models.map((model) => [model.key, model.label]),
  );
  const selection = data.products.some((item) => item.key === product)
    ? product
    : "";
  return (
    <>
      <Panel
        title="Answer and source evidence"
        description="Inspect the exact question, available response and captured sources"
      >
        <div className="evidence-controls">
          <label>
            Question{" "}
            <select
              value={prompt?.key ?? ""}
              onChange={(event) => {
                setPickedPrompt(event.target.value);
                setPickedCell("");
              }}
            >
              {prompts.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.text}
                </option>
              ))}
            </select>
          </label>
          <label>
            Model or surface{" "}
            <select
              value={cell ? cellKey(cell) : ""}
              onChange={(event) => setPickedCell(event.target.value)}
            >
              {choices.map((c) => (
                <option key={cellKey(c)} value={cellKey(c)}>
                  {modelLabels.get(c.model_key)} · {c.state}
                  {c.repeat_no > 1 ? ` · repeat ${c.repeat_no}` : ""}
                </option>
              ))}
            </select>
          </label>
        </div>
        {prompt && (
          <div className="question">
            <Search size={16} />
            <div>
              <strong>{prompt.text}</strong>
              <p>
                {prompt.basis}
                {prompt.evidence[0] && (
                  <>
                    {" "}
                    <a
                      href={prompt.evidence[0]}
                      target="_blank"
                      rel="noreferrer"
                    >
                      View input source <ExternalLink size={12} />
                    </a>
                  </>
                )}
              </p>
            </div>
          </div>
        )}
        {cell?.answer ? (
          <>
            <details className="answer" key={cellKey(cell)} open>
              <summary>Captured answer</summary>
              <AnswerText text={cell.answer.text} />
              <small>
                {cell.answer.provenance}
                {cell.answer.observed_at
                  ? ` · ${new Date(cell.answer.observed_at).toLocaleString("en-GB")}`
                  : ""}
              </small>
            </details>
            {cell.answer.search_results.length > 0 && (
              <details className="answer">
                <summary>Matched search list</summary>
                <p>{cell.answer.search_basis || "Captured search baseline"}</p>
                <ol>
                  {cell.answer.search_results.map((url) => (
                    <li key={url}>
                      <a href={url} target="_blank" rel="noreferrer">
                        {new URL(url).hostname}
                      </a>
                    </li>
                  ))}
                </ol>
              </details>
            )}
            {refs.length > 0 && (
              <div className="answer-source-heading">
                <h3>Citation evidence</h3>
                <p>
                  Sources here include provider citations supplied without an
                  inline position.
                </p>
              </div>
            )}
            <ul className="sources">
              {refs.map((ref, index) => (
                <li key={`${ref.url}/${index}`}>
                  <div className="source-icon">
                    <Link2 size={16} />
                  </div>
                  <div>
                    <a href={ref.url} target="_blank" rel="noreferrer">
                      {ref.title || new URL(ref.url).hostname}
                      <ArrowUpRight size={14} />
                    </a>
                    <p>
                      {ref.excerpt ||
                        "The surface supplied a link without a supporting excerpt."}
                    </p>
                    <small>
                      {ref.source_type} · {ref.attribution} attribution
                      {ref.entities.length
                        ? ` · ${ref.entities.map((entity) => [entity.brand, entity.product].filter(Boolean).join(" ")).join(", ")}`
                        : ""}
                    </small>
                  </div>
                </li>
              ))}
            </ul>
            {!refs.length && (
              <p className="empty">
                No captured citations match this selection.
              </p>
            )}
          </>
        ) : (
          <p className="empty">
            {cell?.error ??
              (cell
                ? "This cell has no captured answer yet."
                : "No answer matches these filters.")}
          </p>
        )}
      </Panel>
      <div className="two-col evidence-rankings">
        <Panel
          title="What sources support"
          description="Observed supporting evidence for a named product"
          extra={
            <>
              <label className="sr-only" htmlFor="product">
                Product
              </label>
              <select
                id="product"
                value={selection}
                onChange={(event) => {
                  setPickedPrompt("");
                  setPickedCell("");
                  setProduct(event.target.value);
                }}
              >
                <option value="">Top ranked product</option>
                {data.products.map((p) => (
                  <option key={p.key}>{p.key}</option>
                ))}
              </select>
            </>
          }
        >
          {overviewProduct && <p className="feature-name">{overviewProduct}</p>}
          <Ranks rows={data.reasons[overviewProduct] ?? []} />
        </Panel>
        <Panel
          title="Where the citations appear"
          description="Source types for the selected product"
        >
          <Ranks rows={data.product_sources[overviewProduct] ?? []} />
        </Panel>
      </div>
    </>
  );
}
