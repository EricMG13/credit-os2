import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { test } from "node:test";
import { queryAllByRole, waitFor } from "@testing-library/dom";
import { JSDOM, VirtualConsole } from "jsdom";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { createServer } from "vite";
import { checkCoverageDashboard } from "./connected-proof.mjs";

const NET = "cp-1/coverage-data/net-leverage";
const GROUP = "FY/2024-Q3";

// A hand-written reply of the shape the service sends: two issuers in one period group.
const reply = {
  columns: [],
  issuers: ["a", "b"].map((key) => ({
    key,
    name: `Issuer ${key.toUpperCase()}`,
    sector: "Aerospace",
    runs: [
      {
        key: `${key}-run`,
        folder: `${key}-folder`,
        asOf: "2024-09-30",
        pathway: "p",
        pathwayTitle: "Full credit assessment",
        cells: {},
        other: [],
      },
    ],
  })),
  fields: [
    {
      id: NET,
      module: "CP-1",
      group: "Coverage data",
      label: "net leverage",
      kind: "number",
      series: "period",
    },
  ],
  facts: [],
  periodGroups: {
    groups: [
      {
        id: GROUP,
        kind: "FY",
        year: 2024,
        quarter: 3,
        label: "FY · Q3-24 (2 issuers)",
        issuerCount: 2,
        members: ["a", "b"].map((key) => ({
          issuer: key,
          name: `Issuer ${key.toUpperCase()}`,
          period: "FY2024",
          end: "2024-09-30",
        })),
      },
    ],
    leftOut: [],
    opens: GROUP,
  },
  peers: {},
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
    allTextContents: async () => nodes().map((node) => node.textContent),
    getAttribute: async (name) => one().getAttribute(name),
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
  "the Coverage proof drives the current page: the grid rows, a row, its panel",
  { timeout: 20000 },
  async (t) => {
    const web = path.resolve(import.meta.dirname, "..");
    const vite = await createServer({
      root: web,
      configFile: false,
      resolve: { alias: { "@": path.join(web, "src") } },
      esbuild: { jsx: "automatic" },
      server: { middlewareMode: true, hmr: false, watch: null },
    });
    t.after(() => vite.close());

    const pageErrors = [];
    const virtualConsole = new VirtualConsole();
    virtualConsole.on("jsdomError", (error) => pageErrors.push(error));
    const { window } = new JSDOM("<main></main>", {
      url: "http://localhost/coverage",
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
      CSS: { escape: (name) => name },
      IS_REACT_ACT_ENVIRONMENT: true,
    };
    Object.assign(globalThis, globals);
    const realFetch = globalThis.fetch;
    globalThis.fetch = (address) =>
      Promise.resolve(
        String(address).includes("/connected/screens")
          ? new Response("{}", { status: 404 })
          : new Response(JSON.stringify(reply), { status: 200 }),
      );
    t.after(async () => {
      try {
        if (root) await act(async () => root.unmount());
      } finally {
        globalThis.fetch = realFetch;
        window.close();
        for (const key of Object.keys(globals)) Reflect.deleteProperty(globalThis, key);
      }
    });
    window.innerWidth = 1440;
    const { Coverage } = await vite.ssrLoadModule("/src/pages/connected/Coverage.tsx");
    const main = window.document.querySelector("main");
    root = createRoot(main);
    await act(async () => root.render(createElement(Coverage)));
    const page = locator(() => [main], window);
    // G-24 (§3.1): the grid is the DataTable inside the region "Coverage grid".
    await waitFor(
      () => assert.ok(main.querySelector('[role="region"][aria-label="Coverage grid"] tbody tr')),
      { container: window.document },
    );

    const outcome = await checkCoverageDashboard(page);
    // G-24: there is no "View" group; the outcome is the rows and the opened panel (plan §5.5).
    assert.equal(outcome.views, undefined);
    assert.equal(main.querySelector('[role="group"][aria-label="View"]'), null);
    assert.equal(outcome.rows, 2);
    assert.equal(outcome.panel, "Issuer A");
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
  ])
    assert.equal(body.includes(retired), false, `the Coverage proof still names ${retired}`);
});
