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

function readableTextLines(nodes) {
  for (const node of nodes) {
    const style = getComputedStyle(node);
    if (style.visibility !== "visible" || Number(style.opacity) === 0) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rects = [...range.getClientRects()].filter((rect) => rect.width > 0 && rect.height > 0);
    if (!rects.length) continue;
    let left = 0;
    let right = innerWidth;
    let top = 0;
    let bottom = innerHeight;
    for (let parent = node; parent; parent = parent.parentElement) {
      const overflow = getComputedStyle(parent);
      const box = parent.getBoundingClientRect();
      if (overflow.overflowX !== "visible") {
        left = Math.max(left, box.left);
        right = Math.min(right, box.right);
      }
      if (overflow.overflowY !== "visible") {
        top = Math.max(top, box.top);
        bottom = Math.min(bottom, box.bottom);
      }
    }
    if (
      rects.every(
        (rect) =>
          rect.left >= left - 1 &&
          rect.right <= right + 1 &&
          rect.top >= top - 1 &&
          rect.bottom <= bottom + 1,
      )
    ) {
      return new Set(rects.map((rect) => Math.round(rect.top))).size;
    }
  }
  return 0;
}

async function focusLibraryIssuer(page, grid, row, link, description) {
  const containsFocus = (locator) =>
    locator.evaluate((node) => node.contains(window.document.activeElement));
  for (let step = 0; step < 3 && !(await containsFocus(grid)); step += 1) {
    await page.keyboard.press("Tab");
  }
  assert.ok(await containsFocus(grid), `${description}: Tab must enter the Library grid`);

  // Library's Home handler focuses the first drawn row on the next frame.
  await page.keyboard.press("Home");
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(resolve)));
  const rowCount = await grid.getByRole("row").count();
  for (let step = 0; step < rowCount && !(await containsFocus(row)); step += 1) {
    await page.keyboard.press("ArrowDown");
  }
  assert.ok(await containsFocus(row), `${description}: ArrowDown must reach the issuer row`);

  // React Aria's default arrow navigation moves through the controls in the Issuer cell.
  const isFocused = () => link.evaluate((node) => node === window.document.activeElement);
  for (let step = 0; step < 3 && !(await isFocused()); step += 1) {
    await page.keyboard.press("ArrowRight");
  }
  assert.ok(await isFocused(), `${description}: ArrowRight must reach the issuer link`);
}

async function waitForReadableName(page, text) {
  // The clipped-link tooltip waits one frame before mounting and may still be positioning.
  for (let frame = 0; frame < 12; frame += 1) {
    const lines = await text.evaluateAll(readableTextLines);
    if (lines > 0) return lines;
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(resolve)));
  }
  return text.evaluateAll(readableTextLines);
}

export async function checkLibraryNames({ context, endpoint, artifacts, channel, surface }) {
  const pair = [
    ["r-alpha", "Northbridge Services International Holdings First Lien plc"],
    ["r-beta", "Northbridge Services International Holdings Second Lien plc"],
  ];
  const names = new Map(pair);
  const real = FIXTURE.catalogue.real.map((entry) => {
    const name = names.get(entry.id);
    return name ? { ...entry, name, issuer: name } : entry;
  });
  const documentName =
    "Ridge_2025_Annual_Report_with_Audited_Consolidated_Financial_Statements_and_Schedules.pdf";
  const evidenceUrl = "/report/run-ridge#evidence";
  const document = {
    issuerName: "Kestrel Ridge",
    documentName,
    source: "SEC EDGAR",
    issuerKey: "ridge-key",
    runFolder: "run-ridge",
    documentType: "pdf",
    runAsOf: "2026-11-20",
    date: "2026-11-01",
    evidenceUrl,
  };
  for (const [theme, width] of CASES.filter(([, width]) => width !== 1280)) {
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
      await page.route("**/connected/library", (route) =>
        route.fulfill({ json: { ...FIXTURE, catalogue: { real } } }),
      );
      await page.route("**/connected/library/evidence", (route) =>
        route.fulfill({ json: { totalCount: 1, documents: [document] } }),
      );
      const url = new URL(surface === "issuers" ? "/" : "/?tab=evidence", endpoint);
      await page.goto(url.href);
      await page.locator(`html[data-theme="${theme}"]`).waitFor();
      await page.evaluate(() => window.document.fonts.ready);

      if (surface === "issuers") {
        const grid = page.getByRole("grid", { name: "Library", exact: true });
        const views = page.getByRole("group", { name: "Library table view" });
        await views.getByRole("button", { name: "Credit metrics", exact: true }).waitFor();
        for (const view of ["Credit metrics", "Status & schedule"]) {
          const control = views.getByRole("button", { name: view, exact: true });
          for (const [folder, name] of pair) {
            await control.press("Enter");
            const description = `${view} · ${theme} · ${width}px: ${name}`;
            const locator = { name, exact: true };
            const link = grid.getByRole("link", locator);
            const row = grid.getByRole("row").filter({ has: page.getByRole("link", locator) });
            const href = `/report/${folder}`;
            assert.equal(await link.getAttribute("href"), href);
            assert.equal(await link.count(), 1);
            assert.equal(await grid.locator(`a[href=${JSON.stringify(href)}]`).count(), 1);
            await focusLibraryIssuer(page, grid, row, link, description);
            const text = page.getByText(name, { exact: true });
            assert.ok(
              (await waitForReadableName(page, text)) > 0,
              `${description} must be readable with its link focused`,
            );
            assert.ok(
              await link.evaluate((node) => node === window.document.activeElement),
              `${description}: the issuer link must retain keyboard focus during the reveal`,
            );
          }
        }
      } else {
        const table = page.getByRole("region", { name: "Evidence hub table" });
        const link = table.getByRole("link", { name: documentName, exact: true });
        assert.equal(await link.getAttribute("href"), evidenceUrl);
        await link.focus();
        assert.equal(await link.evaluate((el) => el === window.document.activeElement), true);
        const text = link.getByText(documentName, { exact: true }).or(link);
        assert.ok(
          (await text.evaluateAll(readableTextLines)) > 1,
          `${theme} · ${width}px: filename must wrap without clipping`,
        );
      }
    } finally {
      await page.screenshot({
        path: path.join(artifacts, `${channel}-u12-${surface}-${theme}-${width}.png`),
      });
      await page.close();
    }
  }
}
