import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "vite";

const destination = process.argv[2]
  ? resolve(process.argv[2])
  : fileURLToPath(
      new URL("../BISSELL Visibility Dashboard.html", import.meta.url),
    );
const webRoot = fileURLToPath(new URL(".", import.meta.url));
const input = [];
for await (const chunk of process.stdin) input.push(chunk);
const data = JSON.parse(Buffer.concat(input).toString("utf8"));
const deptLogo = await readFile(
  new URL("../assets/logo-dept.svg", import.meta.url),
  "utf8",
);
// Crop the SVG to the symbol and give it a light background for dark tabs.
const favicon = deptLogo.replace(
  /<svg\b[^>]*>/,
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-40 -45 788 788"><rect x="-40" y="-45" width="788" height="788" rx="96" fill="#f5f5f5"/>',
);
const faviconData = Buffer.from(favicon).toString("base64");

const result = await build({
  root: webRoot,
  configFile: false,
  logLevel: "warn",
  esbuild: { jsx: "automatic" },
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    write: false,
    minify: "esbuild",
    cssCodeSplit: false,
    lib: {
      entry: resolve(webRoot, "src/offline/main.tsx"),
      name: "VisibilityArchive",
      formats: ["iife"],
    },
  },
});
const files = Array.isArray(result)
  ? result.flatMap((item) => item.output)
  : result.output;
const js = files.find((file) => file.type === "chunk" && file.isEntry);
const css = files.find(
  (file) => file.type === "asset" && file.fileName.endsWith(".css"),
);
if (
  !js ||
  js.type !== "chunk" ||
  !css ||
  css.type !== "asset" ||
  files.length !== 2
) {
  throw new Error(
    "Expected one script and one stylesheet with all assets embedded",
  );
}
const json = JSON.stringify(data)
  .replaceAll("<", "\\u003c")
  .replaceAll(">", "\\u003e")
  .replaceAll("&", "\\u0026");
await mkdir(dirname(destination), { recursive: true });
await writeFile(
  destination,
  `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta name="theme-color" content="#ffffff">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data:; base-uri 'none'; object-src 'none'; form-action 'none'">
<title>BISSELL AI Visibility Scan</title>
<link rel="icon" type="image/svg+xml" sizes="any" href="data:image/svg+xml;base64,${faviconData}">
<style>${String(css.source).replace(/<\/style/gi, "<\\/style")}</style>
</head>
<body>
<div id="root"></div>
<noscript>Enable JavaScript in Chrome to explore this local dashboard.</noscript>
<script type="application/json" id="visibility-data">${json}</script>
<script>${js.code.replace(/<\/script/gi, "<\\/script")}</script>
</body>
</html>`,
  { mode: 0o600 },
);
console.log(destination);
