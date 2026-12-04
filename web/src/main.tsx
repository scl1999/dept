import { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowDownRight,
  ArrowRight,
  BarChart3,
  BookOpen,
  CircleHelp,
  Database,
  FileSearch,
  Globe2,
  Layers3,
  Sparkles,
} from "lucide-react";
import type { Cohort, Report, Scan, Snapshot } from "./types";
import { n } from "./components";
import { Coverage } from "./Coverage";
import { Evidence } from "./Evidence";
import { Methodology } from "./Methodology";
import { Overview } from "./Overview";
import "@fontsource/dm-sans/400.css";
import "@fontsource/dm-sans/600.css";
import "@fontsource/dm-sans/700.css";
import "@fontsource/manrope/800.css";
import "./styles.css";

const views = [
  { key: "overview", label: "Overview", icon: BarChart3 },
  { key: "evidence", label: "Evidence", icon: FileSearch },
  { key: "coverage", label: "Coverage", icon: Layers3 },
  { key: "method", label: "Methodology", icon: BookOpen },
] as const;
type View = (typeof views)[number]["key"];
const modeName = {
  demo: "Illustrative data",
  live: "Live API results",
  surface: "Browser observations",
};

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal });
  if (!response.ok)
    throw new Error(`Could not load scan data (${response.status}).`);
  return response.json() as Promise<T>;
}

function initialScan() {
  const requested = new URLSearchParams(window.location.search).get("scan");
  return requested &&
    /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(requested)
    ? requested
    : "demo";
}

function initialView(): View {
  const key = new URLSearchParams(window.location.search).get("view");
  return views.find((item) => item.key === key)?.key ?? "overview";
}

function App() {
  const [view, setView] = useState(initialView);
  const [scanId, setScanId] = useState(initialScan);
  const [scans, setScans] = useState<Scan[]>([]);
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [report, setReport] = useState<Report>();
  const [cohort, setCohort] = useState<Cohort>("unbranded");
  const [category, setCategory] = useState("");
  const [model, setModel] = useState("");
  const [product, setProduct] = useState("");
  const [failure, setFailure] = useState("");
  const [database, setDatabase] = useState("checking");
  const categories = useMemo(
    () => [...new Set(snapshot?.prompts.map((p) => p.category))].sort(),
    [snapshot],
  );
  const prompts =
    snapshot?.prompts.filter(
      (p) =>
        (!category || p.category === category) &&
        (cohort === "all" || p.cohort === cohort),
    ) ?? [];
  const params = new URLSearchParams({ cohort, category, model }).toString();
  const currentView = views.find((item) => item.key === view);

  useEffect(() => {
    const request = new AbortController();
    void get<{ scans: Scan[]; database: string }>("/api/scans", request.signal)
      .then((result) => {
        setScans(result.scans);
        setDatabase(result.database);
      })
      .catch((error: unknown) => {
        if (!request.signal.aborted) setFailure(String(error));
      });
    return () => request.abort();
  }, []);
  useEffect(() => {
    const request = new AbortController();
    void get<Snapshot>(`/api/scans/${scanId}`, request.signal)
      .then(setSnapshot)
      .catch((error: unknown) => {
        if (!request.signal.aborted) setFailure(String(error));
      });
    return () => request.abort();
  }, [scanId]);
  useEffect(() => {
    const request = new AbortController();
    void get<Report>(`/api/scans/${scanId}/report?${params}`, request.signal)
      .then(setReport)
      .catch((error: unknown) => {
        if (!request.signal.aborted) setFailure(String(error));
      });
    return () => request.abort();
  }, [scanId, params]);
  function pickScan(id: string) {
    setSnapshot(undefined);
    setReport(undefined);
    setFailure("");
    setProduct("");
    setCategory("");
    setModel("");
    setCohort("unbranded");
    setScanId(id);
    const url = new URL(window.location.href);
    if (id === "demo") url.searchParams.delete("scan");
    else url.searchParams.set("scan", id);
    window.history.replaceState(null, "", url);
  }
  function pickView(next: View) {
    setView(next);
    const url = new URL(window.location.href);
    if (next === "overview") url.searchParams.delete("view");
    else url.searchParams.set("view", next);
    window.history.replaceState(null, "", url);
  }
  function pickProduct(choice: string) {
    setProduct(choice);
    pickView("evidence");
  }
  function changeFilters() {
    setProduct("");
    setFailure("");
    setReport(undefined);
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="identity">
          <span className="brand-icon">
            <Sparkles size={21} />
          </span>
          <div>
            <strong>Visibility Scan</strong>
            <small>DEPT® take-home</small>
          </div>
        </div>
        <nav aria-label="Scan sections">
          {views.map(({ key, label, icon: Icon }) => (
            <button
              className={view === key ? "selected" : ""}
              key={key}
              onClick={() => pickView(key)}
              aria-current={view === key ? "page" : undefined}
            >
              <Icon size={18} />
              {label}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <Database size={16} />
          <div>
            <strong>Local workspace</strong>
            <span>
              {database === "connected"
                ? "PostgreSQL connected"
                : database === "offline"
                  ? "Walkthrough available offline"
                  : "Checking database"}
            </span>
          </div>
        </div>
      </aside>
      <main>
        <header className="topbar">
          <div className="breadcrumb">
            <span>AI Visibility Scan</span>
            <ArrowRight size={13} />
            <strong>{currentView?.label}</strong>
          </div>
          <div className="scan-picker">
            <label htmlFor="scan">Dataset</label>
            <select
              id="scan"
              value={scanId}
              onChange={(event) => pickScan(event.target.value)}
            >
              {(scans.length
                ? scans
                : [{ id: "demo", label: "Bissell walkthrough" }]
              ).map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
        </header>
        <div className="workspace">
          <section className="hero">
            <div className="hero-content">
              <div className="hero-kicker">
                <Globe2 size={14} /> US FLOOR CARE
              </div>
              <h1>
                {view === "overview"
                  ? "BISSELL visibility"
                  : currentView?.label}
              </h1>
              <p>
                {view === "overview"
                  ? "See which brands, products and sources AI cites when shoppers ask what to buy."
                  : "BISSELL · US floor care"}
              </p>
            </div>
            <div className="hero-art" aria-hidden="true">
              <i></i>
              <i></i>
              <i></i>
              <i></i>
              <span>
                <Sparkles size={43} />
              </span>
            </div>
          </section>
          {snapshot && (
            <div className="dataset-context">
              <span className={`mode ${snapshot.mode}`}>
                <i></i>
                {modeName[snapshot.mode]}
              </span>
              <p>
                {snapshot.mode === "demo"
                  ? "Simulated answers and search lists for the walkthrough."
                  : snapshot.mode === "live"
                    ? `Captured API responses. ${snapshot.catalog_count ? `${n(snapshot.catalog_count)} US catalogue URLs in the inventory.` : "Consumer shopping surfaces have their own dataset."}`
                    : "Observed consumer interfaces, with access limits shown in coverage."}
              </p>
            </div>
          )}
          {view !== "method" && (
            <div className="filters">
              <div className="segmented" aria-label="Question cohort">
                {(["unbranded", "branded", "all"] as const).map((item) => (
                  <button
                    key={item}
                    aria-pressed={cohort === item}
                    onClick={() => {
                      if (cohort !== item) {
                        changeFilters();
                        setCohort(item);
                      }
                    }}
                  >
                    {item === "all"
                      ? "All questions"
                      : `${item[0]?.toUpperCase()}${item.slice(1)}`}
                  </button>
                ))}
              </div>
              <div className="filter-dropdowns">
                <label>
                  Category{" "}
                  <select
                    value={category}
                    onChange={(event) => {
                      changeFilters();
                      setCategory(event.target.value);
                    }}
                  >
                    <option value="">All categories</option>
                    {categories.map((item) => (
                      <option key={item}>{item}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Model{" "}
                  <select
                    value={model}
                    onChange={(event) => {
                      changeFilters();
                      setModel(event.target.value);
                    }}
                  >
                    <option value="">All models</option>
                    {snapshot?.models.map((item) => (
                      <option key={item.key} value={item.key}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </div>
          )}
          {failure && (
            <div className="notice" role="alert">
              <CircleHelp size={18} />
              {failure}
            </div>
          )}
          {!failure && view !== "method" && (!report || !snapshot) && (
            <p className="empty" role="status">
              Loading scan…
            </p>
          )}
          {view === "overview" && report && (
            <Overview
              data={report}
              onProduct={pickProduct}
              onEvidence={() => pickView("evidence")}
              onCoverage={() => pickView("coverage")}
            />
          )}
          {view === "evidence" && report && snapshot && (
            <Evidence
              snapshot={snapshot}
              prompts={prompts}
              modelFilter={model}
              data={report}
              product={product}
              setProduct={setProduct}
            />
          )}
          {view === "coverage" && snapshot && (
            <Coverage
              models={snapshot.models.filter(
                (item) => !model || item.key === model,
              )}
              cells={snapshot.cells.filter((cell) =>
                prompts.some((prompt) => prompt.key === cell.prompt_key),
              )}
              prompts={prompts}
              onOpen={() => pickView("evidence")}
            />
          )}
          {view === "method" && <Methodology />}
          <footer>
            <span>BISSELL visibility study · DEPT® take-home</span>
            <button onClick={() => pickView("method")}>
              Measurement notes <ArrowDownRight size={13} />
            </button>
          </footer>
        </div>
      </main>
    </div>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
createRoot(root).render(<App />);
