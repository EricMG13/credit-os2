// Browser probe for the Library page at 300 issuers (K6).
// Usage: node library-probe.cjs --base <url> --out <dir> [--themes light,dark,dim|none]
// Applies library-300.fixture.cjs through route "**/connected/**", as check-render.cjs does.
// Writes one JSON line per (width, theme) to <out>/probe.jsonl; exits 1 on any failed assertion.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const fixture = require("./library-300.fixture.cjs");

// pinned from the T6b page, 2026-12-02 (web/src/pages/connected/libraryTable/LibraryTable.tsx).
// Scroll box div[role=region][aria-label=Library][tabindex=0]; inside it table[role=grid]
// [aria-label=Library] with aria-rowcount = display rows + 1; header row thead tr (aria-rowindex 1);
// issuer rows tbody tr.group (36 px, first td the rowheader); group header / runs rows are
// tbody tr.h-auto holding [data-full-row=group] / [data-full-row=runs]. Cells in order: Issuer,
// Sector L1, Sector L2, Report, Total lev, Secured lev, Net lev, Int cover, Rating, Next event, Open.
const SELECTORS = {
  box: 'div[role="region"][aria-label="Library"][tabindex="0"]',
  table: 'table[role="grid"][aria-label="Library"]',
  headerRow: "thead tr",
  // The header row itself is position:static (it scrolls away); its th cells are the sticky ones
  // (position:sticky, top at the box top), so (c) measures them.
  headerCell: "thead th",
  bodyRow: "tbody tr",
  gridCell: "td",
  dataRow: "tbody tr.group",
};

const CAP = 1000;
const WIDTHS = [1440, 1280, 1024];

function options(argv) {
  const found = { themes: ["light", "dark", "dim"] };
  for (let i = 0; i < argv.length && i < CAP; i += 1) {
    if (argv[i] === "--base") found.base = argv[(i += 1)];
    else if (argv[i] === "--out") found.out = argv[(i += 1)];
    else if (argv[i] === "--themes") {
      const v = argv[(i += 1)];
      found.themes = v === "none" ? [null] : v.split(",");
    }
  }
  if (!found.base || !found.out) {
    console.error("usage: library-probe.cjs --base <url> --out <dir> [--themes light,dark,dim|none]");
    process.exit(2);
  }
  return found;
}

// THEME SWITCH: as check-render.cjs --theme does, the choice is stored under localStorage
// "credit-os:theme" before the page loads; the page then sets <html data-theme>. Called before
// page.goto, then verified after load by checkTheme.
async function applyTheme(page, theme) {
  if (theme === null) return;
  if (!["light", "dark", "dim"].includes(theme)) throw new Error(`unknown theme "${theme}"`);
  await page.context().addInitScript((value) => window.localStorage.setItem("credit-os:theme", value), theme);
}

async function checkTheme(page, theme, failures) {
  if (theme === null) return;
  const measured = await page.evaluate(() => document.documentElement.dataset.theme ?? "none");
  if (measured !== theme) failures.push(`wrong theme: measured ${measured}, asked for ${theme}`);
}

// Every row query runs inside the scroll box.
const boxLocator = (page) => page.locator(SELECTORS.box);

async function rowCount(page) {
  return boxLocator(page).locator(SELECTORS.bodyRow).count();
}

async function setScroll(page, where) {
  await boxLocator(page).evaluate((box, at) => {
    const max = box.scrollHeight - box.clientHeight;
    box.scrollTop = at === "top" ? 0 : at === "middle" ? Math.floor(max / 2) : max;
  }, where);
  await page.waitForTimeout(250);
}

async function drawn300(page) {
  return boxLocator(page).evaluate(
    (box, sel) =>
      [...box.querySelectorAll(sel)].some((r) => /Issuer 300/.test(r.textContent || "")),
    SELECTORS.bodyRow,
  );
}

async function focused300(page) {
  return page.evaluate(() => {
    const el = document.activeElement;
    const row = el && el.closest ? el.closest("tr") : null;
    return Boolean(row && /Issuer 300/.test(row.textContent || ""));
  });
}

async function probe(browser, base, width, theme, failures) {
  const context = await browser.newContext({
    viewport: { width, height: 900 },
    deviceScaleFactor: 1,
  });
  try {
    const page = await context.newPage();
    page.on("pageerror", (e) => failures.push(`page error: ${String(e).slice(0, 200)}`));
    await page.route("**/connected/**", async (route) => {
      const response = await route.fetch();
      if (!(response.headers()["content-type"] || "").includes("json")) {
        return route.fulfill({ response });
      }
      const json = fixture(route.request().url(), await response.json());
      return route.fulfill({ response, json });
    });
    await applyTheme(page, theme);
    await page.goto(`${base.replace(/\/$/, "")}/library`);
    const box = boxLocator(page);
    await box.waitFor({ timeout: 15000 });
    await box.locator(SELECTORS.bodyRow).first().waitFor({ timeout: 15000 });
    await page.waitForTimeout(500);
    await checkTheme(page, theme, failures);
    const result = {
      width,
      theme: theme ?? "none",
      satisfiesK6: theme !== null,
      rows: {},
      failures,
    };

    // (a) drawn rows stay under 60 at top, middle and bottom.
    for (const where of ["top", "middle", "bottom"]) {
      await setScroll(page, where);
      const n = await rowCount(page);
      result.rows[where] = n;
      if (!(n < 60)) failures.push(`(a) ${where}: ${n} body rows drawn, need < 60`);
    }

    // (b1) box focused, End -> Issuer 300 drawn.
    await setScroll(page, "top");
    await box.focus();
    await page.keyboard.press("End");
    await page.waitForTimeout(300);
    result.endDrawn = await drawn300(page);
    if (!result.endDrawn) failures.push("(b) End on the focused box did not draw Issuer 300");

    // (b2) from a focused grid cell, End then PageDown (<= 20) -> Issuer 300 focused.
    await setScroll(page, "top");
    const cell = box.locator(SELECTORS.dataRow).locator(SELECTORS.gridCell).first();
    if ((await cell.count()) === 0) {
      failures.push("(b) no focusable grid cell found in the body");
    } else {
      await cell.focus();
      await page.keyboard.press("End");
      await page.waitForTimeout(300);
      let presses = 0;
      while (!(await focused300(page)) && presses < 20 && presses < CAP) {
        await page.keyboard.press("PageDown");
        presses += 1;
        await page.waitForTimeout(150);
      }
      result.pageDowns = presses; // 0 means End alone sufficed
      result.cellFocus300 = await focused300(page);
      if (!result.cellFocus300)
        failures.push(`(b) Issuer 300 not focused after End + ${presses} PageDown`);
    }

    // (c) after scrolling 3,000 px the header row top equals the box top (+-1).
    await box.evaluate((el) => {
      el.scrollTop = 3000;
    });
    await page.waitForTimeout(250);
    const tops = await box.evaluate((el, sel) => {
      const tops = [...el.querySelectorAll(sel)].slice(0, 1000).map((c) => c.getBoundingClientRect().top);
      return {
        box: el.getBoundingClientRect().top,
        head: tops.length ? tops.reduce((a, b) => (Math.abs(b - el.getBoundingClientRect().top) > Math.abs(a - el.getBoundingClientRect().top) ? b : a)) : null,
      };
    }, SELECTORS.headerCell);
    result.headerTop = tops;
    if (tops.head === null || Math.abs(tops.head - tops.box) > 1) {
      failures.push(`(c) header top ${tops.head} vs box top ${tops.box}`);
    }

    // (d) issuer rows (tbody tr.group; group headers and runs rows are tr.h-auto) are 36 px.
    const heights = await box.evaluate(
      (el, sel) =>
        [...el.querySelectorAll(sel)]
          .slice(0, 1000)
          .map((r) => r.getBoundingClientRect().height)
          .slice(0, 5),
      SELECTORS.dataRow,
    );
    result.dataRowHeights = heights;
    if (heights.length === 0) failures.push("(d) no issuer row found to measure");
    else if (heights.some((h) => Math.abs(h - 36) > 0.5))
      failures.push(`(d) issuer row heights ${heights.join(",")}, need 36`);

    return result;
  } finally {
    await context.close();
  }
}

(async () => {
  const found = options(process.argv.slice(2));
  fs.mkdirSync(found.out, { recursive: true });
  const lines = [];
  const browser = await chromium.launch();
  let failed = 0;
  try {
    for (const width of WIDTHS) {
      for (const theme of found.themes) {
        const failures = [];
        let result;
        try {
          result = await probe(browser, found.base, width, theme, failures);
        } catch (error) {
          failures.push(String(error.message || error));
          result = { width, theme: theme ?? "none", satisfiesK6: theme !== null, failures };
        }
        failed += failures.length;
        lines.push(JSON.stringify(result));
        console.log(
          `${failures.length ? "FAIL" : "ok  "} @${width} ${theme ?? "none"}${theme === null ? " (satisfiesK6: false)" : ""}`,
        );
        for (const f of failures) console.log(`       ${f}`);
      }
    }
  } finally {
    fs.writeFileSync(path.join(found.out, "probe.jsonl"), lines.join("\n") + "\n");
    await browser.close();
  }
  console.log(failed ? `${failed} failures` : "no failures");
  process.exit(failed ? 1 : 0);
})();
