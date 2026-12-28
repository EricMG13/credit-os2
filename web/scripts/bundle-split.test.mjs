// Guardrail for PERF-001: connected ReportLibrary stays split away from Recharts and heavy tabs
// while the offline file:// bundle remains a single inline IIFE script.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { gzipSync } from "node:zlib";

const distDir = path.join(import.meta.dirname, "..", "dist");
const connectedAssetsDir = path.join(distDir, "connected-assets");
const staticAssetsDir = path.join(distDir, "assets");

const STAGE_A_REPORT_LIBRARY_RAW = 1_566_828;
const STAGE_A_REPORT_LIBRARY_GZ9 = 480_090;
const MIN_RAW_REDUCTION = 150 * 1024;
const MIN_GZ_REDUCTION = 50 * 1024;

function singleChunk(files, pattern, label) {
  const matches = files.filter((name) => pattern.test(name));
  assert.equal(matches.length, 1, `expected 1 ${label} chunk, found ${matches.length}`);
  return matches[0];
}

const STATIC_ESM_IMPORT =
  /(?<=^|[;}\n])import(?:\s*\{[^}]*\}\s*from|\s*\*?\s*as\s+[\w$]+\s*from|\s*[\w$]+\s*from|\s*)["']\.\/([^"']+\.js)["']/gu;

function stripVitePreloadMap(code) {
  return code.replace(/^const __vite__mapDeps=.*?;\s*/u, "");
}

function staticImportsOf(entryFile) {
  const visited = [];
  const queue = [entryFile];
  const seen = new Set();
  while (queue.length > 0) {
    const file = queue.shift();
    if (seen.has(file)) continue;
    seen.add(file);
    visited.push(file);
    const code = stripVitePreloadMap(readFileSync(path.join(connectedAssetsDir, file), "utf8"));
    for (const match of code.matchAll(STATIC_ESM_IMPORT)) {
      const target = match[1];
      if (target && !seen.has(target)) queue.push(target);
    }
  }
  return visited;
}

const RECHARTS_RUNTIME = /recharts-surface|ResponsiveContainer|ScatterChart|ComposedChart/u;

test("connected ReportLibrary chunk is reduced by >= 150 KiB raw / >= 50 KiB gz and free of Recharts", () => {
  const files = readdirSync(connectedAssetsDir);
  const reportChunk = singleChunk(files, /^ReportLibrary-.*\.js$/u, "ReportLibrary");
  const buffer = readFileSync(path.join(connectedAssetsDir, reportChunk));
  const rawBytes = buffer.length;
  const gz9Bytes = gzipSync(buffer, { level: 9 }).length;

  assert.ok(
    rawBytes <= STAGE_A_REPORT_LIBRARY_RAW - MIN_RAW_REDUCTION,
    `${reportChunk} raw size ${String(rawBytes)} B did not drop by >= 150 KiB from ${String(STAGE_A_REPORT_LIBRARY_RAW)} B`,
  );
  assert.ok(
    gz9Bytes <= STAGE_A_REPORT_LIBRARY_GZ9 - MIN_GZ_REDUCTION,
    `${reportChunk} gzip-9 size ${String(gz9Bytes)} B did not drop by >= 50 KiB from ${String(STAGE_A_REPORT_LIBRARY_GZ9)} B`,
  );

  const code = buffer.toString("utf8");
  assert.doesNotMatch(code, /\brecharts\b|recharts-wrapper|recharts-surface/iu);
  assert.ok(!code.includes("Comparison measures"));
  assert.ok(!code.includes("Assumptions by case"));
  assert.ok(!code.includes("Show model notes, limitations and assumption registers"));
  assert.ok(!code.includes("This PDF cannot be printed because its text contains a link"));
});

test("lazy report tabs and PDF preview emit separate connected chunks", () => {
  const files = readdirSync(connectedAssetsDir);
  for (const prefix of [
    "Modules",
    "Forecast",
    "Evidence",
    "Changes",
    "News",
    "History",
    "ReportExportPreview",
  ]) {
    singleChunk(files, new RegExp(`^${prefix}-.*\\.js$`, "u"), prefix);
  }
});

test("ReportLibrary, Forecast, and Evidence static ESM closures carry no Recharts runtime", () => {
  const files = readdirSync(connectedAssetsDir);
  for (const prefix of ["ReportLibrary", "Forecast", "Evidence"]) {
    const entry = singleChunk(files, new RegExp(`^${prefix}-.*\\.js$`, "u"), prefix);
    const closure = staticImportsOf(entry);
    for (const chunk of closure) {
      assert.ok(
        !/^(?:LegacyForecast|ScatterPlot)-/u.test(chunk),
        `${prefix} static closure unexpectedly pulls ${chunk}`,
      );
      if (prefix !== "Forecast") {
        assert.ok(
          !/^(?:Forecast|Modules)-/u.test(chunk),
          `${prefix} static closure unexpectedly pulls ${chunk}`,
        );
      }
      const code = stripVitePreloadMap(readFileSync(path.join(connectedAssetsDir, chunk), "utf8"));
      assert.doesNotMatch(
        code,
        RECHARTS_RUNTIME,
        `${prefix} static closure chunk ${chunk} contains Recharts runtime code`,
      );
    }
  }
});

test("offline file:// build still emits a single IIFE script bundle", () => {
  const staticScripts = readdirSync(staticAssetsDir).filter((name) => /^index-.*\.js$/u.test(name));
  assert.equal(
    staticScripts.length,
    1,
    `expected 1 static IIFE bundle, found ${staticScripts.length}`,
  );
});
