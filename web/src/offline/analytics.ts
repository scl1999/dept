import type { Model, Ranking, State } from "../types";
import type { Dataset, Observation, Source } from "./types";

export const modelIdentity = (model: Model) => model.id ?? model.key;

export function observations(datasets: Dataset[]): Observation[] {
  return datasets.flatMap((dataset) => {
    const prompts = new Map(
      dataset.prompts.map((prompt) => [prompt.key, prompt]),
    );
    const models = new Map(dataset.models.map((model) => [model.key, model]));
    return dataset.cells.flatMap((cell) => {
      const prompt = prompts.get(cell.prompt_key);
      const model = models.get(cell.model_key);
      if (!prompt || !model) return [];
      return [
        {
          id: `${dataset.id}/${prompt.key}/${model.key}/${cell.repeat_no}`,
          dataset,
          prompt,
          model,
          cell,
        },
      ];
    });
  });
}

const increment = <K>(counts: Map<K, number>, value: K) =>
  counts.set(value, (counts.get(value) ?? 0) + 1);
const sum = (counts: Map<string, number>) =>
  [...counts.values()].reduce((total, count) => total + count, 0);

function roundShare(count: number, denominator: number) {
  if (!denominator) return 0;
  const value = (100 * count) / denominator;
  // Match the server's round-to-even when the percentage is an exact quarter.
  return Number((value % 1 === 0.25 ? value - 0.05 : value).toFixed(1));
}

function rank(counts: Map<string, number>, denominator: number): Ranking[] {
  return [...counts]
    .sort(
      ([a, aCount], [b, bCount]) =>
        bCount - aCount || (a < b ? -1 : a > b ? 1 : 0),
    )
    .map(([key, count]) => ({
      key,
      label: key,
      count,
      share: roundShare(count, denominator),
    }));
}

export function tally(rows: Observation[]) {
  const states = new Map<State, number>();
  const brands = new Map<string, number>();
  const products = new Map<string, number>();
  const types = new Map<string, number>();
  const signals = new Map<string, number>();
  const reasons = new Map<string, Map<string, number>>();
  const productTypes = new Map<string, Map<string, number>>();
  const sourceGroups = new Map<
    string,
    {
      representative: Source;
      instances: { row: Observation; source: Source }[];
    }
  >();
  let citations = 0;
  let attributed = 0;
  let inline = 0;
  let searchOverlap = 0;
  let searchDenominator = 0;
  let searchedAnswers = 0;

  for (const row of rows) {
    const { answer, state } = row.cell;
    increment(states, state);
    if (!answer || state !== "complete") continue;
    const hasComparison = answer.search_results.length > 0;
    searchedAnswers += Number(hasComparison);
    for (const source of answer.citations) {
      citations += 1;
      attributed += Number(source.entities.length > 0);
      inline += Number(source.inline);
      searchDenominator += Number(hasComparison);
      searchOverlap += Number(source.matched_search);
      increment(types, source.source_type);
      for (const signal of new Set(source.signals)) increment(signals, signal);
      for (const brand of new Set(
        source.entities.map((entity) => entity.brand),
      ))
        increment(brands, brand);

      const named = new Map<string, Set<string>>();
      for (const entity of source.entities) {
        if (!entity.product) continue;
        const key = `${entity.brand} ${entity.product}`;
        const categories = named.get(key) ?? new Set<string>();
        for (const reason of entity.reasons) categories.add(reason);
        named.set(key, categories);
      }
      for (const [key, categories] of named) {
        increment(products, key);
        const counts = reasons.get(key) ?? new Map<string, number>();
        for (const category of categories) increment(counts, category);
        reasons.set(key, counts);
        const sources = productTypes.get(key) ?? new Map<string, number>();
        increment(sources, source.source_type);
        productTypes.set(key, sources);
      }
      const group = sourceGroups.get(source.canonical) ?? {
        representative: source,
        instances: [],
      };
      group.instances.push({ row, source });
      sourceGroups.set(source.canonical, group);
    }
  }
  const productBreakdown = (records: Map<string, Map<string, number>>) =>
    new Map(
      [...records].map(([key, values]) => [
        key,
        rank(values, products.get(key) ?? 0),
      ]),
    );
  return {
    planned: rows.length,
    completed: states.get("complete") ?? 0,
    states,
    citations,
    attributed,
    inline,
    searchOverlap,
    searchDenominator,
    searchedAnswers,
    brands: rank(brands, sum(brands)),
    products: rank(products, sum(products)),
    types: rank(types, citations),
    signals: rank(signals, citations),
    reasons: productBreakdown(reasons),
    productTypes: productBreakdown(productTypes),
    sourceGroups: [...sourceGroups].sort(
      ([, a], [, b]) =>
        b.instances.length - a.instances.length ||
        a.representative.url.localeCompare(b.representative.url),
    ),
  };
}
export type Stats = ReturnType<typeof tally>;
