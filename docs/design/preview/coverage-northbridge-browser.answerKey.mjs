// S6-C1b answer key K-N-B, Part 1 items 1, 2, 3 and 3a: Coverage on the REAL reply of the served
// synthetic Northbridge run (no fixture, no route override), in Chromium via Playwright.
// Source: .superpowers/sdd/s6-coverage/phase-c-plan.md section 8.1 and section 6.1's K-N-B row.
// The controller's key: an implementer never edits it.
//
//   item 1   Grid, row 1: Northbridge's figures and changes in the fifteen default columns (re-keyed at C6 (§3.5))
//            (CP-1.md:190-193, :208-211; S6-Q29; C-O18; PC-Q18).        FAILS today (no such headings).
//   item 2   PIN, passes today (L1): after "Open Northbridge Synthetic Group panel" the panel says
//            "Fewer than three issuers have a figure; no quartiles." and draws no quartile mark.
//   item 3   PIN, passes today (L1): none of score, weight, cheap, rich, attractive, improving,
//            deteriorating, recommendation, and no "warm" or "hot", on the whole page at rest and with
//            each expandable card expanded and Detailed (spec 6.5; G-3).
//   item 3a  Grid, row 1, default columns: the row is 32 px high with its Secured lev gap cell, and no
//            cell or control of the row is taller.                         FAILS today (no Secured lev).
// Items 4 onward (S6-C5c; the composite rating, the RV book) are section 8.2 and run only against a
// LIVE viewer that has a desk (set LIVE_ORIGIN; see "Live set-up" below): the synthetic service has no
// desk, so its Composite rating cell reads NR (plan fact 15). If any of LIVE_ORIGIN, LIVE_FRESH_ORIGIN,
// RV_WORKBOOK_A or RV_WORKBOOK_B is missing, the key runs items 1-3a, prints "NOT EXERCISED: items 4-9"
// naming the missing variables, and exits 2 (a key that was not exercised never reports success).
// Exception: KNB_PART1_ONLY=1 asks for items 1-3a only; the exit code is then decided by items 1-3a.
//   item 4   workbook read, no alias, no mapping (viewer A).
//   item 5   alias Kestrel Ridge Finco Inc, "telecoms" mapped (viewer A).
//   item 6   a new empty root; alias Cortaar Holdco LLC first, the same mapping (viewer B).
//   item 7   a last good read: the workbook overwritten with bytes that are no workbook, then the
//            settings posted off and on (viewer A; RV_WORKBOOK_A is overwritten).
//   item 8   synthetic service (no desk) and viewer B before its book is set: "Sector not known".
//   item 9   widths and expand (viewer A, state of item 5).
//   `readAt` gate: the served read time and the "telecoms" tab's read time are asserted first (8.2).
//
// Live set-up (8.2; PC-Q14): publish the synthetic run on an EMPTY root as above, stop proof.serve, then for
// each viewer (A on the published root, B on a copy of the published root made BEFORE any book is set),
//   python -m react_frontend --root <root> --port <p> --local-user <name> --accounts-dir <abs dir>
// with NO provider key in its environment (env -i PATH=... PYTHONPATH=src:.), the accounts dir outside
// the root and chmod 700. Build S4's test workbook once per viewer into a scratch directory outside the
// repo (tests/rv_book_workbook.build_rv_book; one file per viewer, never a hard link). Then
//   LIVE_ORIGIN=http://127.0.0.1:<A> LIVE_FRESH_ORIGIN=http://127.0.0.1:<B> \
//   RV_WORKBOOK_A=<abs xlsx> RV_WORKBOOK_B=<abs xlsx> PREVIEW_ORIGIN=<synthetic> node <this file>
// The key sets the book, the alias and the mapping itself, by JSON POST to /connected/admin/market
// with an Origin header (react_frontend/market.py ADMIN_PATH; tests/test_market_admin_http_answer_key.py:12-15).
// It never opens /start.
//
// Run (from the repo root; no provider, no paid run). The run needs a published synthetic run, so the
// root is EMPTY at the start and the run is published once through the app (the root must be new, empty,
// outside the repo, and its path at most 80 characters):
//   1. build the app:   (cd web && CREDIT_OS_OUT_DIR=/tmp/cov-dist node scripts/build.mjs)
//   2. serve it:        PYTHONPATH=src:. .venv/bin/python -m proof.serve --root /tmp/cov-root --web /tmp/cov-dist --port 8910 &
//   3. publish the run: PREVIEW_ORIGIN=http://127.0.0.1:8910 node docs/design/preview/drive-synthetic-run.cjs
//      (it launches the browser Playwright pins; on a machine whose browser differs, run a copy that
//      passes `executablePath: process.env.CHROMIUM_PATH` to `chromium.launch`)
//   4. run the key:     PREVIEW_ORIGIN=http://127.0.0.1:8910 CHROMIUM_PATH=/opt/pw-browsers/chromium \
//                         node docs/design/preview/coverage-northbridge-browser.answerKey.mjs
// Exit 0: every item passed at 1440, 1280 and 1024 x 900. Exit 1: one `FAIL` line per failure. Every
// failure is recorded and printed, never swallowed. Only roles, table structure and the words the plan
// names are used.
import http from "node:http";
import { createRequire } from "node:module";

const { chromium } = createRequire(
  new URL("../../../web/package.json", import.meta.url),
)("playwright");

const ORIGIN = process.env.PREVIEW_ORIGIN ?? "http://127.0.0.1:8910";
const WIDTHS = [1440, 1280, 1024];
const NAME = "Northbridge Synthetic Group";
// The reason the typed CP-1 fact states for secured leverage (proof/handoffs/CP-1.md:192, :210).
const REASON = "debt stack gives cumulative leverage by instrument";
// Re-keyed at C6 (§3.5), shared by items 1, 3a and 4-9: 3.5 and tests/.../columnChooser.answerKey.test.ts:14-28: the fifteen default headings in order.
const HEADINGS = [
  "Issuer",
  "L1/L2",
  "Composite rating",
  "3Y DM",
  "Δ 1M",
  "YTM",
  "Net lev",
  "Δ Net lev YoY",
  "Total lev",
  "Δ Total lev YoY",
  "Secured lev",
  "Δ Secured lev YoY",
  "Int cover",
  "Δ Int cover YoY",
  "News",
];
// Spec 6.5 and G-3: the words that are never drawn, and the temperature words.
const NEVER =
  /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)s?\b/i;
const TEMPERATURE = /\b(warm|hot)\b/i;

const failures = [];
const fail = (width, id, message) => {
  failures.push(`FAIL ${String(width)}px item ${id}: ${message}`);
};
const near = (a, b, tol = 1) => Math.abs(a - b) <= tol;
const short = (error) =>
  error instanceof Error ? error.message.split("\n")[0] : String(error);

/** Runs one item; a thrown error (a missing element, a timeout) is that item's failure. */
async function item(width, id, body) {
  try {
    await body();
  } catch (error) {
    fail(width, id, `threw: ${short(error)}`);
  }
}

async function openPage(browser, width) {
  const context = await browser.newContext({
    viewport: { width, height: 900 },
    deviceScaleFactor: 1,
  });
  const page = await context.newPage();
  page.setDefaultTimeout(4000);
  await page.goto(`${ORIGIN}/coverage`);
  await page.getByRole("heading", { name: "Coverage", exact: true }).waitFor();
  const box = page.getByRole("region", { name: "Coverage grid" });
  await box.waitFor({ timeout: 10000 });
  return { context, page, box };
}

/**
 * Row 1 as the items read it: each heading (its hidden help removed) with its cell's text, its
 * badge (role img), its arrow and its height, and the row's own height and controls.
 */
const readRow = (box) =>
  box.evaluate((e) => {
    const rows = [...e.querySelectorAll('tr, [role="row"]')];
    const isHead = (r) => !!r.querySelector('th, [role="columnheader"]');
    const head = rows.find(isHead);
    const body = rows.filter((r) => !isHead(r));
    const name = (th) => {
      const copy = th.cloneNode(true);
      copy.querySelectorAll("[hidden]").forEach((n) => n.remove());
      return (copy.textContent ?? "").trim();
    };
    const headings = head
      ? [...head.querySelectorAll('th, [role="columnheader"]')].map(name)
      : [];
    const first = body[0];
    if (!first) return { headings, rowCount: body.length, cells: [] };
    const rowBox = first.getBoundingClientRect();
    const cells = [...first.children].map((cell, at) => {
      const r = cell.getBoundingClientRect();
      const badge = cell.querySelector('[role="img"]');
      return {
        heading: headings[at] ?? `#${String(at)}`,
        text: (cell.textContent ?? "").trim(),
        height: r.height,
        badgeName: badge ? badge.getAttribute("aria-label") : null,
        badgeTone: badge ? badge.getAttribute("data-tone") : null,
        badgeText: badge ? (badge.textContent ?? "").trim() : null,
        arrow:
          badge?.querySelector("[data-arrow]")?.getAttribute("data-arrow") ??
          null,
        images: cell.querySelectorAll('[role="img"]').length,
        arrows: cell.querySelectorAll("[data-arrow]").length,
      };
    });
    const controls = [...first.querySelectorAll("button, a, [tabindex]")].map(
      (c) => {
        const r = c.getBoundingClientRect();
        return {
          label: c.getAttribute("aria-label") ?? (c.textContent ?? "").trim(),
          top: r.top,
          bottom: r.bottom,
          height: r.height,
        };
      },
    );
    return {
      headings,
      rowCount: body.length,
      rowHeight: rowBox.height,
      rowTop: rowBox.top,
      rowBottom: rowBox.bottom,
      cells,
      controls,
    };
  });

const cellOf = (row, heading) => {
  const found = row.cells.find((c) => c.heading === heading);
  if (!found) throw new Error(`no column heading "${heading}" in the grid`);
  return found;
};

/** One figure cell: exactly the figure, and nothing of the change (S6-Q29). */
function figure(width, row, heading, text) {
  const cell = cellOf(row, heading);
  if (cell.text !== text)
    fail(width, "1", `${heading} reads "${cell.text}", not "${text}"`);
  if (cell.images !== 0)
    fail(
      width,
      "1",
      `${heading} holds ${String(cell.images)} badge(s); none expected`,
    );
}

/** One change cell: the badge's text, arrow, tone and name. */
function change(width, row, heading, { text, arrow, name }) {
  const cell = cellOf(row, heading);
  if (cell.images !== 1)
    fail(width, "1", `${heading} holds ${String(cell.images)} badge(s), not 1`);
  if (cell.badgeText !== text)
    fail(
      width,
      "1",
      `${heading} badge reads "${String(cell.badgeText)}", not "${text}"`,
    );
  if (cell.arrow !== arrow)
    fail(width, "1", `${heading} arrow is ${String(cell.arrow)}, not ${arrow}`);
  if (cell.badgeTone !== "better")
    fail(
      width,
      "1",
      `${heading} tone is ${String(cell.badgeTone)}, not better`,
    );
  if (cell.badgeName !== name)
    fail(
      width,
      "1",
      `${heading} badge is named "${String(cell.badgeName)}", not "${name}"`,
    );
}

async function checkWidth(browser, width) {
  const { context, page, box } = await openPage(browser, width);
  try {
    await item(width, "1", async () => {
      const row = await readRow(box);
      if (row.rowCount !== 1)
        return fail(
          width,
          "1",
          `expected 1 body row (the published synthetic run), found ${String(row.rowCount)}; publish it with drive-synthetic-run.cjs first`,
        );
      if (JSON.stringify(row.headings) !== JSON.stringify(HEADINGS))
        return fail(
          width,
          "1",
          `default headings are [${row.headings.join(" | ")}], not [${HEADINGS.join(" | ")}]`,
        );
      if (!cellOf(row, "Issuer").text.includes(NAME))
        fail(
          width,
          "1",
          `Issuer cell reads "${cellOf(row, "Issuer").text}", not ${NAME}`,
        );
      // CP-1.md:190-193 and :208-211: net 3.00 -> 2.25, gross 3.75 -> 2.80, cover 3.20 -> 4.00.
      figure(width, row, "Net lev", "2.25x");
      change(width, row, "Δ Net lev YoY", {
        text: "–0.75x YoY",
        arrow: "down",
        name: "fell 0.75x year on year, better",
      });
      figure(width, row, "Total lev", "2.80x");
      change(width, row, "Δ Total lev YoY", {
        text: "–0.95x YoY",
        arrow: "down",
        name: "fell 0.95x year on year, better",
      });
      // C-O18: secured leverage is a stated gap in both years: a dash carrying the stated reason,
      // then a change cell that is a dash and no badge.
      const secured = cellOf(row, "Secured lev");
      if (secured.text !== `–${REASON}`)
        fail(
          width,
          "1",
          `Secured lev reads "${secured.text}", not a dash carrying "${REASON}"`,
        );
      if (secured.images !== 0)
        fail(width, "1", "Secured lev holds a badge; none expected");
      const securedChange = cellOf(row, "Δ Secured lev YoY");
      if (
        securedChange.text !== "–" ||
        securedChange.images !== 0 ||
        securedChange.arrows !== 0
      )
        fail(
          width,
          "1",
          `Δ Secured lev YoY reads "${securedChange.text}" with ${String(securedChange.images)} badge(s); a bare dash and no badge expected`,
        );
      figure(width, row, "Int cover", "4.00x");
      change(width, row, "Δ Int cover YoY", {
        text: "+0.80x YoY",
        arrow: "up",
        name: "rose 0.80x year on year, better",
      });
      if (cellOf(row, "News").text !== "–")
        fail(
          width,
          "1",
          `News reads "${cellOf(row, "News").text}", not a dash`,
        );
    });

    // Item 2 is a PIN: it passes today (plan L1), written so a later change cannot break it unseen.
    await item(width, "2 (pin)", async () => {
      await page
        .getByRole("button", { name: `Open ${NAME} panel`, exact: true })
        .click();
      const panel = page.locator(
        'section[aria-label="Figures against the group"]',
      );
      await panel.waitFor();
      const text = (await panel.innerText()).replace(/\s+/gu, " ");
      const said = "Fewer than three issuers have a figure; no quartiles.";
      if (!text.includes(said))
        fail(
          width,
          "2 (pin)",
          `the panel does not say "${said}": "${text.slice(0, 200)}"`,
        );
      const marks = await page.locator(".cs-cov-quartile").count();
      if (marks !== 0)
        fail(
          width,
          "2 (pin)",
          `${String(marks)} quartile mark(s) drawn; none expected`,
        );
      if (/Quartiles\s+\S*\d/u.test(text))
        fail(
          width,
          "2 (pin)",
          `the panel draws quartile figures: "${text.slice(0, 200)}"`,
        );
    });

    // Item 3 is a PIN: it passes today (plan L1).
    await item(width, "3 (pin)", async () => {
      await page.goto(`${ORIGIN}/coverage`);
      await box.waitFor();
      const words = async (label) => {
        const text = await page
          .locator("body")
          .evaluate((b) => b.textContent ?? "");
        const never = NEVER.exec(text);
        if (never)
          fail(width, "3 (pin)", `${label}: the page draws "${never[0]}"`);
        const warm = TEMPERATURE.exec(text);
        if (warm)
          fail(width, "3 (pin)", `${label}: the page draws "${warm[0]}"`);
      };
      await words("at rest");
      const expand = page.getByRole("button", { name: /^Expand / });
      const names = await expand.evaluateAll((all) =>
        all.map((b) => b.getAttribute("aria-label") ?? ""),
      );
      for (const name of names) {
        await page.getByRole("button", { name, exact: true }).click();
        await words(`${name} expanded`);
        const depth = page
          .locator('[aria-label$=" depth"]')
          .getByRole("radio", { name: "Detailed" });
        const n = await depth.count();
        for (let i = 0; i < n; i += 1) {
          await depth.nth(i).click();
          await words(`${name} expanded, Detailed`);
        }
        const collapse = page.getByRole("button", {
          name: name.replace(/^Expand /, "Collapse "),
          exact: true,
        });
        if ((await collapse.count()) > 0) await collapse.click();
      }
      if (names.length === 0)
        fail(
          width,
          "3 (pin)",
          "no card offers Expand: the card controls were not exercised",
        );
    });

    await item(width, "3a", async () => {
      await page.goto(`${ORIGIN}/coverage`);
      await box.waitFor();
      const row = await readRow(box);
      if (row.rowCount !== 1)
        return fail(
          width,
          "3a",
          `found ${String(row.rowCount)} body rows, not 1`,
        );
      if (Math.abs(row.rowHeight - 32) > 0.5)
        fail(width, "3a", `row 1 is ${String(row.rowHeight)} px high, not 32`);
      const secured = cellOf(row, "Secured lev");
      if (secured.text !== `–${REASON}`)
        fail(width, "3a", `the Secured lev gap cell reads "${secured.text}"`);
      const tall = row.cells.filter((c) => c.height > 32.5);
      if (tall.length > 0)
        fail(
          width,
          "3a",
          `${tall.map((c) => `${c.heading} (${String(c.height)} px)`).join(", ")} taller than 32 px`,
        );
      // Every control in the row (the open-panel button, a trace control where one is drawn) sits in it.
      const loose = row.controls.filter(
        (c) =>
          c.height > 32.5 ||
          c.top < row.rowTop - 0.5 ||
          c.bottom > row.rowBottom + 0.5,
      );
      if (loose.length > 0)
        fail(
          width,
          "3a",
          `control(s) outside the 32 px row: ${loose.map((c) => `"${c.label}" (${String(c.height)} px)`).join(", ")}`,
        );
    });
  } finally {
    await context.close();
  }
}

// ===================================================================================================
// Items 4 to 9 (S6-C5c; phase-c-plan.md section 8.2): a LIVE viewer with a desk and S4's test workbook.
// ===================================================================================================
const LIVE_A = process.env.LIVE_ORIGIN;
const LIVE_B = process.env.LIVE_FRESH_ORIGIN;
const BOOK_A = process.env.RV_WORKBOOK_A;
const BOOK_B = process.env.RV_WORKBOOK_B;
const BANDS = {
  // react_frontend/market.py:57-65 (DEFAULT_BANDS)
  leverage: [5.5, 7.0],
  cover: [2.5, 2.0],
  fcf_debt: [5.0, 0.0],
  liquidity: [1.5, 1.0],
  covenant_headroom: [15.0, 5.0],
};
const MAPPING = [
  { tab: "telecoms", l1: "Communications", l2: "Telecommunications" },
];
const GAP = 16;
const NO_CURRENCY =
  "The RV book states no currency for this instrument, so it joins no market group."; // 3.10 point 3
const NO_3Y = "No 3–5 year instrument for this issuer."; // 8.2 item 5 (C-S4-3)
const NOT_SUPPLIED = "Not supplied in the RV book."; // 3.5
const STALE_TITLE = "Last good read of the RV book"; // 3.8 rule 2
const TAB_TITLES_NOT_DRAWN =
  /\b(chemicals|healthcare|telecoms|it-services)(?![-\w])/iu; // L2: instrument tabs are never named
const MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");

/** 3.3 `readTimeText`, written here from its rule: time alone on the read's UTC day; else day, month. */
function readTimeText(readAt, now) {
  const d = new Date(readAt);
  const two = (n) => String(n).padStart(2, "0");
  const time = `${two(d.getUTCHours())}:${two(d.getUTCMinutes())} UTC`;
  const sameYear = d.getUTCFullYear() === now.getUTCFullYear();
  const sameDay =
    sameYear &&
    d.getUTCMonth() === now.getUTCMonth() &&
    d.getUTCDate() === now.getUTCDate();
  if (sameDay) return time;
  const day = `${String(d.getUTCDate())} ${MON[d.getUTCMonth()]}`;
  return sameYear
    ? `${day}, ${time}`
    : `${day} ${String(d.getUTCFullYear())}, ${time}`;
}

/** A JSON request from loopback with the Origin header the admin routes check (http_base.py:361-383). */
function request(origin, method, path, body) {
  const url = new URL(path, origin);
  return new Promise((resolve, reject) => {
    const payload = body === undefined ? null : JSON.stringify(body);
    const req = http.request(
      url,
      {
        method,
        headers: {
          Origin: origin,
          ...(payload
            ? {
                "Content-Type": "application/json",
                "Content-Length": Buffer.byteLength(payload),
              }
            : {}),
        },
      },
      (res) => {
        let text = "";
        res.on("data", (c) => {
          text += c;
        });
        res.on("end", () => {
          let json = null;
          try {
            json = text ? JSON.parse(text) : null;
          } catch {
            /* a non-JSON body is reported with its status below */
          }
          resolve({ status: res.statusCode, json, text });
        });
      },
    );
    req.on("error", reject);
    if (payload) req.write(payload);
    req.end();
  });
}

async function admin(origin, body) {
  const r = await request(origin, "POST", "/connected/admin/market", body);
  if (r.status !== 200)
    throw new Error(
      `POST /connected/admin/market answered ${String(r.status)}: ${r.text.slice(0, 160)}`,
    );
}
const settings = (path, enabled = true) => ({
  path,
  interval_minutes: 60,
  enabled,
  bands: BANDS,
});

/** The served Coverage reply, read as the set-up's wait condition and for the window gate only. */
async function served(origin) {
  const r = await request(origin, "GET", "/connected/coverage");
  if (r.status !== 200 || !r.json)
    throw new Error(`GET /connected/coverage answered ${String(r.status)}`);
  return r.json;
}

async function waitUntil(origin, label, test, ms = 40000) {
  const end = Date.now() + ms;
  let last = null;
  while (Date.now() < end) {
    last = await served(origin);
    if (test(last)) return last;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`timed out after ${String(ms)} ms waiting for ${label}`);
}

/** 8.2: items 5 and 6 hold only while the telecoms tab's read time is in this window (fact 27). */
function windowFault(reply) {
  const m = reply.market;
  const tab = m?.tabs?.find((t) => t.tab === "telecoms");
  if (!m || m.readAt === null || !tab)
    return `no read of the "telecoms" tab (readAt ${String(m?.readAt)})`;
  const at = Date.parse(tab.readAt);
  if (
    !(at >= Date.parse("2025-11-16T00:00:00Z")) ||
    !(at <= Date.parse("2027-11-15T23:59:59Z"))
  )
    return `the telecoms tab's readAt ${String(tab.readAt)} is outside 2025-11-16 .. 2027-11-15`;
  if (tab.stale !== false) return "the telecoms tab is stale";
  return null;
}

/** Runs `body(page, box, width)` at each width on a fresh page of `origin`. */
async function atWidths(browser, origin, id, body) {
  for (const width of WIDTHS) {
    const context = await browser.newContext({
      viewport: { width, height: 900 },
      deviceScaleFactor: 1,
    });
    const page = await context.newPage();
    page.setDefaultTimeout(6000);
    try {
      await item(width, id, async () => {
        await page.goto(`${origin}/coverage`);
        await page
          .getByRole("heading", { name: "Coverage", exact: true })
          .waitFor();
        const box = page.getByRole("region", { name: "Coverage grid" });
        await box.waitFor({ timeout: 10000 });
        await body(page, box, width);
      });
    } finally {
      await context.close();
    }
  }
}

const textOf = (locator) =>
  locator.evaluate((e) => (e.textContent ?? "").replace(/\s+/gu, " ").trim());
const card = (page, name) => page.locator(`section[aria-label="${name}"]`);

/** Turn on the L3 and Sub-Group columns through the "Columns" chooser (3.5: "where shown"). */
async function showColumns(page, names) {
  const chooser = page.locator("details", {
    has: page.locator("summary", { hasText: /^Columns$/u }),
  });
  const missing = [];
  for (const name of names) {
    for (let attempt = 0; attempt < 5; attempt += 1) {
      if (await chooser.evaluate((d) => d.open)) break;
      await chooser.locator("summary").click();
      await page.waitForTimeout(100);
    }
    const box = chooser
      .locator("label")
      .filter({ hasText: new RegExp(`^\\s*${name}\\b`, "u") })
      .locator("input[type=checkbox]");
    if ((await box.count()) === 0) missing.push(name);
    else if (!(await box.first().isChecked()))
      await box.first().check({ timeout: 4000 });
  }
  return missing;
}

/** Show the L3 and Sub-Group columns (3.5: "where shown"); a column the chooser lacks is a failure. */
async function shown(page, width, id) {
  const missing = await showColumns(page, ["L3", "Sub-Group"]);
  if (missing.length > 0)
    fail(
      width,
      id,
      `the Columns chooser has no entry for: ${missing.join(", ")}`,
    );
}

async function rowCells(box, width, id) {
  const row = await readRow(box);
  return {
    row,
    at: (heading) => {
      const found = row.cells.find((c) => c.heading === heading);
      if (!found) {
        fail(width, id, `no column heading "${heading}" in the grid`);
        return "";
      }
      return found.text;
    },
  };
}

function expectCell(width, id, actual, wanted, label) {
  if (actual !== wanted)
    fail(width, id, `${label} reads "${actual}", not "${wanted}"`);
}

/** A dash cell: starts with the dash and draws no figure (never a number with a unit). */
function expectDash(width, id, text, label, reason) {
  if (!text.startsWith("–"))
    fail(width, id, `${label} reads "${text}", not a dash`);
  if (/\d\s?(bps|%)/u.test(text))
    fail(width, id, `${label} draws a figure: "${text}"`);
  if (reason !== undefined && !text.includes(reason))
    fail(
      width,
      id,
      `${label} does not carry its reason "${reason}": "${text}"`,
    );
}

/** The composite cell: the symbol, then the computed mark (3.5; GridView draws "c" + hidden "computed"). */
function expectComposite(width, id, text, symbol) {
  const bare = text.replace(/\s*c computed$/u, "");
  if (bare !== symbol || !/computed$/u.test(text))
    fail(width, id, `Composite rating reads "${text}", not ${symbol} computed`);
}

const BUCKETS = ["Ba2", "Ba3", "B1", "B2", "B3", "Caa1", "Caa2", "Caa3", "WR"];

/** First-column texts of the body rows of a card's table. */
const firstColumn = (locator) =>
  locator.evaluate((e) => {
    const rows = [...e.querySelectorAll('tr, [role="row"]')].filter(
      (r) => !r.querySelector('th, [role="columnheader"]'),
    );
    return rows.map((r) => (r.children[0]?.textContent ?? "").trim());
  });

/** One body cell of a card's table: the row whose first cell is `rowName`, the column headed `heading`; null when either is absent. */
const tableCell = (locator, rowName, heading) =>
  locator.evaluate(
    (e, [rowName, heading]) => {
      const cells = (r) =>
        [...r.children].map((c) => (c.textContent ?? "").trim());
      const rows = [...e.querySelectorAll('tr, [role="row"]')];
      const head = rows.find((r) =>
        r.querySelector('th, [role="columnheader"]'),
      );
      const at = head ? cells(head).indexOf(heading) : -1;
      const body = rows.find(
        (r) =>
          !r.querySelector('th, [role="columnheader"]') &&
          cells(r)[0] === rowName,
      );
      return at < 0 || !body ? null : (cells(body)[at] ?? null);
    },
    [rowName, heading],
  );

/** Item 4's strip and card checks, shared where a state asserts the same RV cards. */
async function checkReadLine(page, width, id, readAt) {
  const strip = await textOf(card(page, "Screens and filters"));
  const wanted = `RV book · read ${readTimeText(readAt, new Date())}`;
  if (!strip.includes(wanted))
    fail(
      width,
      id,
      `the strip does not read "${wanted}": "${strip.slice(0, 200)}"`,
    );
  if (/with no end date/iu.test(strip))
    fail(
      width,
      id,
      `the strip counts issuers with no end date: "${strip.slice(0, 200)}"`,
    );
}

async function checkIndexCard(page, width, id) {
  if ((await card(page, "Index statistics").count()) === 0)
    return fail(width, id, 'no "Index statistics" card is drawn');
  const names = await firstColumn(card(page, "Index statistics"));
  const suffixes = ["Ba", "Ba/B", "B", "Caa"];
  if (names.length !== 4)
    fail(
      width,
      id,
      `Index statistics has ${String(names.length)} rows, not 4: [${names.join(" | ")}]`,
    );
  suffixes.forEach((suffix, at) => {
    if (!(names[at] ?? "").endsWith(`: ${suffix}`))
      fail(
        width,
        id,
        `Index statistics row ${String(at + 1)} is "${String(names[at])}", not ending ": ${suffix}"`,
      );
  });
}

async function checkAverageCard(page, width, id) {
  if ((await card(page, "Sector averages").count()) === 0)
    return fail(width, id, 'no "Sector averages" card is drawn');
  const el = card(page, "Sector averages");
  const buckets = await firstColumn(el);
  if (JSON.stringify(buckets) !== JSON.stringify(BUCKETS))
    fail(
      width,
      id,
      `Sector averages rows are [${buckets.join(" | ")}], not [${BUCKETS.join(" | ")}]`,
    );
  const text = await textOf(el);
  if (!text.includes("entertainment-ratings-average"))
    fail(
      width,
      id,
      `Sector averages does not name its block by its tab title "entertainment-ratings-average": "${text.slice(0, 160)}"`,
    );
  // The first block's Ba2 row, Mid 3Y DM: entertainment-ratings-average.csv row 2 writes 191.33 and the
  // card draws it as rvCellText(value, "bps") = "191bps" (3.6 rule 5; displayNumber keeps 0 places for bps).
  // Telecoms has 209 ("209bps"), so a card drawn from another block cannot pass.
  const mid = await tableCell(el, "Ba2", "Mid 3Y DM");
  if (mid !== "191bps")
    fail(
      width,
      id,
      `Sector averages Ba2 Mid 3Y DM reads ${mid === null ? "no cell" : `"${mid}"`}, not "191bps" (the first block)`,
    );
}

async function noTabTitles(page, width, id) {
  const text = await page.locator("body").evaluate((b) => b.textContent ?? "");
  const found = TAB_TITLES_NOT_DRAWN.exec(text);
  if (found) fail(width, id, `the page draws the tab title "${found[0]}"`);
}

// ---- item 4
async function item4(browser) {
  await admin(LIVE_A, settings(BOOK_A));
  const reply = await waitUntil(
    LIVE_A,
    "market.readAt (item 4)",
    (r) => r.market?.readAt != null,
  );
  const runSector = reply.issuers[0]?.sector ?? null;
  await atWidths(browser, LIVE_A, "4", async (page, box, width) => {
    await checkReadLine(page, width, "4", reply.market.readAt);
    await shown(page, width, "4");
    const { row, at } = await rowCells(box, width, "4");
    for (const h of HEADINGS)
      if (!row.headings.includes(h))
        fail(
          width,
          "4",
          `no default heading "${h}" (headings: ${row.headings.join(" | ")})`,
        );
    expectCell(width, "4", at("L1/L2"), "Unclassified", "L1/L2");
    // Not held, so L3 reads the run's own sector (3.4; K-RV item 2: "Run sector: <sector>", and with no
    // run sector l3 is null). The published synthetic run states NO sector (served issuers[0].sector is
    // null), so here the L3 cell is a dash and never "Run sector" (reported as a plan gap).
    if (runSector === null) {
      const l3 = at("L3");
      if (!l3.startsWith("–") || l3.includes("Run sector"))
        fail(
          width,
          "4",
          `L3 reads "${l3}"; the run has no sector, so a dash was expected`,
        );
    } else expectCell(width, "4", at("L3"), `Run sector: ${runSector}`, "L3");
    expectDash(width, "4", at("3Y DM"), "3Y DM");
    expectDash(width, "4", at("Δ 1M"), "Δ 1M");
    expectDash(width, "4", at("YTM"), "YTM");
    expectComposite(width, "4", at("Composite rating"), "B+");
    await checkIndexCard(page, width, "4");
    await checkAverageCard(page, width, "4");
    await noTabTitles(page, width, "4");
  });
}

// ---- item 5
async function item5(browser) {
  await admin(LIVE_A, {
    action: "aliases",
    aliases: [{ name: NAME, borrower_name: "Kestrel Ridge Finco Inc" }],
  });
  await admin(LIVE_A, { action: "mapping", mapping: MAPPING });
  const reply = await waitUntil(
    LIVE_A,
    "a matched issuer (item 5)",
    (r) => (r.market?.matched ?? []).length > 0,
  );
  const fault = windowFault(reply);
  await atWidths(browser, LIVE_A, "5", async (page, box, width) => {
    if (fault) return fail(width, "5", `tenor window: ${fault}`);
    await shown(page, width, "5");
    const { at } = await rowCells(box, width, "5");
    expectCell(
      width,
      "5",
      at("L1/L2"),
      "Communications · Telecommunications",
      "L1/L2",
    );
    expectCell(width, "5", at("L3"), "Cable", "L3");
    expectCell(width, "5", at("Sub-Group"), "Broadband", "Sub-Group");
    // lines 17 and 18 mature 07-Nov-27 and 28-Jan-33: neither is in "3 to 5 years" (C-S4-3)
    expectDash(width, "5", at("3Y DM"), "3Y DM", NO_3Y);
    expectDash(width, "5", at("YTM"), "YTM", NO_3Y);
    // "Ba3 / BB-" gives BB- (K6b :91-92, :115-120)
    expectComposite(width, "5", at("Composite rating"), "BB-");
  });
  return reply;
}

// ---- item 6 (viewer B, a new root, alias before any other alias)
async function item6(browser) {
  await admin(LIVE_B, settings(BOOK_B));
  await admin(LIVE_B, {
    action: "aliases",
    aliases: [{ name: NAME, borrower_name: "Cortaar Holdco LLC" }],
  });
  await admin(LIVE_B, { action: "mapping", mapping: MAPPING });
  const reply = await waitUntil(
    LIVE_B,
    "a matched issuer (item 6)",
    (r) => (r.market?.matched ?? []).length > 0,
  );
  const fault = windowFault(reply);
  await atWidths(browser, LIVE_B, "6", async (page, box, width) => {
    if (fault) return fail(width, "6", `tenor window: ${fault}`);
    await shown(page, width, "6");
    const { row, at } = await rowCells(box, width, "6");
    expectCell(
      width,
      "6",
      at("L1/L2"),
      "Communications · Telecommunications",
      "L1/L2",
    );
    const dm = at("3Y DM");
    if (
      !dm.startsWith("418bps") ||
      !dm.includes(NO_CURRENCY) ||
      /[▲▼●]/u.test(dm)
    )
      fail(
        width,
        "6",
        `3Y DM reads "${dm}", not 418bps, no median mark, with "${NO_CURRENCY}"`,
      );
    expectCell(width, "6", at("YTM").replace(/\s.*$/u, ""), "7.8%", "YTM"); // telecoms.csv:8
    expectDash(width, "6", at("Δ 1M"), "Δ 1M"); // line 8 writes #N/A N/A
    // 3.5 rule 2: the reason is in the trace drawer, not in the cell's text.
    const deltaAt = row.cells.findIndex((c) => c.heading === "Δ 1M");
    const control = box
      .getByRole("row")
      .filter({ hasNot: page.getByRole("columnheader") })
      .first()
      .locator(":scope > *")
      .nth(deltaAt)
      .getByRole("button");
    if (deltaAt < 0 || (await control.count()) < 1)
      fail(width, "6", "Δ 1M has no trace control");
    else {
      await control.first().click();
      const dialog = page.getByRole("dialog");
      await dialog.waitFor();
      const said = (await dialog.textContent()) ?? "";
      if (!said.includes(NOT_SUPPLIED))
        fail(
          width,
          "6",
          `Δ 1M trace drawer does not carry its reason "${NOT_SUPPLIED}": "${said.slice(0, 160)}"`,
        );
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "detached" });
    }
    expectCell(width, "6", at("L3"), "Wireless", "L3");
    expectCell(width, "6", at("Sub-Group"), "Towers", "Sub-Group");
    expectComposite(width, "6", at("Composite rating"), "B"); // "B2 / B" gives B
  });
}

// ---- item 9 (viewer A, the state of item 5)
const SCREEN = {
  name: "Stressed",
  shared: false,
  view: "trend",
  columns: ["rating", "mkt:dm"],
  sort: null,
  filters: {
    rating: null,
    sector: [],
    tenor: [],
    ranges: {},
    trend: null,
    pathway: [],
    state: [],
    news7d: false,
  },
  notify: { membership: false, levels: [], news: false },
};
async function item9(browser) {
  const made = await request(LIVE_A, "POST", "/connected/screens", SCREEN);
  if (made.status !== 200)
    throw new Error(
      `POST /connected/screens answered ${String(made.status)}: ${made.text.slice(0, 120)}`,
    );
  try {
    await atWidths(browser, LIVE_A, "9", async (page, _box, width) => {
      const cards = async () =>
        page
          .getByRole("region", { name: "Coverage", exact: true })
          .evaluate((region) => {
            const W = region.clientWidth;
            return {
              W,
              c: (W - 11 * 16) / 12,
              cards: [...region.children]
                .filter((e) => e.tagName === "SECTION")
                .map((e) => ({
                  name: e.getAttribute("aria-label") ?? "",
                  width: e.getBoundingClientRect().width,
                })),
            };
          });
      const wide = async (label) => {
        const s = await cards();
        const eight = 8 * s.c + 7 * GAP;
        const four = 4 * s.c + 3 * GAP;
        const issuers = s.cards.find((x) => x.name === "Issuers");
        if (!issuers || !near(issuers.width, eight))
          fail(
            width,
            "9",
            `${label}: Issuers is ${String(issuers?.width)} wide, not 8c+112 = ${String(eight)}`,
          );
        // G-5 (no figure, no card; `scatterHasFigures`, web/src/pages/connected/coverage/panelReaders.ts):
        // item 5's state has no 3Y instrument, so "Scatter against DM" is left out. Every side card
        // drawn must be 4 wide, so Scatter is still checked whenever it is drawn. The top strip
        // "Screens and filters" is 12 columns (spec 2026-11-30-redo-redesign.md:1217), not a side card.
        const sides = s.cards.filter(
          (x) => x.name !== "Issuers" && x.name !== "Screens and filters",
        );
        for (const name of ["Sector averages", "Index statistics", "Trend"])
          if (!sides.some((x) => x.name === name))
            fail(width, "9", `${label}: "${name}" is not drawn`);
        for (const one of sides)
          if (!near(one.width, four))
            fail(
              width,
              "9",
              `${label}: "${one.name}" is ${String(one.width)} wide, not 4c+48 = ${String(four)}`,
            );
        return s;
      };
      await wide("at rest");
      const scroll = await page.evaluate(() => ({
        s: document.documentElement.scrollWidth,
        w: window.innerWidth,
      }));
      if (scroll.s > scroll.w)
        fail(
          width,
          "9",
          `the page scrolls sideways (${String(scroll.s)} > ${String(scroll.w)})`,
        );
      await page
        .getByRole("button", { name: "Expand Index statistics", exact: true })
        .click();
      await page.waitForTimeout(300);
      let s = await cards();
      const big = s.cards.find((x) => x.name === "Index statistics");
      if (!big || !near(big.width, s.W))
        fail(
          width,
          "9",
          `expanded Index statistics is ${String(big?.width)} wide, not W ${String(s.W)}`,
        );
      await page.reload();
      await page
        .getByRole("region", { name: "Coverage", exact: true })
        .waitFor();
      await wide("after reload");
      // a saved screen neither expands a card nor changes a depth (G-6)
      await page.getByRole("button", { name: "Stressed", exact: true }).click();
      await page.waitForTimeout(300);
      await wide("after the saved screen");
      await page
        .getByRole("button", { name: "Expand Index statistics", exact: true })
        .click();
      await page
        .getByRole("group", { name: "Trend depth" })
        .or(page.getByRole("radiogroup", { name: "Trend depth" }))
        .getByRole("radio", { name: "Detailed" })
        .click();
      await page.getByRole("button", { name: "Stressed", exact: true }).click();
      await page.waitForTimeout(300);
      s = await cards();
      const kept = s.cards.find((x) => x.name === "Index statistics");
      if (!kept || !near(kept.width, s.W))
        fail(
          width,
          "9",
          "pressing the saved screen collapsed Index statistics",
        );
      const detailed = await page
        .locator('[aria-label="Trend depth"]')
        .getByRole("radio", { name: "Detailed" })
        .isChecked();
      if (!detailed)
        fail(
          width,
          "9",
          "pressing the saved screen changed Trend's depth from Detailed",
        );
    });
  } finally {
    const id = made.json?.id;
    if (id) await request(LIVE_A, "DELETE", `/connected/screens/${String(id)}`);
  }
}

// ---- item 7 (viewer A): a last good read
async function item7(browser, before) {
  const { writeFileSync } = await import("node:fs");
  writeFileSync(BOOK_A, "these bytes are no workbook\n");
  await admin(LIVE_A, settings(BOOK_A, false));
  await admin(LIVE_A, settings(BOOK_A, true)); // turning it on requests a read (mk:1322, :1335)
  const reply = await waitUntil(
    LIVE_A,
    "market.stale and market.lastError (item 7)",
    (r) => r.market?.stale === true && r.market?.lastError,
  );
  if (reply.market.readAt !== before.market.readAt)
    return fail(
      0,
      "7",
      `the served readAt moved from ${before.market.readAt} to ${String(reply.market.readAt)}: a failed read must keep the last good read`,
    );
  await atWidths(browser, LIVE_A, "7", async (page, box, width) => {
    await checkReadLine(page, width, "7", reply.market.readAt);
    const marks = (el) => el.locator(`[title="${STALE_TITLE}"]`).count();
    const strip = card(page, "Screens and filters");
    // C3-Q6 as ruled: the file is stale: one mark on the strip, one on each card that draws an RV value, none beside a value
    if ((await marks(strip)) !== 1)
      fail(
        width,
        "7",
        `the strip holds ${String(await marks(strip))} stale mark(s), not 1`,
      );
    for (const name of ["Issuers", "Sector averages", "Index statistics"])
      if ((await marks(card(page, name))) !== 1)
        fail(
          width,
          "7",
          `"${name}" holds ${String(await marks(card(page, name)))} stale mark(s), not 1`,
        );
    const beside = await box.evaluate(
      (e, title) =>
        [...e.querySelectorAll("tbody td, [role=gridcell]")].filter((c) =>
          c.querySelector(`[title="${title}"]`),
        ).length,
      STALE_TITLE,
    );
    if (beside !== 0)
      fail(
        width,
        "7",
        `${String(beside)} grid cell(s) carry a stale mark beside a value`,
      );
    const body = await page
      .locator("body")
      .evaluate((b) => b.textContent ?? "");
    if (/Sector not known/u.test(body) || /are not known/u.test(body))
      fail(width, "7", "a stale desk draws 'not known'");
    if (
      (await card(page, "Screens and filters")
        .locator('[role="status"]')
        .count()) !== 0
    )
      fail(width, "7", "a status notice is drawn in the strip");
    const { at } = await rowCells(box, width, "7");
    expectCell(
      width,
      "7",
      at("L1/L2"),
      "Communications · Telecommunications",
      "L1/L2",
    );
    await checkIndexCard(page, width, "7");
  });
}

// ---- item 8: no desk, and a desk that has not read
async function notKnown(page, width, id, why) {
  const strip = card(page, "Screens and filters");
  const notices = await strip
    .locator('[role="status"]')
    .evaluateAll((all) =>
      all.map((n) => (n.textContent ?? "").replace(/\s+/gu, " ").trim()),
    );
  const wanted = `Sector, DM and YTM are not known: ${why}.`;
  if (notices.length !== 1 || notices[0] !== wanted)
    fail(
      width,
      id,
      `the strip's status notices are [${notices.join(" | ")}], not exactly ["${wanted}"]`,
    );
  for (const name of ["Sector averages", "Index statistics"])
    if ((await card(page, name).count()) !== 0)
      fail(width, id, `"${name}" is drawn though the desk is not known`);
  const row = await readRow(
    page.getByRole("region", { name: "Coverage grid" }),
  );
  expectCell(width, id, cellOf(row, "L1/L2").text, "Sector not known", "L1/L2");
  const text = await textOf(strip);
  if (text.includes("RV book · read"))
    fail(width, id, "the strip draws a read line though nothing was read");
}
async function item8(browser) {
  await atWidths(browser, ORIGIN, "8 (synthetic)", (page, _box, width) =>
    notKnown(page, width, "8 (synthetic)", "the RV book is not set up"),
  );
  await atWidths(
    browser,
    LIVE_B,
    "8 (live, before the book)",
    (page, _box, width) =>
      notKnown(
        page,
        width,
        "8 (live, before the book)",
        "the RV book has not been read",
      ),
  );
}

async function liveItems(browser) {
  const steps = [
    ["8", () => item8(browser)],
    ["4", () => item4(browser)],
    ["5", () => item5(browser)],
    ["9", () => item9(browser)],
    ["7", async () => item7(browser, await served(LIVE_A))],
    ["6", () => item6(browser)],
  ];
  for (const [id, run] of steps) {
    try {
      await run();
    } catch (error) {
      fail(0, id, `set-up failed: ${short(error)}`);
    }
  }
}

// CHROMIUM_PATH: optional, for a machine whose installed browser build differs from the pinned playwright.
const browser = await chromium.launch(
  process.env.CHROMIUM_PATH
    ? { executablePath: process.env.CHROMIUM_PATH }
    : {},
);
let notExercised = false;
try {
  for (const width of WIDTHS) {
    try {
      await checkWidth(browser, width);
    } catch (error) {
      fail(width, "setup", `page did not reach the grid: ${short(error)}`);
    }
  }
  const missing = [
    ["LIVE_ORIGIN", LIVE_A],
    ["LIVE_FRESH_ORIGIN", LIVE_B],
    ["RV_WORKBOOK_A", BOOK_A],
    ["RV_WORKBOOK_B", BOOK_B],
  ]
    .filter(([, v]) => !v)
    .map(([k]) => k);
  if (missing.length === 0) await liveItems(browser);
  else if (process.env.KNB_PART1_ONLY !== "1") {
    notExercised = true;
    console.error(`NOT EXERCISED: items 4-9 (missing ${missing.join(", ")})`);
  }
} finally {
  await browser.close();
}
for (const line of failures) console.error(line);
console.error(
  failures.length === 0
    ? "coverage-northbridge-browser: all items passed"
    : `coverage-northbridge-browser: ${String(failures.length)} failure(s)`,
);
process.exit(failures.length > 0 ? 1 : notExercised ? 2 : 0);
