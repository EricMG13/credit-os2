// S6-C1b answer key K-N-B, Part 1 items 1, 2, 3 and 3a: Coverage on the REAL reply of the served
// synthetic Northbridge run (no fixture, no route override), in Chromium via Playwright.
// Source: .superpowers/sdd/s6-coverage/phase-c-plan.md section 8.1 and section 6.1's K-N-B row.
// The controller's key: an implementer never edits it.
//
//   item 1   Grid, row 1: Northbridge's figures and changes in the thirteen default columns
//            (CP-1.md:190-193, :208-211; S6-Q29; C-O18; PC-Q18).        FAILS today (no such headings).
//   item 2   PIN, passes today (L1): after "Open Northbridge Synthetic Group panel" the panel says
//            "Fewer than three issuers have a figure; no quartiles." and draws no quartile mark.
//   item 3   PIN, passes today (L1): none of score, weight, cheap, rich, attractive, improving,
//            deteriorating, recommendation, and no "warm" or "hot", on the whole page at rest and with
//            each expandable card expanded and Detailed (spec 6.5; G-3).
//   item 3a  Grid, row 1, default columns: the row is 32 px high with its Secured lev gap cell, and no
//            cell or control of the row is taller.                         FAILS today (no Secured lev).
// Items 4 onward (the composite rating, the RV book) are section 8.2 and not here: the synthetic
// service has no desk, so its Composite rating cell reads NR (plan fact 15).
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
import { createRequire } from "node:module";

const { chromium } = createRequire(
  new URL("../../../web/package.json", import.meta.url),
)("playwright");

const ORIGIN = process.env.PREVIEW_ORIGIN ?? "http://127.0.0.1:8910";
const WIDTHS = [1440, 1280, 1024];
const NAME = "Northbridge Synthetic Group";
// The reason the typed CP-1 fact states for secured leverage (proof/handoffs/CP-1.md:192, :210).
const REASON = "debt stack gives cumulative leverage by instrument";
// Plan 3.1: the thirteen default headings in order (Part 1; the real reply carries every field).
const HEADINGS = [
  "Issuer",
  "Sector",
  "Composite rating",
  "3Y DM",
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
      if (!secured.text.startsWith("–") || !secured.text.includes(REASON))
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
      if (!secured.text.startsWith("–") || !secured.text.includes(REASON))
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
      fail(width, "setup", `page did not reach the grid: ${short(error)}`);
    }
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
process.exit(failures.length === 0 ? 0 : 1);
