import { Panel } from "./components";

export function Methodology() {
  return (
    <div className="two-col">
      <Panel title="How a scan works">
        <div className="method-points">
          <p>
            <strong>Start with shopping tasks</strong>Build discovery,
            comparison and purchase checks from the public product and category
            inventory. Keep branded prompts in their own cohort.
          </p>
          <p>
            <strong>Repeat the same questions</strong>Run each question across
            the selected models. Save answer links, supporting excerpts and
            missing coverage per model.
          </p>
          <p>
            <strong>Compare destinations</strong>Import browser evidence from
            Google AI Mode or shopping assistants as its own scan. Capture the
            date, region and signed-in status alongside the answer.
          </p>
        </div>
      </Panel>
      <Panel title="How to read the ranks">
        <div className="method-points">
          <p>
            <strong>Citation share</strong>Deduplicate each URL within one
            answer. A source may credit multiple brands or products. Each brand
            or product is counted once per source. Shares divide by all
            attributions of that kind.
          </p>
          <p>
            <strong>Evidence categories</strong>Count what the citation-local
            text supports. One source can support multiple reasons. Product
            families group variants where the evidence does not name a SKU.
          </p>
          <p>
            <strong>Search overlap</strong>Compare citations to an imported
            organic result list for the same question. The matched-citation
            share describes an association. Repeat the check before linking it
            to a change in content.
          </p>
        </div>
      </Panel>
    </div>
  );
}
