import { useState } from "react";
import {
  ArrowRight,
  CircleCheck,
  Fingerprint,
  Globe2,
  Link2,
} from "lucide-react";
import type { Ranking } from "../types";
import type { Stats } from "./analytics";
import { Bars, count, Empty, Panel, percent } from "./ui";

const sourceColors = [
  "#ff4901",
  "#121212",
  "#a59d94",
  "#c9c1b7",
  "#e9e4dd",
  "#5b5650",
  "#c65b32",
  "#746d63",
  "#dd9e82",
  "#40392f",
];

function SourceMix({ rows, total }: { rows: Ranking[]; total: number }) {
  if (!total) return <Empty>No qualifying citations in this selection.</Empty>;
  let offset = 0;
  const segments = rows.map((item, i) => {
    const start = offset;
    offset += (100 * item.count) / total;
    return `${sourceColors[i % sourceColors.length]} ${start}% ${Math.min(offset, 100)}%`;
  });
  return (
    <div className="source-mix">
      <div
        className="donut"
        style={{
          background: `conic-gradient(${segments.length === 1 ? `${sourceColors[0]} 0%, ${sourceColors[0]} 100%` : segments.join(",")})`,
        }}
        aria-hidden="true"
      >
        <div>
          <strong>{count(total)}</strong>
          <span>citations</span>
        </div>
      </div>
      <ul className="mix-legend">
        {rows.map((item, i) => (
          <li key={item.key}>
            <span
              className="legend-dot"
              style={{ background: sourceColors[i % sourceColors.length] }}
              aria-hidden="true"
            />
            <span>{item.label}</span>
            <strong>{percent(item.share)}</strong>
            <small>{count(item.count)}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Summary({
  stats,
  openConversations,
  openRankings,
  openSources,
  openRuns,
}: {
  stats: Stats;
  openConversations: () => void;
  openRankings: (kind: "brands" | "products", key?: string) => void;
  openSources: () => void;
  openRuns: () => void;
}) {
  const bissell = stats.brands.find((row) => row.key === "BISSELL");
  const metrics = [
    {
      icon: Fingerprint,
      title: "BISSELL brand citation share",
      value: bissell ? percent(bissell.share) : "—",
      meta: `${count(bissell?.count ?? 0)} of ${count(stats.brands.reduce((total, row) => total + row.count, 0))} brand credits`,
      onClick: () => openRankings("brands", "BISSELL"),
    },
    {
      icon: Link2,
      title: "Counted citations",
      value: count(stats.citations),
      meta: `${count(stats.attributed)} with a named entity`,
      onClick: openSources,
    },
    {
      icon: CircleCheck,
      title: "Completed answers",
      value: `${count(stats.completed)} / ${count(stats.planned)}`,
      meta: "Completed / planned model–question pairs",
      onClick: openConversations,
    },
    {
      icon: Globe2,
      title: "Search list matches",
      value: stats.searchDenominator
        ? `${count(stats.searchOverlap)} / ${count(stats.searchDenominator)}`
        : "—",
      meta: stats.searchDenominator
        ? `${count(stats.searchedAnswers)} answers with a comparison list`
        : "No comparison list in this selection",
      onClick: openSources,
    },
  ];
  return (
    <>
      <section className="metrics" aria-label="Summary measures">
        {metrics.map(({ icon: Icon, ...metric }) => (
          <button
            className="metric"
            key={metric.title}
            onClick={metric.onClick}
          >
            <span className="metric-label">
              <Icon size={15} aria-hidden="true" />
              {metric.title}
            </span>
            <strong>{metric.value}</strong>
            <small>{metric.meta}</small>
          </button>
        ))}
      </section>
      <div className="overview-grid">
        <Panel
          title="Brand citation share"
          subtitle="Percentage of all brand credits in the selected answers"
          action={
            <button
              className="text-button"
              onClick={() => openRankings("brands")}
            >
              All brands <ArrowRight size={14} />
            </button>
          }
        >
          <Bars
            rows={stats.brands}
            limit={7}
            onPick={(row) => openRankings("brands", row.key)}
          />
        </Panel>
        <Panel
          title="Citation source mix"
          subtitle="Counted citations by source type"
          action={
            <button className="text-button" onClick={openSources}>
              Explore sources <ArrowRight size={14} />
            </button>
          }
        >
          <SourceMix rows={stats.types} total={stats.citations} />
        </Panel>
        <Panel
          title="Product citation share"
          subtitle="Percentage of all named product family credits"
          action={
            <button
              className="text-button"
              onClick={() => openRankings("products")}
            >
              All products <ArrowRight size={14} />
            </button>
          }
        >
          <Bars
            rows={stats.products}
            limit={6}
            onPick={(row) => openRankings("products", row.key)}
          />
        </Panel>
        <Panel
          title="Model coverage"
          subtitle="Each planned question and model pairing has an outcome"
          action={
            <button className="text-button" onClick={openRuns}>
              Coverage matrix <ArrowRight size={14} />
            </button>
          }
        >
          <div className="coverage-counts">
            {[...stats.states]
              .sort(([, a], [, b]) => b - a)
              .map(([key, value]) => (
                <div key={key} className={key}>
                  <i aria-hidden="true" />
                  <span>{key.charAt(0).toUpperCase() + key.slice(1)}</span>
                  <strong>{count(value)}</strong>
                </div>
              ))}
          </div>
          <p className="panel-note">
            The source share can credit more than one brand or product per cited
            URL. Coverage includes unavailable slots.
          </p>
        </Panel>
      </div>
    </>
  );
}

export function Rankings({
  stats,
  kind,
  selected,
  chooseKind,
  chooseItem,
  findSources,
}: {
  stats: Stats;
  kind: "brands" | "products";
  selected: string;
  chooseKind: (kind: "brands" | "products") => void;
  chooseItem: (key: string) => void;
  findSources: (key: string) => void;
}) {
  const rows = stats[kind];
  const picked = rows.find((item) => item.key === selected) ?? rows[0];
  const categories = picked ? (stats.reasons.get(picked.key) ?? []) : [];
  const sources = picked ? (stats.productTypes.get(picked.key) ?? []) : [];
  const [showSignals, setShowSignals] = useState(true);
  return (
    <>
      <div className="ranking-grid">
        <Panel
          title={kind === "brands" ? "Brand ranking" : "Product ranking"}
          subtitle={`Percentages divide by ${count(rows.reduce((n, item) => n + item.count, 0))} ${kind === "brands" ? "brand" : "product"} credits in this selection.`}
          action={
            <div className="segmented" aria-label="Ranking type">
              <button
                aria-pressed={kind === "brands"}
                onClick={() => chooseKind("brands")}
              >
                Brands
              </button>
              <button
                aria-pressed={kind === "products"}
                onClick={() => chooseKind("products")}
              >
                Products
              </button>
            </div>
          }
        >
          <Bars rows={rows} onPick={(item) => chooseItem(item.key)} />
        </Panel>
        <div className="stacked">
          {picked && (
            <Panel
              title={picked.label}
              action={
                <button
                  className="text-button"
                  onClick={() => findSources(picked.key)}
                >
                  View evidence <ArrowRight size={14} />
                </button>
              }
            >
              <div className="rank-focus">
                <strong>{percent(picked.share)}</strong>
                <span>{count(picked.count)} citation credits</span>
              </div>
              {kind === "products" && (
                <>
                  <h3 className="subheading">What its sources support</h3>
                  <Bars rows={categories} />
                  <h3 className="subheading">Source types for this product</h3>
                  <Bars rows={sources} />
                  <p className="panel-note">
                    A source can support several evidence categories for the
                    same product.
                  </p>
                </>
              )}
            </Panel>
          )}
          <Panel
            title={showSignals ? "Page evidence signals" : "Source types"}
            subtitle="Percentage of counted citations in this selection"
            action={
              <button
                className="text-button"
                onClick={() => setShowSignals(!showSignals)}
              >
                {showSignals ? "Source types" : "Page signals"}
              </button>
            }
          >
            <Bars rows={showSignals ? stats.signals : stats.types} />
          </Panel>
        </div>
      </div>
    </>
  );
}
