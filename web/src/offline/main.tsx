import { useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import deptLogo from "../../../assets/logo-dept.svg?inline";
import bissellLogo from "../../../assets/Bissell_logo.svg.webp?inline";
import {
  Activity,
  ArrowRight,
  BarChart3,
  BookOpen,
  Database,
  FileText,
  Layers3,
  Link2,
  MessageSquareText,
} from "lucide-react";
import { modelIdentity, observations, tally } from "./analytics";
import { Audit } from "./Audit";
import { Catalogue } from "./Catalogue";
import {
  ALL_MEASURED_RUNS,
  DatasetExplainer,
  datasetLabel,
  isDirectStudy,
} from "./DatasetExplainer";
import { Conversations, Sources } from "./Evidence";
import { Rankings, Summary } from "./Summary";
import type { Archive } from "./types";
import { count } from "./ui";
import "./offline.css";

const navigation = [
  {
    key: "overview",
    label: "Overview",
    icon: BarChart3,
    title: "AI visibility scan",
    desc: "See which brands, products and sources AI cites in response to US floor-care shopping questions.",
  },
  {
    key: "conversations",
    label: "Conversations",
    icon: MessageSquareText,
    title: "AI conversations",
    desc: "Browse the exact shopper questions and model answers with clickable inline citations.",
  },
  {
    key: "rankings",
    label: "Rankings",
    icon: Layers3,
    title: "Citation rankings",
    desc: "Compare which brands and product families earn citations and what the cited evidence supports.",
  },
  {
    key: "sources",
    label: "Source library",
    icon: Link2,
    title: "Source library",
    desc: "Search counted URLs, inspect excerpts and open the conversations that cited them.",
  },
  {
    key: "catalogue",
    label: "Catalogue",
    icon: Database,
    title: "Catalogue & prompt bank",
    desc: "Browse the BISSELL site inventory and the question bank built from it. Conversations shows which questions were actually sent to models.",
  },
  {
    key: "runs",
    label: "Run details",
    icon: Activity,
    title: "Run details",
    desc: "See which requests completed or failed, what web searches and page opens were recorded, and how much the tests cost.",
  },
] as const;
type View = (typeof navigation)[number]["key"];

function readArchive(): Archive {
  const data = document.getElementById("visibility-data")?.textContent;
  if (!data) throw new Error("Visibility archive data is missing");
  return JSON.parse(data) as Archive;
}

function App({ archive }: { archive: Archive }) {
  const liveDatasets = useMemo(
    () => archive.datasets.filter((dataset) => dataset.mode === "live"),
    [archive.datasets],
  );
  const [view, setView] = useState<View>("overview");
  const [scope, setScope] = useState(
    liveDatasets.length ? ALL_MEASURED_RUNS : "",
  );
  const [question, setQuestion] = useState("");
  const [model, setModel] = useState("");
  const [cohort, setCohort] = useState("");
  const [pass, setPass] = useState("");
  const [chosen, setChosen] = useState("");
  const [sourceEntity, setSourceEntity] = useState("");
  const [rankingKind, setRankingKind] = useState<"brands" | "products">(
    "brands",
  );
  const [rankingKey, setRankingKey] = useState("");
  const active = navigation.find((item) => item.key === view) ?? navigation[0];
  const selectedDataset = liveDatasets.find((dataset) => dataset.id === scope);
  const datasets = useMemo(
    () => (selectedDataset ? [selectedDataset] : liveDatasets),
    [selectedDataset, liveDatasets],
  );
  const allRows = useMemo(() => observations(datasets), [datasets]);
  const models = useMemo(
    () =>
      [
        ...new Map(
          allRows.map((row) => [modelIdentity(row.model), row]),
        ).values(),
      ].sort((a, b) => a.model.label.localeCompare(b.model.label)),
    [allRows],
  );
  const prompts = useMemo(
    () => datasets.flatMap((dataset) => dataset.prompts),
    [datasets],
  );
  const questions = useMemo(
    () => [
      ...new Set(
        prompts
          .filter((prompt) => !cohort || prompt.cohort === cohort)
          .map((prompt) => prompt.text),
      ),
    ],
    [prompts, cohort],
  );
  const rows = useMemo(
    () =>
      allRows.filter(
        ({ cell, prompt, model: rowModel }) =>
          (!question || question === prompt.text) &&
          (!model || model === modelIdentity(rowModel)) &&
          (!cohort || cohort === prompt.cohort) &&
          (!pass || cell.repeat_no === Number(pass)),
      ),
    [allRows, question, model, cohort, pass],
  );
  const stats = useMemo(() => tally(rows), [rows]);
  const rowIds = useMemo(() => new Set(rows.map((row) => row.id)), [rows]);
  const attempts = useMemo(
    () =>
      archive.attempts.filter((receipt) =>
        rowIds.has(
          `${receipt.scan_id}/${receipt.prompt_key}/${receipt.model_key}/${receipt.repeat_no}`,
        ),
      ),
    [archive.attempts, rowIds],
  );
  const liveAnswers = useMemo(
    () =>
      liveDatasets.reduce(
        (sum, item) => sum + item.cells.filter((cell) => cell.answer).length,
        0,
      ),
    [liveDatasets],
  );
  const hasCohorts = prompts.some((prompt) => prompt.cohort === "branded");
  const directStudy = selectedDataset && isDirectStudy(selectedDataset);

  function navigate(next: View) {
    setView(next);
    window.scrollTo(0, 0);
  }
  function chooseScope(value: string) {
    setScope(value);
    setQuestion("");
    setModel("");
    setCohort("");
    setPass("");
    setChosen("");
    setSourceEntity("");
    setRankingKey("");
  }
  function openConversation(id: string) {
    setChosen(id);
    navigate("conversations");
  }
  function openRankings(kind: "brands" | "products", key = "") {
    setRankingKind(kind);
    setRankingKey(key);
    navigate("rankings");
  }
  function openSources(entity = "") {
    setSourceEntity(entity);
    navigate("sources");
  }

  return (
    <div className="shell">
      <a className="skip" href="#main-content">
        Skip to dashboard
      </a>
      <aside className="sidebar">
        <div className="brand">
          <img className="brand-dept" src={deptLogo} alt="DEPT" />
          <span className="brand-divider" aria-hidden="true" />
          <img className="brand-bissell" src={bissellLogo} alt="BISSELL" />
        </div>
        <nav aria-label="Dashboard sections">
          {navigation.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              onClick={() => navigate(key)}
              aria-current={key === view ? "page" : undefined}
            >
              <Icon size={18} aria-hidden="true" />
              {label}
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <FileText size={16} aria-hidden="true" />
          <div>
            <strong>Offline study archive</strong>
            <span>{count(liveAnswers)} live answers embedded</span>
          </div>
        </div>
      </aside>
      <main id="main-content">
        <header className="toolbar">
          <div className="crumb">
            <span>US floor care</span>
            <span aria-hidden="true">/</span>
            <strong>{active.label}</strong>
          </div>
          <span className="offline">
            <i />
            Offline copy
          </span>
        </header>
        <div className="workspace">
          <section
            className={`intro ${view === "overview" ? "intro-overview" : ""}`}
          >
            <div>
              {view === "overview" && (
                <p className="eyebrow">BISSELL · US floor care</p>
              )}
              <h1>
                {view === "overview" ? (
                  <>
                    AI visibility <span className="headline-accent">scan</span>
                  </>
                ) : (
                  active.title
                )}
              </h1>
              <p>{active.desc}</p>
            </div>
            {view === "overview" && (
              <button
                className="primary-button"
                onClick={() => navigate("conversations")}
              >
                Browse conversations <ArrowRight size={16} />
              </button>
            )}
          </section>
          {view !== "catalogue" && (
            <div className="filter-region">
              <div className="filters" aria-label="Dataset filters">
                <label className="dataset-picker">
                  Dataset
                  <select
                    value={scope}
                    disabled={!liveDatasets.length}
                    onChange={(event) => chooseScope(event.target.value)}
                  >
                    {liveDatasets.length ? (
                      <option value={ALL_MEASURED_RUNS}>
                        All measured runs
                      </option>
                    ) : (
                      <option value="">No live datasets</option>
                    )}
                    {liveDatasets.map((item) => (
                      <option value={item.id} key={item.id}>
                        {datasetLabel(item)}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Question
                  <select
                    value={question}
                    onChange={(event) => setQuestion(event.target.value)}
                  >
                    <option value="">All questions</option>
                    {questions.map((text) => (
                      <option key={text} value={text}>
                        {text}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Model
                  <select
                    value={model}
                    onChange={(event) => setModel(event.target.value)}
                  >
                    <option value="">All models</option>
                    {models.map(({ model: item, dataset }) => (
                      <option
                        key={modelIdentity(item)}
                        value={modelIdentity(item)}
                      >
                        {item.label}
                        {models.some(
                          (other) =>
                            other.model !== item &&
                            other.model.label === item.label,
                        ) &&
                          ` · ${isDirectStudy(dataset) ? "direct OpenAI" : "OpenRouter"}`}
                      </option>
                    ))}
                  </select>
                </label>
                {directStudy && (
                  <label>
                    Test pass
                    <select
                      value={pass}
                      onChange={(event) => setPass(event.target.value)}
                    >
                      <option value="">Both passes</option>
                      <option value="1">Standard search</option>
                      <option value="2">Page opening requested</option>
                    </select>
                  </label>
                )}
                {hasCohorts && (
                  <label>
                    Cohort
                    <select
                      value={cohort}
                      onChange={(event) => {
                        setCohort(event.target.value);
                        setQuestion("");
                      }}
                    >
                      <option value="">All cohorts</option>
                      <option value="unbranded">Unbranded</option>
                      <option value="branded">Branded</option>
                    </select>
                  </label>
                )}
              </div>
              <DatasetExplainer
                datasets={datasets}
                selected={selectedDataset}
              />
            </div>
          )}
          {view === "overview" && (
            <Summary
              stats={stats}
              openConversations={() => navigate("conversations")}
              openRankings={openRankings}
              openSources={() => openSources()}
              openRuns={() => navigate("runs")}
            />
          )}
          {view === "conversations" && (
            <Conversations
              key={scope}
              rows={rows}
              chosen={chosen}
              pick={setChosen}
              openRuns={() => navigate("runs")}
            />
          )}
          {view === "rankings" && (
            <Rankings
              stats={stats}
              kind={rankingKind}
              selected={rankingKey}
              chooseKind={(kind) => {
                setRankingKind(kind);
                setRankingKey("");
              }}
              chooseItem={setRankingKey}
              findSources={openSources}
            />
          )}
          {view === "sources" && (
            <Sources
              key={`${scope}/${sourceEntity}`}
              stats={stats}
              entity={sourceEntity}
              clearEntity={() => setSourceEntity("")}
              openConversation={openConversation}
            />
          )}
          {view === "catalogue" && (
            <Catalogue
              pages={archive.catalog}
              prompts={archive.candidate_prompts}
            />
          )}
          {view === "runs" && (
            <Audit
              key={scope}
              rows={rows}
              attempts={attempts}
              evals={archive.evals}
              openConversation={openConversation}
            />
          )}
          <footer className="archive-footer">
            <span>BISSELL AI Visibility Scan</span>
            <details>
              <summary>
                <BookOpen size={15} /> Measurement notes
              </summary>
              <div>
                <p>
                  Brand and product shares use unique answer, canonical URL and
                  entity credits. One source can support several entities.
                  Source mix uses distinct URLs counted once per answer.
                </p>
                <p>
                  Search matches use a captured research list for the same
                  question.
                </p>
                <p>
                  Original reply links stay in the answer. Provider annotations
                  without a usable text position are listed with the citation
                  evidence.
                </p>
              </div>
            </details>
          </footer>
        </div>
      </main>
    </div>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing archive root");
createRoot(root).render(<App archive={readArchive()} />);
