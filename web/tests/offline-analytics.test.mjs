import assert from "node:assert/strict";
import { test } from "node:test";
import { createServer } from "vite";

const server = await createServer({
  optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true, hmr: false },
});
try {
  const { tally } = await server.ssrLoadModule("/src/offline/analytics.ts");

  const source = {
    canonical: "https://example.test/citation",
    url: "https://example.test/citation",
    source_type: "Buying guide or list",
    matched_search: true,
    inline: true,
    signals: ["Quantified specs", "Quantified specs"],
    entities: [
      {
        brand: "BISSELL",
        product: "Little Green",
        reasons: ["Technical specifications"],
      },
      {
        brand: "BISSELL",
        product: "Little Green",
        reasons: ["Technical specifications", "Certification"],
      },
      { brand: "Shark", product: "StainStriker", reasons: [] },
    ],
  };
  const cell = (id, citations, state = "complete") => ({
    id,
    cell: {
      state,
      answer:
        state === "complete"
          ? { citations, search_results: ["https://example.test/citation"] }
          : null,
    },
  });

  await test("counts each brand and product once per answer and canonical URL", () => {
    const stats = tally([
      cell("a", [source]),
      cell("b", [source]),
      cell("c", [], "unavailable"),
    ]);
    assert.equal(stats.planned, 3);
    assert.equal(stats.completed, 2);
    assert.equal(stats.citations, 2);
    assert.equal(stats.inline, 2);
    assert.equal(stats.searchOverlap, 2);
    assert.deepEqual(
      stats.brands.map(({ key, count, share }) => [key, count, share]),
      [
        ["BISSELL", 2, 50],
        ["Shark", 2, 50],
      ],
    );
    assert.equal(stats.sourceGroups[0][1].instances.length, 2);
    assert.equal(stats.signals[0].count, 2);
    assert.equal(stats.reasons.get("BISSELL Little Green")[0].count, 2);
  });

  await test("uses the same tie rounding as the backend citation report", () => {
    const rows = Array.from({ length: 16 }, (_, index) =>
      cell(String(index), [
        { ...source, entities: [{ brand: index === 0 ? "BISSELL" : "Other" }] },
      ]),
    );
    assert.deepEqual(
      tally(rows).brands.map((item) => item.share),
      [93.8, 6.2],
    );
  });

  await test("keeps pending pairs visible when no answer was captured", () => {
    const stats = tally([cell("a", [], "pending")]);
    assert.equal(stats.planned, 1);
    assert.equal(stats.completed, 0);
    assert.equal(stats.citations, 0);
    assert.deepEqual(stats.brands, []);
  });
} finally {
  await server.close();
}
