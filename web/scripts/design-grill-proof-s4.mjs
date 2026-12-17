import assert from "node:assert/strict";
import path from "node:path";
const m = (value, extra) => ({ value, unit: "x", period: "FY24", ...extra });
const d = (c, v = "2", p = "2.5") => m(v, { prior: { value: p, period: "FY23" }, change: c });
const ok = { available: true, state: "available" };
const S = "a".repeat(64);
const HD = "Event date|Date precision|Published|Event|Status|Source|Credit relevance".split("|");
const RW = "2025-09-30|day|2025-01-15|Notes Refinancing|Scheduled|Filing p.1|Wall".split("|");
const rows = [RW, ["mid-2027", "mid", ...RW.slice(2)]].map((cells, i) => ({ line: 22 + i, cells }));
const ev = { type: "table", line: 20, headers: HD, rows };
const out = { id: "c", module: "CP-2D", sha256: S, events: [{ table: 20, lane: "Wall" }] };
const sec = [{ heading: "Events: Wall", level: 3, line: 19, blocks: [ev] }];
const calBase = { folder: "r-alpha", asOf: "2025-03-31", pathway: "credit_snapshot" };
const mod = { "CP-2D": { outputs: ["c"], default: "c" } };
const cal = { ...calBase, modules: mod, outputs: { c: out }, handoffs: { [S]: sec } };
const gap = { period: null, unit: null, gap: "Gap" };
const specs = [
  ["alpha", "Northbridge Synthetic Holdings", "Tech", "Caa1 / CCC+", d("-0.50"), d("-0.50")],
  ["beta", "Alder Fabrication Holdings", "Tech", "BB", m("2.80"), d("0.50", "2", "1.5")],
  ["gamma", "Gamma Regional Utilities Corp", "Utilities", "BBB-", m("1.80"), gap],
];
const rBase = { title: "Full credit assessment", date: "2025-03-31", period: "FY24" };
const bM = { leverage: m("3.50"), coverage: m("5.00") };
const aM = { leverage: d("-0.60", "3.5", "4.1"), coverage: d("0.80", "5", "4.2") };
const mkReal = ([k, name, sector, , net]) => {
  const metrics = { ...(k === "alpha" ? aM : bM), net_leverage: net };
  return { ...rBase, id: `r-${k}`, name, issuer: name, sector, metrics };
};
const runBase = { pathway: "credit_snapshot", publishedAt: "2025-04-01T00:00:00Z" };
const lead = { module: "CP-2", output: "r-alpha/CP-2.md", sha256: S, line: 1, text: "Stable." };
const mkRun = ([k, , , , , lev]) => {
  const run = { ...runBase, folder: `r-${k}`, issuerKey: k, publicationVerified: k !== "gamma" };
  const assessmentScope = { alpha: "standard", beta: "partial", gamma: "unverified" }[k];
  const alpha = k === "alpha" ? { lead, calendar: cal } : {};
  const securedLeverage = { key: "secured_leverage", ...lev };
  return [k, { ...run, assessmentScope, securedLeverage, ...alpha }];
};
const rvOf = ([k, , sectorL1, indexRating]) => [k, { sectorL1, indexRating }];
const FIXTURE = {
  catalogue: { real: [...specs, ["delta", "Delta International Holdings", "Tech"]].map(mkReal) },
  workspace: { runs: Object.fromEntries(specs.map(mkRun)) },
  rv: { desk: "last good", issuers: Object.fromEntries(specs.map(rvOf)) },
  completeness: {
    alpha: { R: { ...ok, state: "Delivered" }, F: ok, C: ok, M: ok, S: { ...ok, count7d: 2 } },
    beta: { R: { ...ok, state: "Partial" }, F: ok, C: ok, M: ok, S: ok },
    gamma: { R: { ...ok, state: "Unverified" }, F: ok, C: ok, M: ok, S: ok },
  },
  signalState: "ok",
};
const CASES = ["light", "dim", "dark"].flatMap((t) => [1440, 1280, 1024].map((w) => [t, w]));
const NO_SCROLL = (mode) => {
  const box = document.querySelector('[role="region"][aria-label="Library"]');
  const railWidth = document.querySelector('.cs-rail[data-pinned="true"]')?.offsetWidth;
  if (!box || (mode === "pinned" && (railWidth !== 240 || box.offsetWidth !== 752))) return false;
  const fits = () => [box, document.documentElement].every((n) => n.scrollWidth <= n.clientWidth);
  const naturalFits = fits();
  if (mode !== "capped" || !naturalFits) return naturalFits;
  box.style.maxWidth = "920px";
  const ok = fits();
  box.style.maxWidth = "";
  return ok;
};
function portalError(el, mode) {
  const box = document.querySelector('[role="region"][aria-label="Library"]');
  if (!box || box.contains(el)) return "not portalled outside box";
  const r = el.getBoundingClientRect();
  if (r.left < 0 || r.top < 0 || r.right > innerWidth || r.bottom > innerHeight)
    return `clipped rect in ${innerWidth}x${innerHeight}`;
  const host = mode === "dialog" ? el : el.firstElementChild;
  if (!host?.classList.contains("shadow-2")) return "missing shadow-2";
  if (mode === "dialog") return null;
  const g = document.querySelector('[data-full-row="group"]')?.closest("tr");
  const bg = g && getComputedStyle(g).backgroundColor;
  return bg && bg !== "rgba(0, 0, 0, 0)" ? null : `missing or transparent group row: ${bg}`;
}
async function assertPortalled(target, mode) {
  await target.waitFor();
  assert.equal(await target.evaluate(portalError, mode), null);
}

async function checkWindowFocus({ context, endpoint, artifacts, channel, width }) {
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const extra = Array.from({ length: 80 }, (_, index) =>
    mkReal([`window-${index}`, `Window Issuer ${String(index).padStart(2, "0")}`, "Tech"]),
  );
  try {
    await page.setViewportSize({ width, height: 900 });
    await page.addInitScript(() => localStorage.setItem("credit-os:theme", "light"));
    await page.route(`${endpoint}connected/library`, (route) =>
      route.fulfill({
        json: { ...FIXTURE, catalogue: { real: [...FIXTURE.catalogue.real, ...extra] } },
      }),
    );
    await page.goto(endpoint);
    const views = page.getByRole("group", { name: "Library table view" });
    const metrics = views.getByRole("button", { name: "Credit metrics", exact: true });
    await page.getByText("Metric changes are YoY").waitFor();
    assert.equal(await metrics.getAttribute("aria-pressed"), "true");
    await views.getByRole("button", { name: "Status & schedule", exact: true }).click();
    await page.getByRole("columnheader", { name: "Latest run", exact: true }).waitFor();
    const legend = page.getByRole("group", { name: "Stage badge legend" });
    await legend.getByText("Report", { exact: true }).waitFor();
    await legend.getByText("Signal", { exact: true }).waitFor();

    const box = page.getByRole("region", { name: "Library", exact: true });
    const firstRow = box.locator('tbody tr[aria-rowindex="2"]');
    await firstRow.focus();
    assert.equal(await firstRow.evaluate((row) => document.activeElement === row), true);
    await box.evaluate((node) => {
      node.scrollTop = node.scrollHeight;
    });
    await firstRow.waitFor({ state: "detached" });
    await page.waitForFunction(() => {
      const box = document.querySelector('[role="region"][aria-label="Library"]');
      const header = box?.querySelector("thead th");
      const row = document.activeElement?.closest("tbody tr");
      if (!box || !header || !row || !box.contains(row)) return false;
      const bounds = row.getBoundingClientRect();
      return (
        bounds.height === 36 &&
        bounds.top >= header.getBoundingClientRect().bottom &&
        bounds.bottom <= box.getBoundingClientRect().top + box.clientTop + box.clientHeight
      );
    });
    await page.screenshot({ path: path.join(artifacts, `${channel}-dg-s4-window-${width}.png`) });

    await metrics.focus();
    await box.evaluate((node) => {
      node.scrollTop = 0;
    });
    await firstRow.waitFor();
    assert.equal(await metrics.evaluate((button) => document.activeElement === button), true);
  } finally {
    await page.close();
  }
}

export async function checkDesignGrillS4({ context, endpoint, artifacts, channel }) {
  for (const [theme, width] of CASES) {
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((v) => localStorage.setItem("credit-os:theme", v), theme);
      await page.route(`${endpoint}connected/library`, (route) => route.fulfill({ json: FIXTURE }));
      await page.goto(endpoint);
      await page.getByText("Metric changes are YoY").waitFor();
      const grid = page.getByRole("grid", { name: "Library" });
      assert.ok(await page.evaluate(NO_SCROLL), "Metrics view fits horizontally");
      assert.equal(await grid.getByText(/\bYoY\b/).count(), 0);
      assert.equal(await grid.getByRole("button", { name: /Show sources for/ }).count(), 0);
      assert.equal(await page.getByRole("button", { name: /Scroll columns/ }).count(), 0);
      const names = [/Northbridge/, /Alder/, /Gamma Regional/, /Delta/];
      const [aRow, bRow, gRow, dRow] = names.map((name) => grid.getByRole("row", { name }));
      const img = (r) => r.getByRole("img", { name: /^Secured lev/ });
      assert.equal(await img(aRow).getAttribute("data-tone"), "better");
      assert.equal(await img(bRow).getAttribute("data-tone"), "worse");
      const gapBtn = page.getByRole("button", { name: /Gamma Regional.*Secured lev: gap/ });
      await gapBtn.click();
      await assertPortalled(page.getByRole("dialog", { name: /^Gamma Regional/ }), "dialog");
      await page.keyboard.press("Escape");
      assert.equal(await page.getByRole("dialog").count(), 0);
      assert.equal(await gapBtn.evaluate((el) => el === document.activeElement), true);
      const shot = (k) => path.join(artifacts, `${channel}-dg-s4-${theme}-${width}-${k}.png`);
      await page.screenshot({ path: shot("m") });
      const sw = page.getByRole("group", { name: "Library table view" });
      const pressed = (n) => sw.getByRole("button", { name: n }).getAttribute("aria-pressed");
      assert.equal(await pressed("Credit metrics"), "true");
      assert.equal(await pressed("Status & schedule"), "false");
      await sw.hover(); // Park the pointer outside the grid.
      await sw.getByRole("button", { name: "Status & schedule" }).press("Enter");
      await page.getByRole("columnheader", { name: "Latest run" }).waitFor();
      assert.equal(await pressed("Status & schedule"), "true");
      assert.equal(await pressed("Credit metrics"), "false");
      assert.ok(await page.evaluate(NO_SCROLL, width <= 1280 ? "capped" : ""), "Status view fits");
      assert.equal(await aRow.getByText("30 September 2025").count(), 1);
      await aRow.getByTitle("Last good read of the RV book").waitFor();
      await aRow.getByRole("button", { name: /^Date qualified,/ }).waitFor();
      await aRow.getByRole("button", { name: /^Show source for the next event/ }).waitFor();
      if (width === 1024) {
        const heights = await Promise.all(
          [aRow, bRow, gRow, dRow].map((row) =>
            row.evaluate((el) => el.getBoundingClientRect().height),
          ),
        );
        assert.deepEqual(
          heights,
          [36, 36, 36, 36],
          "G-19 issuer rows match the Library scroll window",
        );
      }
      assert.equal(await aRow.getByText(/^(Delivered|Partial|Unverified)$/).count(), 0);
      assert.equal(await bRow.getByText("Partial").count(), 1);
      await gRow.getByRole("link", { name: /Gamma Regional/ }).waitFor();
      await gRow.getByText("Unverified", { exact: true }).waitFor();
      const labels = await dRow.getByText(/^No report /).allTextContents();
      assert.deepEqual(labels, ["No report yet", "No report published"]);
      assert.equal(await dRow.getByRole("link").count(), 0);
      const tip = page.getByRole("tooltip");
      const tipWith = (label) => tip.filter({ has: page.getByText(label, { exact: true }) });
      await aRow.locator('td:has(button[aria-label="Report: Delivered"])').focus();
      await assertPortalled(tipWith("Report: Delivered"), "tooltip");
      await page.screenshot({ path: shot("s") });
      await page.keyboard.press("Escape");
      await tip.waitFor({ state: "detached" });
      await sw.hover(); // Restore pointer modality before entering the tooltip trigger.
      await bRow.getByRole("button", { name: /Report: Partial/ }).hover();
      await assertPortalled(tipWith("Report: Partial"), "tooltip");
      if (width === 1024) {
        const pin = page.getByRole("button", { name: "Pin navigation" });
        await pin.click();
        assert.ok(await page.evaluate(NO_SCROLL, "pinned"), "Status fits the pinned 752px");
        await pin.click();
      }
      assert.deepEqual(errors, []);
    } finally {
      await page.close();
    }
  }
  for (const width of [1024, 1440]) {
    await checkWindowFocus({ context, endpoint, artifacts, channel, width });
  }
}
