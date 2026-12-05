// S6-B0c answer key K1-B: the Coverage grid in a real browser (Chromium via Playwright).
// Source: .superpowers/sdd/s6-coverage/phase-b-s2-plan.md section 6, "K1-B", with the appended
// rulings (S6-Q26: the T5-L1 items 4 and 5 target B1b, which waits for L-S2a's DataTable fix;
// M3/L3: the temperature dot's trigger). The controller's key: an implementer never edits it.
//
// Run (from the repo root; no provider, no paid run):
//   1. build the app:      (cd web && CREDIT_OS_OUT_DIR=/tmp/cov-dist node scripts/build.mjs)
//   2. serve it (synthetic, network-disabled proof service on an EMPTY root, path <= 80 chars):
//        PYTHONPATH=src:. .venv/bin/python -m proof.serve --root /tmp/cov-root --web /tmp/cov-dist --port 8792
//      (from the repo root; see docs/design/preview/README.md)
//   3. run the key:        PREVIEW_ORIGIN=http://127.0.0.1:8792 node docs/design/preview/coverage-grid-browser.answerKey.mjs
// Exit 0: every item passed at 1440, 1280 and 1024 x 900. Exit 1: one `FAIL` line per failure.
//
// The Coverage reply is replaced by docs/design/preview/coverage-fixture.cjs. Only roles and table
// structure are used (region "Coverage grid", columnheader, row, a row's children), so the key
// runs on R16's grid and on the new one. Every failure is recorded and printed, never swallowed.
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = createRequire(
  new URL("../../../web/package.json", import.meta.url),
)("playwright");
const { reply } = require("./coverage-fixture.cjs");

const ORIGIN = process.env.PREVIEW_ORIGIN ?? "http://127.0.0.1:8765";
const WIDTHS = [1440, 1280, 1024];
const failures = [];
const fail = (width, item, message) => {
  failures.push(`FAIL ${String(width)}px item ${item}: ${message}`);
};
const near = (a, b, tol = 0.5) => Math.abs(a - b) <= tol;

/** Runs one item; a thrown error (a missing element, a timeout) is that item's failure. */
async function item(width, id, body) {
  try {
    await body();
  } catch (error) {
    fail(
      width,
      id,
      `threw: ${error instanceof Error ? error.message.split("\n")[0] : String(error)}`,
    );
  }
}

async function openPage(browser, width) {
  const context = await browser.newContext({
    viewport: { width, height: 900 },
    deviceScaleFactor: 1,
  });
  const page = await context.newPage();
  page.setDefaultTimeout(4000);
  await page.route("**/connected/coverage", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: reply(await response.json()) });
  });
  await page.goto(`${ORIGIN}/coverage`);
  await page.getByRole("heading", { name: "Coverage", exact: true }).waitFor();
  const box = page.getByRole("region", { name: "Coverage grid" });
  await box.waitFor({ timeout: 10000 });
  // Every column on, through the "Columns" chooser.
  // Flake cause (S6-B7-K2, B7 re-review): the NavigationRail hover reflow. The pointer starts over
  // the rail, which expands to 240 px; leaving it reflows the page mid-click and drops the
  // uncontrolled <details> chooser's open state. A summary click that landed then left the options
  // present but not visible, so `check()` waited out its timeout (~1 run in 4, a random width).
  // The fix is routed to S1 as L-S1f. The setup therefore waits for the real condition, "the
  // chooser is open", before each toggle, and reopens it when it was closed under us.
  const chooser = page.locator("details", {
    has: page.locator("summary", { hasText: /^Columns$/ }),
  });
  const ensureOpen = async () => {
    for (let attempt = 0; attempt < 5; attempt += 1) {
      if (await chooser.evaluate((d) => d.open)) return;
      await chooser.locator("summary").click();
      await page.waitForTimeout(100); // let a late re-creation of the card land before judging
    }
    await page.waitForFunction((el) => el.open, await chooser.elementHandle(), {
      timeout: 2000,
    });
  };
  await ensureOpen();
  const count = await chooser.locator("input[type=checkbox]").count();
  for (let i = 0; i < count; i += 1) {
    await ensureOpen();
    const one = chooser.locator("input[type=checkbox]").nth(i);
    if (!(await one.isChecked())) await one.check({ timeout: 4000 });
  }
  await ensureOpen();
  await chooser.locator("summary").click();
  return { context, page, box };
}

/** Geometry the items read, in page coordinates. */
const measure = (box) =>
  box.evaluate((e) => {
    const b = e.getBoundingClientRect();
    const innerLeft = b.left + e.clientLeft;
    const innerTop = b.top + e.clientTop;
    const rows = [...e.querySelectorAll('tr, [role="row"]')];
    const isHead = (r) => !!r.querySelector('th, [role="columnheader"]');
    const head = rows.find(isHead);
    const first = e.querySelector('th, [role="columnheader"]');
    const firstCell = (r) => r.children[0].getBoundingClientRect();
    const body = rows.filter((r) => !isHead(r));
    return {
      scrollLeft: e.scrollLeft,
      scrollTop: e.scrollTop,
      scrollWidth: e.scrollWidth,
      clientWidth: e.clientWidth,
      innerLeft,
      innerTop,
      innerRight: innerLeft + e.clientWidth,
      headRowHeight: head ? head.getBoundingClientRect().height : null,
      headRowTop: head ? head.getBoundingClientRect().top : null,
      firstHeadLeft: first ? first.getBoundingClientRect().left : null,
      firstHeadRight: first ? first.getBoundingClientRect().right : null,
      bodyHeights: body.map((r) => r.getBoundingClientRect().height),
      bodyFirstLefts: body.map((r) => firstCell(r).left),
    };
  });

/** What holds focus now, as the items need it. */
const focusState = (box) =>
  box.evaluate((e) => {
    const a = document.activeElement;
    const r = a.getBoundingClientRect();
    const cell = a.closest(
      'td, th, [role="gridcell"], [role="columnheader"], [role="rowheader"]',
    );
    const index =
      cell && cell.parentElement
        ? [...cell.parentElement.children].indexOf(cell)
        : -1;
    const head = e
      .querySelector('th, [role="columnheader"]')
      .getBoundingClientRect();
    const tag = a.tagName.toLowerCase();
    const role = a.getAttribute("role");
    return {
      text: (a.textContent ?? "").trim().slice(0, 30),
      isBox: a === e,
      outside: !e.contains(a),
      rowOrTable:
        tag === "tr" ||
        tag === "table" ||
        role === "row" ||
        role === "grid" ||
        role === "table",
      cellIndex: index,
      left: r.left,
      right: r.right,
      pinRight: head.right,
      innerRight: e.getBoundingClientRect().left + e.clientLeft + e.clientWidth,
      scrollLeft: e.scrollLeft,
    };
  });

const press = async (page, key, times, gap = 16) => {
  for (let i = 0; i < times; i += 1) {
    await page.keyboard.press(key);
    await page.waitForTimeout(gap);
  }
};

async function resetFocus(box) {
  await box.evaluate((e) => {
    e.scrollLeft = 0;
    e.scrollTop = 0;
  });
  await box.page().waitForTimeout(200);
  await box.focus();
}

/**
 * ArrowRight then Tab back to back; the measured ArrowRight→Tab gap must be ≤ 16 ms (lead's
 * T5-L1 rule), else the run fails as not exercised.
 */
const arrowThenTab = async (page, width, id) => {
  const t0 = performance.now();
  await page.keyboard.press("ArrowRight");
  const t1 = performance.now();
  await page.keyboard.press("Tab");
  const gap = t1 - t0;
  if (gap > 16)
    fail(
      width,
      id,
      `T5-L1 race not exercised: ArrowRight→Tab gap ${gap.toFixed(1)} ms > 16 ms`,
    );
};

/** Item 4's pass rule. The box itself is not a hidden cell, so it passes. */
const clearOfPin = (s) =>
  s.outside || s.rowOrTable || s.cellIndex === 0 || s.left >= s.pinRight - 0.5;

async function pinAt(width, box, label) {
  const m = await measure(box);
  if (!(m.scrollLeft > 0))
    return fail(
      width,
      "3",
      `${label}: the box did not scroll sideways (scrollLeft ${String(m.scrollLeft)})`,
    );
  if (!near(m.firstHeadLeft, m.innerLeft))
    fail(
      width,
      "3",
      `${label}: first columnheader left ${String(m.firstHeadLeft)} != box inner left ${String(m.innerLeft)}`,
    );
  const bad = m.bodyFirstLefts.filter((l) => !near(l, m.innerLeft));
  if (bad.length > 0)
    fail(
      width,
      "3",
      `${label}: ${String(bad.length)} row first cells off the box inner left ${String(m.innerLeft)} (e.g. ${String(bad[0])})`,
    );
}

async function checkWidth(browser, width) {
  const { context, page, box } = await openPage(browser, width);
  try {
    await item(width, "1", async () => {
      const m = await measure(box);
      if (!(m.scrollWidth > m.clientWidth))
        fail(
          width,
          "1",
          `box does not scroll sideways (scrollWidth ${String(m.scrollWidth)} <= clientWidth ${String(m.clientWidth)})`,
        );
    });

    await item(width, "2", async () => {
      const m = await measure(box);
      if (m.bodyHeights.length !== 10)
        fail(
          width,
          "2",
          `expected 10 body rows (issuers a..j), found ${String(m.bodyHeights.length)}`,
        );
      const bad = m.bodyHeights.filter((h) => !near(h, 32));
      if (bad.length > 0)
        fail(
          width,
          "2",
          `${String(bad.length)} of ${String(m.bodyHeights.length)} body rows are not 32 px high (first: ${String(bad[0])})`,
        );
      if (m.headRowHeight === null || !near(m.headRowHeight, 40))
        fail(
          width,
          "2",
          `header row is ${String(m.headRowHeight)} px high, not 40`,
        );
    });

    await item(width, "2a", async () => {
      // S-M1: agency cells never wrap (every column is on, so the Moody's column is shown).
      const r = await box.evaluate((e) => {
        const rows = [...e.querySelectorAll('tr, [role="row"]')].filter(
          (x) => !x.querySelector('th, [role="columnheader"]'),
        );
        const heads = [...e.querySelectorAll('th, [role="columnheader"]')].map(
          (h) => (h.textContent ?? "").trim(),
        );
        const col = heads.findIndex((t) => /moody/i.test(t));
        if (col < 0) return { col, bad: [] };
        const bad = rows.flatMap((row) => {
          const cell = row.children[col];
          const h = cell.getBoundingClientRect().height;
          const rh = row.getBoundingClientRect().height;
          return h <= rh + 0.5 ? [] : [h];
        });
        return { col, bad };
      });
      if (r.col < 0) fail(width, "2a", "no Moody's column header found");
      else if (r.bad.length > 0)
        fail(
          width,
          "2a",
          `${String(r.bad.length)} Moody's cells are taller than their row (first: ${String(r.bad[0])})`,
        );
    });

    // Item 2b (S6-C5c; phase-c-plan.md 3.5, 6.2: "item 2 holds for a row with a not-supplied RV
    // cell and for a row with the OpenFIGI control"; L3). The fixture's issuer b holds a not-supplied
    // "Δ1M" cell (`#N/A N/A`) and issuer c's 3Y instrument carries the OpenFIGI flag "name differs"
    // (coverage-fixture.cjs, change 6). Both rows stay 32 px; b's cell reads `–` with the reason
    // "Not supplied in the RV book." and never the token; c's 3Y DM cell holds one "limitation"
    // button; a (a check with no flag) and e (no check) hold none.
    await item(width, "2b", async () => {
      const r = await box.evaluate((e) => {
        const rows = [...e.querySelectorAll('tr, [role="row"]')];
        const heads = [
          ...rows
            .find((x) => x.querySelector('th, [role="columnheader"]'))
            .querySelectorAll('th, [role="columnheader"]'),
        ].map((h) => (h.textContent ?? "").trim());
        const body = rows.filter(
          (x) => !x.querySelector('th, [role="columnheader"]'),
        );
        const rowOf = (name) =>
          body.find((x) => (x.children[0].textContent ?? "").includes(name));
        const at = (re) => heads.findIndex((t) => re.test(t));
        const out = {
          heads,
          delta: at(/Δ\s?1M/u),
          dm: at(/3Y DM/u),
          rows: {},
        };
        for (const key of ["a", "b", "c", "e"]) {
          const row = rowOf(`Issuer ${key.toUpperCase()} Holdings`);
          if (!row) continue;
          const info = { height: row.getBoundingClientRect().height };
          if (out.delta >= 0) {
            const cell = row.children[out.delta];
            info.deltaText = cell.textContent ?? "";
            info.deltaHeight = cell.getBoundingClientRect().height;
          }
          if (out.dm >= 0) {
            const cell = row.children[out.dm];
            info.dmHeight = cell.getBoundingClientRect().height;
            info.buttons = [...cell.querySelectorAll("button")].map(
              (b) => b.getAttribute("aria-label") ?? b.textContent ?? "",
            );
          }
          out.rows[key] = info;
        }
        out.gridText = e.textContent ?? "";
        return out;
      });
      if (r.delta < 0) {
        fail(
          width,
          "2b",
          `no "Δ 1M" column (headings: ${r.heads.join(" | ")})`,
        );
      } else {
        const b = r.rows.b;
        if (!b) fail(width, "2b", "no row for issuer B");
        else {
          if (!b.deltaText.startsWith("–"))
            fail(
              width,
              "2b",
              `B's Δ 1M cell does not read "–": "${b.deltaText}"`,
            );
          // 3.5 rule 2: the reason is in the trace drawer, not in the cell's text. The drawer is read in
          // its own fresh page (same width, URL and fixture), closed afterwards: a click on the main
          // page makes the react-aria grid remember that cell, which moves item 6's first Tab.
          const fresh = await openPage(browser, width);
          try {
            const cellB = fresh.box
              .getByRole("row")
              .filter({
                has: fresh.page.getByRole("link", {
                  name: /^Issuer B Holdings/,
                }),
              })
              .locator(":scope > *")
              .nth(r.delta);
            const control = cellB.getByRole("button");
            if ((await control.count()) < 1)
              fail(width, "2b", `B's Δ 1M cell has no trace control`);
            else {
              await control.first().click();
              const dialog = fresh.page.getByRole("dialog");
              await dialog.waitFor();
              const said = (await dialog.textContent()) ?? "";
              if (!said.includes("Not supplied in the RV book."))
                fail(
                  width,
                  "2b",
                  `B's Δ 1M trace drawer has no reason: "${said.slice(0, 160)}"`,
                );
              await fresh.page.keyboard.press("Escape");
              await dialog.waitFor({ state: "detached" });
            }
          } finally {
            await fresh.context.close();
          }
          if (!near(b.height, 32) || b.deltaHeight > b.height + 0.5)
            fail(
              width,
              "2b",
              `B's row is ${String(b.height)} px (cell ${String(b.deltaHeight)}), not 32`,
            );
        }
        if (r.gridText.includes("#N/A"))
          fail(width, "2b", "the token #N/A N/A is drawn in the grid");
      }
      if (r.dm < 0) fail(width, "2b", "no 3Y DM column");
      else {
        const c = r.rows.c;
        if (!c) fail(width, "2b", "no row for issuer C");
        else {
          if (c.buttons.length !== 1 || !/limitation/iu.test(c.buttons[0]))
            fail(
              width,
              "2b",
              `C's 3Y DM cell should hold one "limitation" button, holds [${c.buttons.join(" | ")}]`,
            );
          if (!near(c.height, 32) || c.dmHeight > c.height + 0.5)
            fail(
              width,
              "2b",
              `C's row is ${String(c.height)} px (cell ${String(c.dmHeight)}), not 32`,
            );
        }
        for (const key of ["a", "e"]) {
          const row = r.rows[key];
          if (!row)
            fail(
              width,
              "2b",
              `no row for issuer ${key.toUpperCase()}, so its 3Y DM cell cannot be checked`,
            );
          else if (row.buttons.length !== 0)
            fail(
              width,
              "2b",
              `${key.toUpperCase()}'s 3Y DM cell holds a button, but its check has no flag`,
            );
        }
      }
    });

    await item(width, "3a", async () => {
      await box.evaluate((e) => {
        e.scrollLeft = 0;
      });
      await box.evaluate((e) => {
        e.scrollLeft = 300;
      });
      await page.waitForTimeout(200);
      await pinAt(width, box, "scrollLeft = 300");
    });
    await item(width, "3b", async () => {
      await box.evaluate((e) => {
        e.scrollLeft = 0;
      });
      const b = await box.boundingBox();
      await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
      await page.mouse.wheel(250, 0);
      await page.waitForTimeout(400);
      await pinAt(width, box, "wheel scroll");
    });
    await item(width, "3c", async () => {
      await resetFocus(box);
      await press(page, "ArrowRight", 10);
      await page.waitForTimeout(400);
      await pinAt(width, box, "ten ArrowRight");
    });
    await item(width, "3d", async () => {
      await page.setViewportSize({ width, height: 420 });
      await box.evaluate((e) => {
        e.scrollTop = 100;
      });
      await page.waitForTimeout(200);
      const m = await measure(box);
      if (!(m.scrollTop > 0))
        return fail(
          width,
          "3d",
          `box did not scroll down at height 420 (scrollTop ${String(m.scrollTop)})`,
        );
      const th = await box.evaluate((e) => {
        const el = e.querySelector("thead th");
        return el
          ? {
              top: el.getBoundingClientRect().top,
              position: getComputedStyle(el).position,
            }
          : null;
      });
      if (!th) return fail(width, "3d", "no thead th found");
      if (th.position !== "sticky")
        fail(
          width,
          "3d",
          `thead th position is ${String(th.position)}, not sticky`,
        );
      if (!near(th.top, m.innerTop))
        fail(
          width,
          "3d",
          `thead th top ${String(th.top)} != box inner top ${String(m.innerTop)} after scrollTop ${String(m.scrollTop)}`,
        );
    });
    await page.setViewportSize({ width, height: 900 });

    for (const tabs of [2, 3]) {
      await item(width, `4 (Tab x${String(tabs)})`, async () => {
        await resetFocus(box);
        await press(page, "ArrowRight", 2);
        await arrowThenTab(page, width, `4 (Tab x${String(tabs)})`);
        await press(page, "Tab", tabs - 1);
        await page.waitForTimeout(1500);
        const s = await focusState(box);
        if (!clearOfPin(s))
          fail(
            width,
            `4 (Tab x${String(tabs)})`,
            `focus "${s.text}" has left ${s.left.toFixed(1)} < pinned column right ${s.pinRight.toFixed(1)} (scrollLeft ${String(s.scrollLeft)})`,
          );
      });
    }

    await item(width, "5", async () => {
      await resetFocus(box);
      await press(page, "ArrowRight", 2);
      await arrowThenTab(page, width, "5");
      let s = await focusState(box);
      for (let i = 0; i < 6 && !(s.cellIndex >= 1 && !s.outside); i += 1) {
        await press(page, "ArrowRight", 1);
        s = await focusState(box);
      }
      if (!(s.cellIndex >= 1 && !s.outside))
        return fail(
          width,
          "5",
          `focus never reached a cell of column index >= 1 within 6 presses (on "${s.text}")`,
        );
      await page.waitForTimeout(1500);
      s = await focusState(box);
      if (!(s.left >= s.pinRight - 0.5))
        fail(
          width,
          "5",
          `focus "${s.text}" left ${s.left.toFixed(1)} < pinned column right ${s.pinRight.toFixed(1)}`,
        );
      if (!(s.right <= s.innerRight + 0.5))
        fail(
          width,
          "5",
          `focus "${s.text}" right ${s.right.toFixed(1)} > box inner right ${s.innerRight.toFixed(1)}`,
        );
    });

    await item(width, "6", async () => {
      await page.setViewportSize({ width, height: 420 });
      await resetFocus(box);
      let left = false;
      for (let i = 0; i < 60 && !left; i += 1) {
        await press(page, "Tab", 1);
        left = (await focusState(box)).outside;
      }
      if (!left)
        return fail(
          width,
          "6",
          "focus never left the box within 60 Tab presses",
        );
      await page.waitForTimeout(300);
      const m = await measure(box);
      if (m.scrollTop !== 0 || m.scrollLeft !== 0)
        fail(
          width,
          "6",
          `leaving the grid moved it: scrollTop ${String(m.scrollTop)}, scrollLeft ${String(m.scrollLeft)}`,
        );
    });
    await page.setViewportSize({ width, height: 900 });

    await item(width, "7a", async () => {
      const size = async (locator) =>
        locator.evaluate((e) => {
          const r = e.getBoundingClientRect();
          return { w: r.width, h: r.height };
        });
      const open = box.getByRole("button", { name: /^Open .* panel$/ }).first();
      const o = await size(open);
      if (o.w < 32 || o.h < 32)
        fail(
          width,
          "7a",
          `first row's "Open ... panel" button is ${String(o.w)} x ${String(o.h)}, under 32 x 32`,
        );
      const rowJ = box.getByRole("row").filter({
        has: page.getByRole("link", { name: /^Issuer J Holdings/ }),
      });
      const gaps = rowJ.getByRole("button", { name: "Sources · 1 gap" });
      const n = await gaps.count();
      if (n < 1)
        return fail(
          width,
          "7a",
          `issuer j's row has no "Sources · 1 gap" button`,
        );
      for (let i = 0; i < n; i += 1) {
        const g = await size(gaps.nth(i));
        if (g.w < 32 || g.h < 32)
          fail(
            width,
            "7a",
            `issuer j's "Sources · 1 gap" button is ${String(g.w)} x ${String(g.h)}, under 32 x 32`,
          );
      }
    });
    await item(width, "7b", async () => {
      // L3: the temperature dot's trigger (plan 3.5: `data-temperature`) is >= 24 px in a 32 px row.
      // Fixture: a's interest cover 1 is below the 2x hot bound, b's 2 is in the 2.0x-2.5x warm band;
      // no other grid figure is in a band, so exactly two dots are drawn.
      const dots = box.locator("[data-temperature]");
      const n = await dots.count();
      if (n !== 2)
        fail(
          width,
          "7b",
          `expected 2 temperature-dot triggers ([data-temperature]), found ${String(n)}`,
        );
      for (let i = 0; i < n; i += 1) {
        const r = await dots.nth(i).evaluate((e) => {
          const b = e.getBoundingClientRect();
          return { w: b.width, h: b.height };
        });
        if (r.w < 24 || r.h < 24)
          fail(
            width,
            "7b",
            `temperature-dot trigger ${String(i)} is ${String(r.w)} x ${String(r.h)}, under 24 x 24`,
          );
      }
    });

    await item(width, "8", async () => {
      const wide = await page.evaluate(() => ({
        s: document.documentElement.scrollWidth,
        w: window.innerWidth,
      }));
      if (wide.s > wide.w)
        fail(
          width,
          "8",
          `the page scrolls sideways (scrollWidth ${String(wide.s)} > innerWidth ${String(wide.w)})`,
        );
    });

    // Item 9. S6-Q38: R16-44 kept — focused row clears the top bar and the sticky header.
    // Targets B5's CSS (scroll-margin-top on grid rows): EXPECTED TO FAIL until B5 lands.
    await item(width, "9", async () => {
      await page.setViewportSize({ width, height: 600 });
      await page.evaluate(() => {
        const g = document.querySelector(
          '[role="region"][aria-label="Coverage grid"]',
        );
        window.scrollTo(0, g.getBoundingClientRect().top + window.scrollY + 40);
      });
      await page.waitForTimeout(200);
      const bar = await page.evaluate(
        () => document.querySelector(".cs-topbar").getBoundingClientRect().top,
      );
      const gridTop = await box.evaluate((e) => e.getBoundingClientRect().top);
      if (!(gridTop < bar + 1))
        return fail(
          width,
          "9",
          `grid top ${gridTop.toFixed(1)} is not above the top bar after scrolling`,
        );
      // Tab into the grid, then arrow down onto a body row.
      await box.focus();
      let inBody = false;
      for (let i = 0; i < 12 && !inBody; i += 1) {
        await press(page, "Tab", 1);
        inBody = await box.evaluate((e) => {
          const a = document.activeElement;
          return (
            a !== e &&
            e.contains(a) &&
            !!a.closest("tbody, [role='rowgroup']:not(thead)") &&
            !a.closest("thead")
          );
        });
      }
      if (!inBody)
        return fail(
          width,
          "9",
          "Tab never reached a body row or cell of the grid",
        );
      // S6-Q38 / B5 review: ArrowDown alone only reaches rows already in view, so no scroll
      // happens and the guard cannot fail. Here the window is scrolled so the focused row's top
      // sits 4 px below the top bar (the row above it is in the viewport but under the bar),
      // then ArrowUp moves focus to that hidden row: the browser must scroll it clear using
      // scroll-margin-top. Run once on a row, once after ArrowRight (focus lands on the cell's link; the td's own scroll margin is what scrolls the cell into view). The assertion
      // reads the focused element's ROW top (a td shares its row's top).
      const sequence = async (label) => {
        await box.evaluate((e) => {
          e.scrollTop = 0;
        });
        await press(page, "ArrowDown", 4);
        const idx = await page.evaluate(() => {
          const row = document.activeElement.closest('tr, [role="row"]');
          return row ? [...row.parentElement.children].indexOf(row) : -1;
        });
        if (idx < 4)
          return `${label}: focused row index ${String(idx)} < 4 after ArrowDown x4`;
        await page.evaluate(() => {
          const r = document.activeElement
            .closest('tr, [role="row"]')
            .getBoundingClientRect();
          const barBottom = document
            .querySelector(".cs-topbar")
            .getBoundingClientRect().bottom;
          window.scrollBy(0, r.top - (barBottom + 4));
        });
        await page.waitForTimeout(200);
        await press(page, "ArrowUp", 1);
        await page.waitForTimeout(300);
        const m = await page.evaluate(() => {
          const a = document.activeElement;
          const row = a.closest('tr, [role="row"]');
          const th = document.querySelector(".cs-cov-table thead th, thead th");
          return {
            tag: a.tagName,
            rowTop: row ? row.getBoundingClientRect().top : null,
            barBottom: document
              .querySelector(".cs-topbar")
              .getBoundingClientRect().bottom,
            headHeight: th ? th.getBoundingClientRect().height : null,
          };
        });
        if (m.rowTop === null || m.headHeight === null)
          return `${label}: focus is not in a row, or the grid has no thead th`;
        const need = m.barBottom + m.headHeight - 0.5;
        if (!(m.rowTop >= need))
          return `${label} (${m.tag}): focused row top ${m.rowTop.toFixed(1)} < top bar bottom ${m.barBottom.toFixed(1)} + sticky header ${m.headHeight.toFixed(1)}`;
        return null;
      };
      const rowProblem = await sequence("row");
      if (rowProblem) fail(width, "9", rowProblem);
      await press(page, "ArrowRight", 1);
      const cellProblem = await sequence("cell");
      if (cellProblem) fail(width, "9", cellProblem);
    });
    await page.setViewportSize({ width, height: 900 });
  } finally {
    await context.close();
  }
}

// CHROMIUM_PATH: optional, for a machine whose installed browser build differs from the pinned playwright.
const browser = await chromium.launch(
  process.env.CHROMIUM_PATH
    ? { executablePath: process.env.CHROMIUM_PATH }
    : {},
);
try {
  for (const width of WIDTHS) {
    try {
      await checkWidth(browser, width);
    } catch (error) {
      fail(
        width,
        "setup",
        `page did not reach the grid: ${error instanceof Error ? error.message.split("\n")[0] : String(error)}`,
      );
    }
  }
} finally {
  await browser.close();
}
for (const line of failures) console.error(line);
console.error(
  failures.length === 0
    ? "coverage-grid-browser: all items passed"
    : `coverage-grid-browser: ${String(failures.length)} failure(s)`,
);
process.exit(failures.length === 0 ? 0 : 1);
