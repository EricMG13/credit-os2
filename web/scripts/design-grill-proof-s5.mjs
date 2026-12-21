import assert from "node:assert/strict";
import path from "node:path";

const CASES = ["light", "dim", "dark"].flatMap((t) => [1440, 1280, 1024].map((w) => [t, w]));
const PACKS = [
  "Credit Overview",
  "Full Financials",
  "Market & RV",
  "Credit Scorecard",
  "Risk, Covenants & Posture",
];
const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const lev = (value) => ({ value, unit: "x", origin: "computed", cohort_key: CK });
const rt = (agency, symbol, date, watch = null) => ({ agency, symbol, date, watch });
const rts = {
  alpha: [rt("Moody's", "B1", "2025-02-28"), rt("S&P", "BB-", "2025-06-15", "Neg")],
  beta: [rt("Moody's", "B1", null), rt("Fitch", "B+", "Not stated")],
  gamma: [rt("S&P", "BBB", "2025-11-30")],
  delta: [rt("S&P", "B", "2025-10-15")],
  epsilon: [],
};
const metaByKey = {
  alpha: [13, "Strong OW", "4.5", "200", "-0.5", "500", "USD", null],
  beta: [14, "MW", "-1.5", "300", "-1.0", "400", "EUR", "2025-12-31"],
  gamma: [9, "Modest OW", "3.0", "400", "0.0", "600", "USD", null],
  delta: [15, "Modest UW", "2.2", "500", "0.5", "750", "USD", null],
  epsilon: [null, "Strong UW", "1.4", "600", "-1.5", "900", "USD", null],
};
const rows = [
  ["alpha", "Alpha Corp", "Technology", "2.0", "BB-", 2],
  ["beta", "Beta Holdings", "Energy", "3.0", "B+", 3],
  ["gamma", "Gamma Industrial", "Industrials", "4.0", "BBB", 1],
  ["delta", "Delta Logistics", "Technology", "5.0", "B", 4],
  ["epsilon", "Epsilon Systems", "Energy", "6.0", "NR", 5],
].map(([key, name, runSector, v, composite, creditScore]) => {
  const [ratingRank, finalRecommendation, cov, dm, d1m, size, currency, runAsOf] = metaByKey[key];
  return {
    key,
    name,
    runFolder: `dg-s5-${key}`,
    runState: "Delivered",
    runSector,
    composite,
    ratingRank,
    creditScore,
    status: "proposed",
    finalRecommendation,
    currency,
    sizeUnit: `${currency} millions`,
    runAsOf,
    cp1: { ratio: { net_debt_to_ebitda: lev(v), ebitda_to_cash_interest: lev(cov) } },
    rv: { mid_3y_dm: dm, Δ1M: d1m, Size: size },
    ratings: rts[key],
  };
});
const empties = Object.fromEntries(
  "currencies,instrumentCurrencies,ratingBuckets,pathways,portfolios,watchlists"
    .split(",")
    .map((k) => [k, []]),
);
const creditBands = { leverage: [5.5, 7] };
const sectors = ["Technology", "Energy", "Industrials"];
const taxonomy = { l1: sectors, l2: [], l3: [], subGroup: [], deskGroup: [] };
const mBase = { ...empties, totalCount: 5, rvLoaded: true, signalState: "ok", creditBands };
const mLists = { runStates: ["Delivered"], runSectors: sectors, periods: ["FY:2025-Q4"] };
const recReferences = [{ kind: "standing", key: "clo", label: "CLO" }];
const meta = { ...mBase, ...mLists, taxonomy, recReferences };
const band = { min: "2.0", q1: "3.0", median: "4.0", q3: "5.0", max: "6.0" };
const cohortStats = { count: 5, ...band, cohort_key: CK, excluded: [] };
const query = {
  rows,
  totalCount: 5,
  portfolioSummary: null,
  signalState: "ok",
  excludedCounts: { unverified: 0, preview: 0, missing: 0 },
  cohortStats,
  creditBands,
};
const instrumentTerms = {
  alpha: ["DG-S5 Alpha TLB", "USD", "2031-11-15"],
  beta: ["DG-S5 Beta term loan", "EUR", "2032-01-12"],
  gamma: ["DG-S5 Gamma term loan", "USD", "2033-06-18"],
  delta: ["DG-S5 Delta term loan", "USD", "2030-09-20"],
  epsilon: ["DG-S5 Epsilon term loan", "USD", "2034-03-01"],
};
const instrumentQuery = {
  ...query,
  rows: rows.map((row) => {
    const [loanName, currency, maturity] = instrumentTerms[row.key];
    return {
      ...row,
      issuerKey: row.key,
      key: `instrument:${row.key}`,
      currency,
      rv: { ...row.rv, "Loan Name": loanName, Maturity: maturity },
    };
  }),
};

async function checkInstrumentIdentity(page, table) {
  const identities = [
    ["Alpha Corp", "DG-S5 Alpha TLB · USD · 2031-11-15", "/report/dg-s5-alpha"],
    ["Beta Holdings", "DG-S5 Beta term loan · EUR · 2032-01-12", "/report/dg-s5-beta"],
    ["Gamma Industrial", "DG-S5 Gamma term loan · USD · 2033-06-18", "/report/dg-s5-gamma"],
    ["Delta Logistics", "DG-S5 Delta term loan · USD · 2030-09-20", "/report/dg-s5-delta"],
    ["Epsilon Systems", "DG-S5 Epsilon term loan · USD · 2034-03-01", "/report/dg-s5-epsilon"],
  ];
  for (const [borrower, caption, href] of identities) {
    const link = { name: borrower, exact: true };
    const row = table.getByRole("row").filter({ has: page.getByRole("link", link) });
    await row.getByText(caption, { exact: true }).waitFor();
    assert.equal(await row.count(), 1);
    assert.equal(await row.getByRole("link", link).getAttribute("href"), href);
    await row
      .getByRole("checkbox", { name: `Select ${borrower} · ${caption}`, exact: true })
      .waitFor();
  }
  assert.doesNotMatch(await table.innerText(), /instrument:(?:alpha|beta|gamma|delta|epsilon)/u);
  assert.equal(await table.locator('[title^="instrument:"]').count(), 0);
}

async function checkCompositeRatings(page, tbl, activeTab) {
  const headers = await tbl.getByRole("columnheader").allInnerTexts();
  const ratingIdx = headers.findIndex((text) => /Composite rating/.test(text));
  assert.ok(ratingIdx >= 0, "Composite rating column present");
  const cellAt = (name) =>
    tbl
      .getByRole("row", { name })
      .locator(':scope > [role="cell"], :scope > [role="rowheader"]')
      .nth(ratingIdx);
  const dual = cellAt(/Alpha Corp/);
  const dualText = await dual.innerText();
  assert.match(dualText, /BB-/);
  assert.match(dualText, /15 Jun 2025/);
  assert.doesNotMatch(dualText, /Moody's|S&P|B1|Neg/);
  const dualBtn = dual.getByRole("button", { name: /BB-.*15 Jun 2025/ });
  const lineBox = await dualBtn.boundingBox();
  assert.ok(lineBox && lineBox.height <= 36, "Single-line composite rating cell");
  await dualBtn.hover();
  const tip = page.getByRole("tooltip");
  await tip.waitFor();
  assert.equal(await tbl.getByRole("tooltip").count(), 0, "Tooltip is portalled");
  const tipText = await tip.innerText();
  assert.match(tipText, /Composite BB-/);
  assert.match(tipText, /Moody's.*B1.*28 Feb 2025/s);
  assert.match(tipText, /S&P.*BB-.*Watch Neg.*15 Jun 2025/s);
  await page.keyboard.press("Escape");
  await tip.waitFor({ state: "detached" });
  await activeTab.hover();

  const undated = cellAt(/Beta Holdings/);
  const undatedText = await undated.innerText();
  assert.match(undatedText, /B\+/);
  assert.doesNotMatch(undatedText, /31 Dec 2025|2025-12-31|Moody's|Fitch/);
  assert.match(await undated.locator(".sr-only").innerText(), /date not stated/i);

  const nr = cellAt(/Epsilon Systems/);
  assert.equal((await nr.innerText()).trim(), "–");
  assert.equal(await nr.getByRole("button").count(), 0);
}

async function checkToolbar(ws, tabs, mode, count, cols, disp, exp) {
  const controls = [tabs, mode, count, cols, disp, exp, ws];
  const boxes = await Promise.all(controls.map((locator) => locator.boundingBox()));
  const [tabBox, modeBox, countBox, columnsBox, displayBox, exportBox, workspaceBox] = boxes;
  assert.ok(tabBox && modeBox && tabBox.y + tabBox.height <= modeBox.y + 2);
  const rowCenter = modeBox.y + modeBox.height / 2;
  for (const box of [countBox, columnsBox, displayBox, exportBox]) {
    assert.ok(box && Math.abs(box.y + box.height / 2 - rowCenter) <= 1, "One toolbar row");
  }
  assert.ok(exportBox && workspaceBox);
  assert.ok(exportBox.x + exportBox.width <= workspaceBox.x + workspaceBox.width + 1);
  assert.ok(await exp.evaluate((b) => b.scrollWidth <= b.clientWidth + 1), "Export is unclipped");
}

async function checkWorkspace(ws) {
  const ok = await ws.evaluate((node) => {
    const q = (s) => node.querySelectorAll(`[aria-label="Screener table"] ${s}`).length;
    return {
      dots: q("[data-temperature]"),
      comp: /\bcomputed\b/i.test(node.innerText),
      pastels: q('[class*="bg-pastel-"]'),
      fit: document.documentElement.scrollWidth <= window.innerWidth,
    };
  });
  assert.deepEqual(ok, { dots: 0, comp: false, pastels: 0, fit: true });
  const help = await ws.locator("[title]:visible").evaluateAll((els) => els.map((el) => el.title));
  assert.doesNotMatch(help.join("\n"), /\bcomputed\b/i);
}

async function checkPopoverStack(trigger) {
  const actual = await trigger.evaluate((button) => {
    const panel = document.getElementById(button.getAttribute("aria-controls"));
    const bar = button.closest("section").querySelector('[aria-label="Selection actions"]');
    const panelRect = panel.getBoundingClientRect();
    const barRect = bar.getBoundingClientRect();
    const left = Math.max(panelRect.left, barRect.left);
    const right = Math.min(panelRect.right, barRect.right);
    const top = Math.max(panelRect.top, barRect.top);
    const bottom = Math.min(panelRect.bottom, barRect.bottom);
    const hit = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
    return {
      popup: getComputedStyle(panel).zIndex,
      selection: getComputedStyle(bar).zIndex,
      receivesPointer: left < right && top < bottom && panel.contains(hit),
    };
  });
  assert.deepEqual(actual, { popup: "40", selection: "20", receivesPointer: true });
}

export async function checkDesignGrillS5(context, { endpoint, artifacts, channel }) {
  const reply = (data) => ({ schemaVersion: 2, snapshotRevision: "dg-s5", warnings: [], data });
  for (const [theme, w] of CASES) {
    const page = await context.newPage();
    try {
      await page.setViewportSize({ width: w, height: 900 });
      await page.addInitScript((v) => localStorage.setItem("credit-os:theme", v), theme);
      let queryCalls = 0;
      await page.route("**/connected/coverage/meta", (r) => r.fulfill({ json: reply(meta) }));
      await page.route("**/connected/coverage/query", (r) => {
        queryCalls += 1;
        const data = r.request().postDataJSON().mode === "instruments" ? instrumentQuery : query;
        return r.fulfill({ json: reply(data) });
      });
      const url = new URL("/coverage", endpoint);
      url.searchParams.set("lens", "screener");
      await page.goto(url.href);
      await page.locator(`html[data-theme="${theme}"]`).waitFor();
      const ws = page.getByRole("region", { name: "Screener workspace", exact: true });
      const tbl = ws.getByRole("table", { name: "Screener table", exact: true });
      await tbl.getByRole("row", { name: /Alpha Corp/ }).waitFor();
      assert.equal(
        await tbl.getByRole("link", { name: "Alpha Corp", exact: true }).getAttribute("href"),
        "/report/dg-s5-alpha",
      );
      const tabs = ws.getByRole("tablist", { name: "Column packs" });
      const activeTab = tabs.getByRole("tab", { name: PACKS[0], exact: true });
      assert.equal(await tabs.getByRole("tab").count(), 5);
      assert.equal(await activeTab.getAttribute("aria-selected"), "true");
      await ws.getByText("5 issuers", { exact: true }).waitFor();
      const baseTabBox = await tabs.boundingBox();
      assert.ok(baseTabBox && baseTabBox.height >= 32, "Tab strip meets 32 px height");
      const mode = ws.getByRole("group", { name: "Screener mode" });
      const issuers = mode.getByRole("button", { name: "Issuers" });
      assert.equal(await issuers.getAttribute("aria-pressed"), "true");
      const cols = ws.getByRole("button", { name: /^Columns \d+$/ });
      assert.equal(await ws.getByRole("button", { name: "Display", exact: true }).count(), 0);
      const heat = ws.getByRole("button", { name: "Heatmap", exact: true });
      const exp = ws.getByRole("button", { name: "Export CSV", exact: true });
      await page.evaluate(() => document.fonts.ready);
      const shot = (s) => path.join(artifacts, `${channel}-dg-s5-${theme}-${w}${s}.png`);
      await page.screenshot({ path: shot(""), fullPage: true });
      for (const label of ["Issuers", "Instruments"]) {
        const button = mode.getByRole("button", { name: label, exact: true });
        await button.click();
        assert.equal(await button.getAttribute("aria-pressed"), "true");
        const count = ws.getByText(`5 ${label.toLowerCase()}`, { exact: true });
        await count.waitFor();
        if (label === "Instruments") await checkInstrumentIdentity(page, tbl);
        await exp.and(page.locator(":enabled")).waitFor();
        const beforePackQueries = queryCalls;
        for (const pack of PACKS) {
          const tab = tabs.getByRole("tab", { name: pack, exact: true });
          await tab.click();
          assert.equal(await tab.getAttribute("aria-selected"), "true");
          assert.equal(await page.getByText("Updating view…").count(), 0);
          assert.equal(queryCalls, beforePackQueries, "Pack switch does not refetch");
          const tabBox = await tabs.boundingBox();
          assert.ok(tabBox && Math.abs(tabBox.y - baseTabBox.y) <= 1, "Tab strip Y stays steady");
          await exp.and(page.locator(":enabled")).waitFor();
          await page.evaluate(() => document.fonts.ready);
          await checkToolbar(ws, tabs, mode, count, cols, heat, exp);
          await checkWorkspace(ws);
          for (const trigger of [cols, heat]) {
            await trigger.click();
            assert.equal(await trigger.getAttribute("aria-expanded"), "true");
            await checkWorkspace(ws);
            await page.keyboard.press("Escape");
          }
        }
      }
      if (theme !== "light" || w !== 1440) continue;
      await issuers.click();
      await ws.getByText("5 issuers", { exact: true }).waitFor();
      await exp.and(page.locator(":enabled")).waitFor();
      await activeTab.click();
      await checkCompositeRatings(page, tbl, activeTab);
      await tbl.getByRole("checkbox", { name: "Select Alpha Corp", exact: true }).click();
      await cols.click();
      await checkPopoverStack(cols);
      await ws.getByRole("checkbox", { name: "Currency" }).click();
      await ws.getByRole("button", { name: "Columns 10", exact: true }).waitFor();
      assert.equal(await tabs.getByRole("tab", { selected: true }).count(), 0);
      await page.keyboard.press("Escape");
      await heat.click();
      await checkPopoverStack(heat);
      assert.equal(await page.getByRole("switch", { name: "Sparklines" }).count(), 0);
      assert.equal(await page.getByRole("switch", { name: "Pastel Shading" }).count(), 0);
      const group = ws.getByRole("radiogroup", { name: "Heatmap shading" });
      await group.getByRole("radio", { name: /^Off/ }).waitFor();
      await group.getByRole("radio", { name: /^Collective/ }).waitFor();
      await group.getByRole("radio", { name: /^Relative/ }).click();
      const activeHeat = ws.getByRole("button", { name: "Heatmap · Relative", exact: true });
      await activeHeat.waitFor();
      assert.equal(await activeHeat.getAttribute("aria-expanded"), "false");
      assert.equal(await activeHeat.evaluate((n) => n === document.activeElement), true);
      const legend = ws.getByRole("region", { name: "Heatmap legend" });
      assert.match(await legend.innerText(), /Relative · 5 issuers in current view/);
      await tbl.locator('[data-heatmap="div-2"]').first().waitFor();
      assert.ok((await tbl.locator('[data-heatmap="div--2"]').count()) >= 1);
      assert.ok((await tbl.locator('[data-heatmap="seq-3"]').count()) >= 1);
      assert.doesNotMatch(await ws.innerText(), /\bcomputed\b/i);
      const titled = ws.locator("[title]:visible");
      const titles = await titled.evaluateAll((els) => els.map((e) => e.title));
      assert.doesNotMatch(titles.join("\n"), /\bcomputed\b/i);
      const panelId = await activeHeat.getAttribute("aria-controls");
      assert.ok(panelId);
      await page.locator(`[id=${JSON.stringify(panelId)}]`).waitFor({ state: "hidden" });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({ path: shot("-heatmap"), fullPage: true });
      await tbl.getByRole("checkbox", { name: "Select Beta Holdings", exact: true }).click();
      await tbl.getByRole("checkbox", { name: "Select Gamma Industrial", exact: true }).click();
      assert.match(await legend.innerText(), /Relative · 3 selected issuers/);
      const deltaRow = tbl.getByRole("row", { name: /Delta Logistics/ });
      assert.equal(await deltaRow.locator("[data-heatmap]").count(), 0);
      const hdr = await tbl.getByRole("columnheader").allInnerTexts();
      const [ni, ii] = [/Net leverage/, /Interest coverage/].map((re) =>
        hdr.findIndex((t) => re.test(t)),
      );
      assert.ok(ni >= 2 && ii >= 2);
      const colCell = (n, idx) =>
        tbl.getByRole("row", { name: n }).locator('[role="cell"]').nth(idx - 1);
      for (const [n, s] of Object.entries({ Alpha: "div-2", Beta: "div-0", Gamma: "div--2" }))
        assert.equal(await colCell(new RegExp(n), ni).getAttribute("data-heatmap"), s);
      assert.match((await colCell(/Alpha Corp/, ni).getAttribute("title")) ?? "", /^Rank 1 of 3/);
      const betaCov = colCell(/Beta Holdings/, ii);
      assert.match(await betaCov.innerText(), /\(1\.50x\)/);
      assert.equal(await betaCov.getAttribute("data-heatmap"), null);
      const beforeCol = queryCalls;
      await activeHeat.click();
      await group.getByRole("radio", { name: /^Collective/ }).click();
      const colHeat = ws.getByRole("button", { name: "Heatmap · Collective", exact: true });
      await colHeat.waitFor();
      assert.equal(queryCalls, beforeCol, "Unfiltered Collective does not refetch");
      assert.match(await legend.innerText(), /Collective · 5 issuers across coverage/);
      assert.equal(await colCell(/Alpha Corp/, ni).getAttribute("data-heatmap"), "div-2");
      assert.equal(await colCell(/Beta Holdings/, ii).getAttribute("data-heatmap"), null);
      assert.doesNotMatch(await ws.innerText(), /\bcomputed\b/i);
      const colTitles = await ws
        .locator("[title]:visible")
        .evaluateAll((els) => els.map((e) => e.title));
      assert.doesNotMatch(colTitles.join("\n"), /\bcomputed\b/i);
      await tabs.getByRole("tab", { name: "Market & RV", exact: true }).click();
      await tbl.getByRole("columnheader", { name: /^Size$/ }).waitFor();
      const rvHdr = await tbl.getByRole("columnheader").allInnerTexts();
      const si = rvHdr.findIndex((t) => /^Size$/.test(t.trim()));
      assert.ok(si >= 2);
      assert.equal(await colCell(/Alpha Corp/, si).getAttribute("data-heatmap"), null);
      assert.equal(queryCalls, beforeCol, "Pack switch in Collective does not refetch");
    } finally {
      await page.close();
    }
  }
}
