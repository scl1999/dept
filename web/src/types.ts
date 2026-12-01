export type ScanMode = "demo" | "live" | "surface";
export type Cohort = "unbranded" | "branded" | "all";
export type State =
  "pending" | "running" | "complete" | "failed" | "unavailable" | "interrupted";

export interface Scan {
  id: string;
  label: string;
  mode: ScanMode;
  created_at: string | null;
}
export interface Model {
  key: string;
  label: string;
  family: string;
  id: string | null;
  search: string;
  fetch: string;
  unavailable: string | null;
}
export interface Prompt {
  key: string;
  text: string;
  category: string;
  intent: string;
  product: string | null;
  cohort: Exclude<Cohort, "all">;
  evidence: string[];
  basis: string;
}
export interface Citation {
  url: string;
  title: string;
  excerpt: string;
  source_type: string;
  attribution: string;
  entities: { brand: string; product: string | null; reasons: string[] }[];
}
export interface Cell {
  prompt_key: string;
  model_key: string;
  repeat_no: number;
  state: State;
  error: string | null;
  answer: {
    text: string;
    provenance: string;
    citations: Citation[];
    search_results: string[];
    search_basis: string;
    retrieved_results: string[];
    observed_at: string | null;
    region: string;
  } | null;
}
export interface Snapshot {
  label: string;
  mode: ScanMode;
  prompts: Prompt[];
  models: Model[];
  cells: Cell[];
  catalog_count: number;
}
export interface Ranking {
  key: string;
  label: string;
  count: number;
  share: number;
}
export interface Report {
  eligible_citations: number;
  attributed_citations: number;
  completed: number;
  expected: number;
  statuses: Partial<Record<State, number>>;
  brands: Ranking[];
  products: Ranking[];
  source_types: Ranking[];
  reasons: Record<string, Ranking[]>;
  product_sources: Record<string, Ranking[]>;
  signals: Ranking[];
  serp_observations: number;
  serp_overlap: number;
  serp_citations: number;
}
