import { useState } from "react";
import { ArrowRight } from "lucide-react";
import type { Cell, Model, Prompt, State } from "./types";
import { Panel } from "./components";

const statusName: Record<State, string> = {
  complete: "Complete",
  pending: "Pending",
  running: "Running",
  failed: "Failed",
  unavailable: "Unavailable",
  interrupted: "Interrupted",
};

export function Coverage({
  models,
  cells,
  prompts,
  onOpen,
}: {
  models: Model[];
  cells: Cell[];
  prompts: Prompt[];
  onOpen: () => void;
}) {
  const [chosen, setChosen] = useState("");
  const selected = prompts.find((prompt) => prompt.key === chosen);
  return (
    <Panel
      title="Prompt × model coverage"
      description="Every planned observation has an outcome. Select a question to examine its model cells."
    >
      <div className="coverage-controls">
        <label htmlFor="coverage-prompt">Question</label>
        <select
          id="coverage-prompt"
          value={selected?.key ?? ""}
          onChange={(event) => setChosen(event.target.value)}
        >
          <option value="">All selected questions</option>
          {prompts.map((prompt) => (
            <option value={prompt.key} key={prompt.key}>
              {prompt.text}
            </option>
          ))}
        </select>
      </div>
      <div className="coverage-grid">
        {models.map((model) => {
          const matching = cells.filter(
            (cell) =>
              cell.model_key === model.key &&
              (!selected || cell.prompt_key === selected.key),
          );
          const statuses = [...new Set(matching.map((cell) => cell.state))];
          const error = matching.find((cell) => cell.error)?.error;
          return (
            <div className="coverage-row" key={model.key}>
              <div>
                <strong>{model.label}</strong>
                <small>{model.id ?? model.family}</small>
              </div>
              <div>
                <span>
                  {model.search === "none"
                    ? "Browser or unavailable"
                    : `${model.search} search · ${model.fetch} fetch`}
                </span>
                <small>{error ?? ""}</small>
              </div>
              <div className="status-list">
                {statuses.map((state) => (
                  <span className={`status ${state}`} key={state}>
                    {statusName[state]}{" "}
                    {matching.filter((cell) => cell.state === state).length}
                  </span>
                ))}
              </div>
            </div>
          );
        })}
      </div>
      <button className="text-button" onClick={onOpen}>
        Inspect individual answers <ArrowRight size={15} />
      </button>
    </Panel>
  );
}
