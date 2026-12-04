import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const server = await createServer({
  optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true, hmr: false },
});
try {
  const { AnswerText } = await server.ssrLoadModule("/src/AnswerText.tsx");

  await test("renders the model's original inline citation as a link", () => {
    const text =
      "**Little Green** performed well. [Independent test](https://example.com/review)";
    const markup = renderToStaticMarkup(createElement(AnswerText, { text }));
    assert.match(markup, /<strong>Little Green<\/strong>/);
    assert.match(
      markup,
      /<a href="https:\/\/example\.com\/review" target="_blank" rel="noreferrer">Independent test<\/a>/,
    );
  });

  await test("keeps unsafe or relative link labels without a navigation target", () => {
    const text = "[unsafe](javascript:alert%281%29) and [relative](/api/scans)";
    const markup = renderToStaticMarkup(createElement(AnswerText, { text }));
    assert.match(markup, /unsafe and relative/);
    assert.doesNotMatch(markup, /href=/);
  });

  await test("does not render model HTML or load embedded images", () => {
    const text =
      "<script>alert(1)</script>\n\n![tracker](https://example.com/pixel.gif)";
    const markup = renderToStaticMarkup(createElement(AnswerText, { text }));
    assert.doesNotMatch(markup, /<script|alert\(1\)|<img|pixel\.gif/);
  });
} finally {
  await server.close();
}
