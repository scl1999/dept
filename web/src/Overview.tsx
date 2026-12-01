import {
  Activity,
  ArrowUpRight,
  Check,
  Compass,
  Globe2,
  Link2,
} from "lucide-react";
import type { Report } from "./types";
import { n, pct, Panel, Ranks } from "./components";

export function Overview({
  data,
  onProduct,
  onEvidence,
  onCoverage,
}: {
  data: Report;
  onProduct: (choice: string) => void;
  onEvidence: () => void;
  onCoverage: () => void;
}) {
  const brand = data.brands.find((row) => row.key === "BISSELL");
  const top = data.products.find((row) => row.key.startsWith("BISSELL "));
  const metrics = [
    {
      icon: Activity,
      value: brand ? pct(brand.share) : "—",
      label: "BISSELL citation share",
      detail: "Among brand attributions",
      action: onEvidence,
    },
    {
      icon: Link2,
      value: n(data.eligible_citations),
      label: "Cited sources",
      detail: `${n(data.attributed_citations)} with brand attribution`,
      action: onEvidence,
    },
    {
      icon: Check,
      value: `${n(data.completed)} / ${n(data.expected)}`,
      label: "Matrix coverage",
      detail: "Completed prompt and model pairs",
      action: onCoverage,
    },
    {
      icon: Compass,
      value: top?.label.replace("BISSELL ", "") ?? "—",
      label: "Top cited BISSELL product",
      detail: top
        ? `${pct(top.share)} of product attributions`
        : "Named products only",
      action: top ? () => onProduct(top.label) : onEvidence,
    },
  ];
  return (
    <>
      <div className="metrics">
        {metrics.map(({ icon: Icon, ...metric }) => (
          <button key={metric.label} onClick={metric.action} className="metric">
            <div className="metric-top">
              <Icon size={17} />
              <ArrowUpRight size={15} />
            </div>
            <span
              className={`metric-value ${metric.value.length > 10 ? "long" : ""}`}
            >
              {metric.value}
            </span>
            <strong>{metric.label}</strong>
            <small>{metric.detail}</small>
          </button>
        ))}
      </div>
      <div className="two-col">
        <Panel
          title="Brand citation share"
          description="Share of brand attributions across the selected answers"
        >
          <Ranks rows={data.brands} />
        </Panel>
        <Panel
          title="Product citation share"
          description="Named product families across all brands"
        >
          <Ranks rows={data.products} onPick={onProduct} />
        </Panel>
        <Panel
          title="What gets cited"
          description="Source types across distinct citations"
        >
          <Ranks rows={data.source_types} />
        </Panel>
        <Panel
          title="Search and page signals"
          description="Overlap with a matched search list, plus signals in the cited evidence"
        >
          <div className="overlap">
            <Globe2 size={19} />
            <div>
              <strong>
                {data.serp_observations
                  ? `${n(data.serp_overlap)} of ${n(data.serp_citations)} cited URLs`
                  : "Organic baseline pending"}
              </strong>
              <span>
                {data.serp_observations
                  ? `Appeared in a matched search list across ${n(data.serp_observations)} answers`
                  : "A matched search list is needed to measure overlap."}
              </span>
            </div>
          </div>
          <Ranks rows={data.signals} maxRows={4} />
        </Panel>
      </div>
    </>
  );
}
