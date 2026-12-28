import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { test } from "node:test";
import { queryAllByRole, waitFor } from "@testing-library/dom";
import { JSDOM, VirtualConsole } from "jsdom";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { createServer } from "vite";
import { checkCoverageWorkbench } from "./connected-proof.mjs";

const rows = [
  { key: "a", name: "Issuer A", runState: "Delivered", runFolder: "2026-06-30" },
  { key: "b", name: "Issuer B", runState: "Delivered", runFolder: "2026-06-30" },
];
const replies = {
  "/connected/coverage/meta": {
    totalCount: 2,
    rvLoaded: false,
    taxonomy: { l1: [], l2: [], l3: [], subGroup: [], deskGroup: [] },
    runSectors: [],
    runStates: ["Delivered"],
    portfolios: [],
    recReferences: [],
    watchlists: [],
    periods: [],
  },
  "/connected/coverage/query": {
    rows,
    totalCount: 2,
    excludedCounts: { unverified: 0, preview: 0, missing: 0 },
  },
  "/connected/coverage/issuer/a": rows[0],
};

// Playwright's locator calls the proof uses, over the rendered DOM. A locator re-reads its nodes
// each time, as Playwright's does.
function locator(nodes, window) {
  const one = () => {
    const found = nodes();
    assert.equal(found.length, 1, `expected one node, found ${String(found.length)}`);
    return found[0];
  };
  return {
    getByRole: (role, options) =>
      locator(
        () => nodes().flatMap((node) => queryAllByRole(node, role, { ...options, hidden: true })),
        window,
      ),
    locator: (selector) =>
      locator(() => nodes().flatMap((node) => [...node.querySelectorAll(selector)]), window),
    first: () => locator(() => nodes().slice(0, 1), window),
    count: async () => nodes().length,
    getAttribute: async (name) => one().getAttribute(name),
    allTextContents: async () => nodes().map((node) => node.textContent),
    click: async () => {
      const node = one();
      await act(async () => {
        node.click();
      });
    },
    waitFor: () =>
      waitFor(() => assert.equal(nodes().length > 0, true), { container: window.document }),
  };
}

test(
  "the Coverage proof opens an issuer inspector from the Workbench Monitor summary",
  { timeout: 20000 },
  async (t) => {
    const web = path.resolve(import.meta.dirname, "..");
    const vite = await createServer({
      root: web,
      configFile: false,
      resolve: { alias: { "@": path.join(web, "src") } },
      esbuild: { jsx: "automatic" },
      server: { middlewareMode: true, hmr: false, ws: false, watch: null },
    });
    t.after(() => vite.close());

    const pageErrors = [];
    const virtualConsole = new VirtualConsole();
    virtualConsole.on("jsdomError", (error) => pageErrors.push(error));
    const { window } = new JSDOM("<main></main>", {
      url: "http://localhost/coverage",
      pretendToBeVisual: true,
      virtualConsole,
    });
    let root;
    const globals = {
      window,
      document: window.document,
      HTMLElement: window.HTMLElement,
      HTMLInputElement: window.HTMLInputElement,
      HTMLTextAreaElement: window.HTMLTextAreaElement,
      SVGElement: window.SVGElement,
      Element: window.Element,
      Node: window.Node,
      NodeFilter: window.NodeFilter,
      MutationObserver: window.MutationObserver,
      AbortController: window.AbortController,
      requestAnimationFrame: window.requestAnimationFrame.bind(window),
      cancelAnimationFrame: window.cancelAnimationFrame.bind(window),
      CSS: { escape: (name) => name },
      IS_REACT_ACT_ENVIRONMENT: true,
    };
    const originalAbortController = globalThis.AbortController;
    Object.assign(globalThis, globals);
    const realFetch = globalThis.fetch;
    const connectedRequests = [];
    globalThis.fetch = async (address, init) => {
      const url = new URL(String(address), window.location.href);
      if (!url.pathname.startsWith("/connected/")) return new Response(null, { status: 404 });
      connectedRequests.push([init?.method ?? "GET", url.pathname]);
      assert.ok(
        Object.hasOwn(replies, url.pathname),
        `Unexpected Coverage request ${url.pathname}`,
      );
      return Response.json({
        schemaVersion: 2,
        snapshotRevision: "proof",
        generatedAt: "2024-09-30",
        warnings: [],
        data: replies[url.pathname],
      });
    };
    t.after(async () => {
      try {
        if (root) await act(async () => root.unmount());
      } finally {
        globalThis.fetch = realFetch;
        window.close();
        for (const key of Object.keys(globals)) Reflect.deleteProperty(globalThis, key);
        globalThis.AbortController = originalAbortController;
      }
    });
    window.innerWidth = 1440;
    const { Coverage } = await vite.ssrLoadModule("/src/pages/connected/Coverage.tsx");
    const main = window.document.querySelector("main");
    root = createRoot(main);
    await act(async () => root.render(createElement(Coverage, { readOnly: true })));
    const page = locator(() => [window.document.body], window);
    const workbench = page.getByRole("region", { name: "Coverage workbench", exact: true });
    const outcome = await checkCoverageWorkbench(page, workbench);
    assert.deepEqual(outcome, { rows: 2, issuer: "Issuer A" });
    assert.deepEqual(connectedRequests, [
      ["GET", "/connected/coverage/meta"],
      ["POST", "/connected/coverage/query"],
      ["GET", "/connected/coverage/issuer/a"],
    ]);
    assert.deepEqual(pageErrors, []);
  },
);

test("the Coverage proof names no retired view or heading", async () => {
  const source = await readFile(path.join(import.meta.dirname, "connected-proof.mjs"), "utf8");
  const start = source.indexOf("async function checkCoveragePage");
  const body = source.slice(start, source.indexOf("function launchBrowser", start));
  assert.ok(start > 0 && body.length > 0, "checkCoveragePage is in the proof");
  for (const retired of [
    "Modules",
    "Monitor",
    "What each module delivered",
    "issuers shown",
    "monitor_tab",
    "workbench=1",
    "Quartiles and peers",
    "Coverage grid",
  ])
    assert.equal(body.includes(retired), false, `the Coverage proof still names ${retired}`);
});
