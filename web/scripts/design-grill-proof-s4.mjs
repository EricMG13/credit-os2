import assert from "node:assert/strict";
import path from "node:path";

const m = (value, prior, change) => ({
  value,
  unit: "x",
  period: "FY24",
  ...(change ? { prior: { value: prior, period: "FY23" }, change } : {}),
});
const ok = { available: true, state: "available" };
const specs = [
  ["alpha", "Alpha Co", "Tech", "BB+", m("2.25", "3.00", "-0.75"), m("1.50", "2.00", "-0.50")],
  ["beta", "Beta Co", "Tech", "BB", m("2.80"), m("2.00", "1.50", "0.50"), "partial"],
  ["gamma", "Gamma Co", "Utilities", "BBB-", m("1.80"), { period: null, unit: null, gap: "Gap" }],
];
const FIXTURE = {
  catalogue: {
    real: specs.map(([k, name, sector, , net]) => ({
      id: `r-${k}`,
      name,
      issuer: name,
      title: "Full credit assessment",
      date: "2025-03-31",
      sector,
      period: "FY24",
      metrics: { leverage: m("3.50"), net_leverage: net, coverage: m("5.00") },
    })),
  },
  workspace: {
    runs: Object.fromEntries(
      specs.map(([k, , , , , sec, scope]) => [
        k,
        {
          folder: `r-${k}`,
          issuerKey: k,
          pathway: "full_credit_assessment",
          publicationVerified: true,
          ...(scope ? { assessmentScope: scope } : {}),
          publishedAt: "2025-04-01T00:00:00Z",
          securedLeverage: { key: "secured_leverage", ...sec },
        },
      ]),
    ),
  },
  rv: {
    desk: "configured",
    issuers: Object.fromEntries(specs.map(([k, , l1, r]) => [k, { sectorL1: l1, indexRating: r }])),
  },
  completeness: {
    alpha: { R: { ...ok, state: "Delivered" }, F: ok, C: ok, M: ok, S: { ...ok, count7d: 2 } },
    beta: { R: { ...ok, state: "Partial" }, F: ok, C: ok, M: ok, S: ok },
  },
  signalState: "ok",
};
const MATRIX = [["light", 1440], ["dim", 1440], ["dark", 1440], ["light", 1280], ["light", 1024]];
const NO_SCROLL = () => {
  const r = document.querySelector('[role="region"][aria-label="Library"]');
  const d = document.documentElement;
  return Boolean(r) && r.scrollWidth <= r.clientWidth + 1 && d.scrollWidth <= d.clientWidth + 1;
};

async function assertPortalled(page, sel, kind, message) {
  const okPortal = await page.evaluate(
    ({ s, mode }) => {
      const el = document.querySelector(s);
      const box = document.querySelector('[role="region"][aria-label="Library"]');
      const r = el?.getBoundingClientRect();
      if (!el || !box || box.contains(el) || !r) return false;
      if (r.left < 0 || r.top < 0 || r.right > innerWidth || r.bottom > innerHeight) return false;
      const host = mode === "dialog" ? el : el.firstElementChild;
      if (!host?.classList.contains("shadow-2")) return false;
      if (mode === "dialog") return true;
      const g = document.querySelector('[data-full-row="group"]')?.closest("tr");
      return Boolean(g && getComputedStyle(g).backgroundColor !== "rgba(0, 0, 0, 0)");
    },
    { s: sel, mode: kind },
  );
  assert.ok(okPortal, message);
}

export async function checkDesignGrillS4({ context, endpoint, artifacts, channel }) {
  const url = new URL("/connected/library", endpoint).href;
  for (const [theme, width] of MATRIX) {
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((v) => localStorage.setItem("credit-os:theme", v), theme);
      await page.route(url, (route) => route.fulfill({ json: FIXTURE }));
      await page.goto(endpoint);
      await page.getByText("Metric changes are YoY").waitFor();
      const grid = page.getByRole("grid", { name: "Library" });
      assert.ok(await page.evaluate(NO_SCROLL), "Metrics view fits without horizontal scroll");
      assert.equal(await grid.getByText(/\bYoY\b/).count(), 0);
      assert.equal(await grid.getByRole("button", { name: /Show sources for/ }).count(), 0);
      assert.equal(await page.getByRole("button", { name: /Scroll columns/ }).count(), 0);
      const aRow = page.getByRole("row", { name: /Alpha/ });
      const bRow = page.getByRole("row", { name: /Beta/ });
      const tone = (r) => r.getByRole("img", { name: /^Secured lev/ }).getAttribute("data-tone");
      assert.equal(await tone(aRow), "better");
      assert.equal(await tone(bRow), "worse");
      await page.getByRole("button", { name: "Gamma Co Secured lev: gap" }).click();
      const dlgMsg = "NoteMark dialog must portal outside scroll box within viewport";
      await assertPortalled(page, '[role="dialog"][aria-label^="Gamma Co"]', "dialog", dlgMsg);
      await page.keyboard.press("Escape");
      const shot = (k) => path.join(artifacts, `${channel}-dg-s4-${theme}-${width}-${k}.png`);
      await page.screenshot({ path: shot("m") });
      const sw = page.getByRole("group", { name: "Library table view" });
      await sw.getByRole("button", { name: "Status & schedule" }).click();
      await page.getByRole("columnheader", { name: "Latest run" }).waitFor();
      assert.ok(await page.evaluate(NO_SCROLL), "Status view fits without horizontal scroll");
      assert.equal(await aRow.getByText("Delivered").count(), 0);
      assert.equal(await bRow.getByText("Partial").count(), 1);
      await aRow.getByRole("button", { name: /Report: Delivered/ }).hover();
      await page.getByRole("tooltip").waitFor();
      const tipMsg = "Tooltip must portal inside viewport and group row must be tinted";
      await assertPortalled(page, '[role="tooltip"]', "tooltip", tipMsg);
      await page.screenshot({ path: shot("s") });
      assert.deepEqual(errors, []);
    } finally {
      await page.close();
    }
  }
}
