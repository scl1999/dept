import type { Dataset } from "./types";
import { count, date } from "./ui";

export const ALL_MEASURED_RUNS = "all-measured-runs";

export const isDirectStudy = (dataset: Dataset) =>
  dataset.label.startsWith("OpenAI direct");

export function datasetLabel(dataset: Dataset) {
  if (dataset.label.includes("three-category"))
    return "Three-category live pilot";
  if (dataset.label.startsWith("Portable carpet cleaners · live model pilot")) {
    return "Portable carpet cleaner pilot";
  }
  return dataset.label;
}

function describeRun(dataset: Dataset) {
  if (isDirectStudy(dataset)) {
    return "GPT-6.2 Sol, GPT-6 Luna and GPT-6.2 Astra each answered 48 unbranded US shopping questions through the OpenAI API. The study repeated 12 questions per model with an explicit request to open a source page. Use Test pass to view the standard search or the page-opening check.";
  }
  if (dataset.label.includes("three-category")) {
    return "One shopping question per category went to a panel of Gemini, GPT, Claude and Meta models through OpenRouter. The questions covered portable carpet cleaners for pet accidents, vacuum mops for dried mud on hard floors and upright carpet cleaners for homes with pets. Six pairings had unavailable models and four requests failed.";
  }
  if (dataset.label.startsWith("Portable carpet cleaners · live model pilot")) {
    return "This first test asked one question through OpenRouter about which portable carpet cleaner to buy for pet accidents on upholstery. It used 12 planned model slots across Gemini, GPT, Claude and Meta. The next pilot reused this question and added two more cleaning jobs.";
  }
  return "This run shows the questions sent to AI models and the answers and sources captured for each question.";
}

const completed = (dataset: Dataset) =>
  dataset.cells.filter((cell) => cell.state === "complete" && cell.answer)
    .length;

export function DatasetExplainer({
  datasets,
  selected,
}: {
  datasets: Dataset[];
  selected?: Dataset;
}) {
  if (!datasets.length) return null;

  const answered = datasets.reduce(
    (total, dataset) => total + completed(dataset),
    0,
  );
  const planned = datasets.reduce(
    (total, dataset) => total + dataset.cells.length,
    0,
  );
  const direct = datasets.find(isDirectStudy);
  const observedOn = selected && date(selected.created_at);

  return (
    <section
      className="dataset-explainer"
      aria-labelledby="dataset-explainer-title"
      aria-live="polite"
    >
      <div className="dataset-explainer-heading">
        <h2 id="dataset-explainer-title">
          {selected ? datasetLabel(selected) : "All measured runs"}
        </h2>
        <span className="dataset-explainer-count">
          <strong>
            {count(answered)} of {count(planned)}
          </strong>{" "}
          answers captured
          {observedOn && observedOn !== "—" && ` · ${observedOn}`}
        </span>
      </div>
      {selected ? (
        <p>{describeRun(selected)}</p>
      ) : (
        <p>
          Combines the direct OpenAI study with the three-category pilot and the
          portable carpet cleaner pilot, both run through OpenRouter.
          {direct &&
            ` The direct study contributes ${count(completed(direct))} of the ${count(answered)} answers, including its page-opening checks, so it has the most influence on the combined rankings.`}
          {" Choose an individual run to see its results on their own."}
        </p>
      )}
    </section>
  );
}
