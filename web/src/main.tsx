import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, BarChart3, BookOpen,
  Check, CircleHelp, Compass, Database, ExternalLink, FileSearch, Globe2,
  Layers3, Link2, Search, Sparkles,
} from 'lucide-react';
import type { Cell, Cohort, Model, Prompt, Ranking, Report, Scan, Snapshot, State } from './types';
import './styles.css';

const views = [
  { key: 'overview', label: 'Overview', icon: BarChart3 },
  { key: 'evidence', label: 'Evidence', icon: FileSearch },
  { key: 'coverage', label: 'Coverage', icon: Layers3 },
  { key: 'method', label: 'Methodology', icon: BookOpen },
] as const;
type View = (typeof views)[number]['key'];
const formatter = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const n = (value: number) => formatter.format(value);
const pct = (value: number) => `${n(value)}%`;
const cellKey = (cell: Cell) => `${cell.prompt_key}/${cell.model_key}/${cell.repeat_no}`;
const modeName = { demo: 'Illustrative data', live: 'Live API results', surface: 'Browser observations' };

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal });
  if (!response.ok) throw new Error(`Could not load scan data (${response.status}).`);
  return response.json() as Promise<T>;
}

function Panel({ title, description, children, extra }: {
  title: string; description?: string; children: ReactNode; extra?: ReactNode;
}) {
  return <section className="panel">
    <header className="panel-head"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{extra}</header>
    {children}
  </section>;
}

function Ranks({ rows, onPick, maxRows = 6 }: {
  rows: Ranking[]; onPick?: (label: string) => void; maxRows?: number;
}) {
  if (!rows.length) return <p className="empty">No eligible evidence for these filters.</p>;
  return <div className="ranks">{rows.slice(0, maxRows).map((row, i) => <div className="rank" key={row.key}>
    <span className="rank-index">{String(i + 1).padStart(2, '0')}</span>
    <div className="rank-body">
      {onPick ? <button className="rank-link" onClick={() => onPick(row.label)}>{row.label}<ArrowUpRight size={13} /></button> : <strong>{row.label}</strong>}
      <div className="track" aria-hidden="true"><div className={row.label.startsWith('BISSELL') ? 'featured' : ''} style={{width: `${row.share}%`}} /></div>
    </div>
    <span className="rank-value" title={`${n(row.count)} observations`}>{pct(row.share)}</span>
  </div>)}</div>;
}

function Overview({ data, onProduct, onEvidence, onCoverage }: {
  data: Report; onProduct: (choice: string) => void; onEvidence: () => void; onCoverage: () => void;
}) {
  const brand = data.brands.find(row => row.key === 'BISSELL');
  const top = data.products.find(row => row.key.startsWith('BISSELL '));
  const metrics = [
    { icon: Activity, value: brand ? pct(brand.share) : '—', label: 'BISSELL citation share', detail: 'Among brand attributions', action: onEvidence },
    { icon: Link2, value: n(data.eligible_citations), label: 'Cited sources', detail: `${n(data.attributed_citations)} with brand attribution`, action: onEvidence },
    { icon: Check, value: `${n(data.completed)} / ${n(data.expected)}`, label: 'Matrix coverage', detail: 'Completed prompt and model pairs', action: onCoverage },
    { icon: Compass, value: top?.label.replace('BISSELL ', '') ?? '—', label: 'Top cited BISSELL product', detail: top ? `${pct(top.share)} of product attributions` : 'Named products only', action: top ? () => onProduct(top.label) : onEvidence },
  ];
  return <>
    <div className="metrics">{metrics.map(({ icon: Icon, ...metric }) => <button key={metric.label} onClick={metric.action} className="metric">
      <div className="metric-top"><Icon size={17} /><ArrowUpRight size={15} /></div>
      <span className={`metric-value ${metric.value.length > 10 ? 'long' : ''}`}>{metric.value}</span>
      <strong>{metric.label}</strong><small>{metric.detail}</small>
    </button>)}</div>
    <div className="two-col">
      <Panel title="Brand citation share" description="Share of brand attributions across the selected answers"><Ranks rows={data.brands} /></Panel>
      <Panel title="Product citation share" description="Named product families across all brands"><Ranks rows={data.products} onPick={onProduct} /></Panel>
      <Panel title="What gets cited" description="Source types across distinct citations"><Ranks rows={data.source_types} /></Panel>
      <Panel title="Search and page signals" description="Overlap with a matched search list, plus signals in the cited evidence">
        <div className="overlap"><Globe2 size={19} /><div><strong>{data.serp_observations ? `${n(data.serp_overlap)} of ${n(data.serp_citations)} cited URLs` : 'Organic baseline pending'}</strong>
          <span>{data.serp_observations ? `Appeared in a matched search list across ${n(data.serp_observations)} answers` : 'A matched search list is needed to measure overlap.'}</span></div></div>
        <Ranks rows={data.signals} maxRows={4} />
      </Panel>
    </div>
  </>;
}

function Evidence({ snapshot, prompts, modelFilter, data, product, setProduct }: {
  snapshot: Snapshot; prompts: Prompt[]; modelFilter: string; data: Report; product: string;
  setProduct: (choice: string) => void;
}) {
  const [pickedPrompt, setPickedPrompt] = useState('');
  const [pickedCell, setPickedCell] = useState('');
  const prompt = prompts.find(p => p.key === pickedPrompt) ?? prompts[0];
  const choices = snapshot.cells.filter(c => c.prompt_key === prompt?.key && (!modelFilter || modelFilter === c.model_key));
  const cell = choices.find(c => cellKey(c) === pickedCell) ?? choices.find(c => c.state === 'complete') ?? choices[0];
  const refs = cell?.answer?.citations.filter(ref => !product || ref.entities.some(entity => `${entity.brand} ${entity.product}` === product)) ?? [];
  const overviewProduct = product || data.products[0]?.key || '';
  const modelLabels = new Map(snapshot.models.map(model => [model.key, model.label]));
  const selection = data.products.some(item => item.key === product) ? product : '';
  return <>
    <div className="two-col">
      <Panel title="What sources support" description="Observed supporting evidence for a named product" extra={<>
        <label className="sr-only" htmlFor="product">Product</label>
        <select id="product" value={selection} onChange={(event) => setProduct(event.target.value)}>
          <option value="">Top ranked product</option>{data.products.map(p => <option key={p.key}>{p.key}</option>)}
        </select></>}>
        {overviewProduct && <p className="feature-name">{overviewProduct}</p>}
        <Ranks rows={data.reasons[overviewProduct] ?? []} />
      </Panel>
      <Panel title="Where the citations appear" description="Source types for the selected product"><Ranks rows={data.product_sources[overviewProduct] ?? []} /></Panel>
    </div>
    <Panel title="Answer and source evidence" description="Inspect the exact question, available response and captured sources">
      <div className="evidence-controls">
        <label>Question <select value={prompt?.key ?? ''} onChange={(event) => { setPickedPrompt(event.target.value); setPickedCell(''); }}>
          {prompts.map(item => <option key={item.key} value={item.key}>{item.text}</option>)}
        </select></label>
        <label>Model or surface <select value={cell ? cellKey(cell) : ''} onChange={(event) => setPickedCell(event.target.value)}>
          {choices.map(c => <option key={cellKey(c)} value={cellKey(c)}>{modelLabels.get(c.model_key)} · {c.state}{c.repeat_no > 1 ? ` · repeat ${c.repeat_no}` : ''}</option>)}
        </select></label>
      </div>
      {prompt && <div className="question"><Search size={16} /><div><strong>{prompt.text}</strong><p>{prompt.basis}{prompt.evidence[0] && <> <a href={prompt.evidence[0]} target="_blank" rel="noreferrer">View input source <ExternalLink size={12}/></a></>}</p></div></div>}
      {cell?.answer ? <>
        <details className="answer"><summary>Read captured answer</summary><p>{cell.answer.text}</p><small>{cell.answer.provenance}{cell.answer.observed_at ? ` · ${new Date(cell.answer.observed_at).toLocaleString('en-GB')}` : ''}</small></details>
        <ul className="sources">{refs.map((ref, index) => <li key={`${ref.url}/${index}`}>
          <div className="source-icon"><Link2 size={16} /></div>
          <div><a href={ref.url} target="_blank" rel="noreferrer">{ref.title || new URL(ref.url).hostname}<ArrowUpRight size={14} /></a>
          <p>{ref.excerpt || 'The surface supplied a link without a supporting excerpt.'}</p>
          <small>{ref.source_type} · {ref.attribution} attribution{ref.entities.length ? ` · ${ref.entities.map(entity => [entity.brand, entity.product].filter(Boolean).join(' ')).join(', ')}` : ''}</small></div>
        </li>)}</ul>
        {!refs.length && <p className="empty">No captured citations match this selection.</p>}
      </> : <p className="empty">{cell?.error ?? (cell ? 'This cell has no captured answer yet.' : 'No answer matches these filters.')}</p>}
    </Panel>
  </>;
}

const statusName: Record<State, string> = {
  complete: 'Complete', pending: 'Pending', running: 'Running', failed: 'Failed', unavailable: 'Unavailable', interrupted: 'Interrupted',
};

function Coverage({ models, cells, prompts, onOpen }: {
  models: Model[]; cells: Cell[]; prompts: Prompt[]; onOpen: () => void;
}) {
  const [chosen, setChosen] = useState('');
  const selected = prompts.find(prompt => prompt.key === chosen);
  return <Panel title="Prompt × model coverage" description="Every planned observation has an outcome. Select a question to examine its model cells.">
    <div className="coverage-controls"><label htmlFor="coverage-prompt">Question</label>
      <select id="coverage-prompt" value={selected?.key ?? ''} onChange={(event) => setChosen(event.target.value)}>
        <option value="">All selected questions</option>{prompts.map(prompt => <option value={prompt.key} key={prompt.key}>{prompt.text}</option>)}
      </select></div>
    <div className="coverage-grid">{models.map(model => {
      const matching = cells.filter(cell => cell.model_key === model.key && (!selected || cell.prompt_key === selected.key));
      const statuses = [...new Set(matching.map(cell => cell.state))];
      const error = matching.find(cell => cell.error)?.error;
      return <div className="coverage-row" key={model.key}>
        <div><strong>{model.label}</strong><small>{model.id ?? model.family}</small></div>
        <div><span>{model.search === 'none' ? 'Browser or unavailable' : `${model.search} search · ${model.fetch} fetch`}</span><small>{error ?? ''}</small></div>
        <div className="status-list">{statuses.map(state => <span className={`status ${state}`} key={state}>{statusName[state]} {matching.filter(cell => cell.state === state).length}</span>)}</div>
      </div>;
    })}</div>
    <button className="text-button" onClick={onOpen}>Inspect individual answers <ArrowRight size={15} /></button>
  </Panel>;
}

function Methodology() {
  return <div className="two-col"><Panel title="How a scan works"><div className="method-points">
    <p><strong>Start with shopping tasks</strong>Build discovery, comparison and purchase checks from the public product and category inventory. Keep branded prompts in their own cohort.</p>
    <p><strong>Repeat the same questions</strong>Run each question across the selected models. Save answer links, supporting excerpts and missing coverage per model.</p>
    <p><strong>Compare destinations</strong>Import browser evidence from Google AI Mode or shopping assistants as its own scan. Capture the date, region and signed-in status alongside the answer.</p>
  </div></Panel><Panel title="How to read the ranks"><div className="method-points">
    <p><strong>Citation share</strong>Deduplicate each URL within one answer. A source may credit multiple brands or products. Each brand or product is counted once per source. Shares divide by all attributions of that kind.</p>
    <p><strong>Evidence categories</strong>Count what the citation-local text supports. One source can support multiple reasons. Product families group variants where the evidence does not name a SKU.</p>
    <p><strong>Search overlap</strong>Compare citations to an imported organic result list for the same question. The matched-citation share describes an association. Repeat the check before linking it to a change in content.</p>
  </div></Panel></div>;
}

function App() {
  const [view, setView] = useState<View>('overview');
  const [scanId, setScanId] = useState('demo');
  const [scans, setScans] = useState<Scan[]>([]);
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [report, setReport] = useState<Report>();
  const [cohort, setCohort] = useState<Cohort>('unbranded');
  const [category, setCategory] = useState('');
  const [model, setModel] = useState('');
  const [product, setProduct] = useState('');
  const [failure, setFailure] = useState('');
  const [database, setDatabase] = useState('checking');
  const categories = useMemo(() => [...new Set(snapshot?.prompts.map(p => p.category))].sort(), [snapshot]);
  const prompts = snapshot?.prompts.filter(p => (!category || p.category === category) && (cohort === 'all' || p.cohort === cohort)) ?? [];
  const params = new URLSearchParams({ cohort, category, model }).toString();
  const currentView = views.find(item => item.key === view);

  useEffect(() => {
    const request = new AbortController();
    void get<{ scans: Scan[]; database: string }>('/api/scans', request.signal).then(result => {
      setScans(result.scans); setDatabase(result.database);
    }).catch((error: unknown) => { if (!request.signal.aborted) setFailure(String(error)); });
    return () => request.abort();
  }, []);
  useEffect(() => {
    const request = new AbortController();
    void get<Snapshot>(`/api/scans/${scanId}`, request.signal).then(setSnapshot)
      .catch((error: unknown) => { if (!request.signal.aborted) setFailure(String(error)); });
    return () => request.abort();
  }, [scanId]);
  useEffect(() => {
    const request = new AbortController();
    void get<Report>(`/api/scans/${scanId}/report?${params}`, request.signal).then(setReport)
      .catch((error: unknown) => { if (!request.signal.aborted) setFailure(String(error)); });
    return () => request.abort();
  }, [scanId, params]);
  function pickScan(id: string) {
    setSnapshot(undefined); setReport(undefined); setFailure(''); setProduct('');
    setCategory(''); setModel(''); setCohort('unbranded'); setScanId(id);
  }
  function pickProduct(choice: string) { setProduct(choice); setView('evidence'); }
  function changeFilters() { setProduct(''); setFailure(''); setReport(undefined); }

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="identity"><span className="brand-icon"><Sparkles size={21}/></span><div><strong>Visibility Scan</strong><small>DEPT® take-home</small></div></div>
      <nav aria-label="Scan sections">{views.map(({ key, label, icon: Icon }) => <button className={view === key ? 'selected' : ''} key={key} onClick={() => setView(key)} aria-current={view === key ? 'page' : undefined}><Icon size={18}/>{label}</button>)}</nav>
      <div className="sidebar-foot"><Database size={16}/><div><strong>Local workspace</strong><span>{database === 'connected' ? 'PostgreSQL connected' : database === 'offline' ? 'Walkthrough available offline' : 'Checking database'}</span></div></div>
    </aside>
    <main>
      <header className="topbar"><div className="breadcrumb"><span>AI Visibility Scan</span><ArrowRight size={13}/><strong>{currentView?.label}</strong></div>
        <div className="scan-picker"><label htmlFor="scan">Dataset</label><select id="scan" value={scanId} onChange={event => pickScan(event.target.value)}>
          {(scans.length ? scans : [{ id: 'demo', label: 'Bissell walkthrough' }]).map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select></div>
      </header>
      <div className="workspace">
        <section className="hero">
          <div className="hero-content"><div className="hero-kicker"><Globe2 size={14}/> US FLOOR CARE</div><h1>{view === 'overview' ? 'BISSELL visibility' : currentView?.label}</h1>
            <p>{view === 'overview' ? 'See which brands, products and sources AI cites when shoppers ask what to buy.' : 'BISSELL · US floor care'}</p></div>
          <div className="hero-art" aria-hidden="true"><i></i><i></i><i></i><i></i><span><Sparkles size={43}/></span></div>
        </section>
        {snapshot && <div className="dataset-context"><span className={`mode ${snapshot.mode}`}><i></i>{modeName[snapshot.mode]}</span>
          <p>{snapshot.mode === 'demo' ? 'Simulated answers and search lists for the walkthrough.' : snapshot.mode === 'live' ? 'Captured API responses. Consumer shopping surfaces have their own dataset.' : 'Observed consumer interfaces, with access limits shown in coverage.'}</p></div>}
        {view !== 'method' && <div className="filters">
          <div className="segmented" aria-label="Question cohort">{(['unbranded','branded','all'] as const).map(item => <button key={item} aria-pressed={cohort === item} onClick={() => { if (cohort !== item) { changeFilters(); setCohort(item); } }}>
            {item === 'all' ? 'All questions' : `${item[0]?.toUpperCase()}${item.slice(1)}`}</button>)}</div>
          <div className="filter-dropdowns"><label>Category <select value={category} onChange={event => { changeFilters(); setCategory(event.target.value); }}><option value="">All categories</option>{categories.map(item => <option key={item}>{item}</option>)}</select></label>
            <label>Model <select value={model} onChange={event => { changeFilters(); setModel(event.target.value); }}><option value="">All models</option>{snapshot?.models.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}</select></label></div>
        </div>}
        {failure && <div className="notice" role="alert"><CircleHelp size={18}/>{failure}</div>}
        {!failure && view !== 'method' && (!report || !snapshot) && <p className="empty" role="status">Loading scan…</p>}
        {view === 'overview' && report && <Overview data={report} onProduct={pickProduct} onEvidence={() => setView('evidence')} onCoverage={() => setView('coverage')}/>}
        {view === 'evidence' && report && snapshot && <Evidence snapshot={snapshot} prompts={prompts} modelFilter={model} data={report} product={product} setProduct={setProduct}/>}
        {view === 'coverage' && snapshot && <Coverage models={snapshot.models.filter(item => !model || item.key === model)} cells={snapshot.cells.filter(cell => prompts.some(prompt => prompt.key === cell.prompt_key))} prompts={prompts} onOpen={() => setView('evidence')}/>}
        {view === 'method' && <Methodology/>}
        <footer><span>BISSELL visibility study · DEPT® take-home</span><button onClick={() => setView('method')}>Measurement notes <ArrowDownRight size={13}/></button></footer>
      </div>
    </main>
  </div>;
}

const root = document.getElementById('root');
if (!root) throw new Error('Missing application root');
createRoot(root).render(<App/>);
