import type { Cell, Citation, Model, Prompt, ScanMode } from "../types";

export interface Source extends Citation {
  canonical: string;
  inline: boolean;
  matched_search: boolean;
  signals: string[];
}
export type SavedAnswer = Omit<NonNullable<Cell["answer"]>, "citations"> & {
  citations: Source[];
};
export type SavedCell = Omit<Cell, "answer"> & { answer: SavedAnswer | null };
export interface Dataset {
  id: string;
  label: string;
  mode: ScanMode;
  created_at: string | null;
  card_version: number;
  prompts: Prompt[];
  models: Model[];
  cells: SavedCell[];
}
export interface Observation {
  id: string;
  dataset: Dataset;
  prompt: Prompt;
  model: Model;
  cell: SavedCell;
}
export interface Page {
  url: string;
  kind: "product" | "category" | "content";
  title: string;
  sku: string | null;
  summary: string;
  status: "sitemap" | "fetched" | "blocked" | "error";
  signals: string[];
}
export interface Annotation {
  url: string;
  title?: string;
  content?: string;
  start_index?: number;
  end_index?: number;
  uncited?: boolean;
}
export interface Attempt {
  scan_id: string;
  prompt_key: string;
  model_key: string;
  repeat_no: number;
  role: string;
  attempt_no: number;
  state: string;
  requested_model: string;
  served_model: string | null;
  provider: string | null;
  sent_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  http_status: number | null;
  finish_reason: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  reasoning_tokens: number | null;
  cost_usd: string | null;
  cost_quality: string;
  fx_rate_id: number | null;
  duplicate_cost: boolean;
  generation_id: string | null;
  trace_id: string;
  error: string | null;
  annotations: Annotation[];
  provider_metrics: Record<string, unknown> | null;
}
export interface Evaluation {
  id: string;
  mode: string;
  state: string;
  finished_at: string | null;
  planned_count: number;
  passed_count: number;
  failed_count: number;
  error_count: number;
  skipped_count: number;
  accuracy_pct: string | null;
  gate_result: string | null;
  suite_key: string;
  version: number;
  trials: {
    case_key: string;
    outcome: string;
    input: unknown;
    expected: unknown;
    actual: unknown;
    scores: unknown;
  }[];
}
export interface Archive {
  datasets: Dataset[];
  catalog: Page[];
  candidate_prompts: Prompt[];
  attempts: Attempt[];
  evals: Evaluation[];
}
