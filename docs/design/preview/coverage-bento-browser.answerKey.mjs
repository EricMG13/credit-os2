// S6-B0c answer key K4-B: the Coverage bento in a real browser (Chromium via Playwright).
// Source: .superpowers/sdd/s6-coverage/phase-b-s2-plan.md section 6, "K4-B", with S6-Q2 (an
// expanded card sits just under the strip; focus moves to its heading and Collapse returns focus
// to Expand) and G-24 / G-6 (spans 12/8/4/12; depth and expansion are never stored or saved).
// The controller's key: an implementer never edits it.
//
// Run (from the repo root; no provider, no paid run):
//   1. build the app:      (cd web && CREDIT_OS_OUT_DIR=/tmp/cov-dist node scripts/build.mjs)
//   2. serve it (synthetic, network-disabled proof service on an EMPTY root, path <= 80 chars):
//        PYTHONPATH=src:. .venv/bin/python -m proof.serve --root /tmp/cov-root --web /tmp/cov-dist --port 8792
//      (from the repo root; see docs/design/preview/README.md)
//   3. run the key:        PREVIEW_ORIGIN=http://127.0.0.1:8792 node docs/design/preview/coverage-bento-browser.answerKey.mjs
//      (CHROMIUM_PATH=<browser executable> if the installed browser differs from the pinned playwright)
// Exit 0: every item passed at 1440, 1280 and 1024 x 900. Exit 1: one `FAIL` line per failure.
//
// The Coverage reply is replaced by docs/design/preview/coverage-fixture.cjs; /connected/screens returns
// one saved screen, "Stressed", view "trend". W = the "Coverage" region's clientWidth and
// c = (W - 11 * 16) / 12 (gap 16 px, theme.css:367). A card is a `section` that is a direct child
// of that region, named by its aria-label. Every failure is recorded and printed, never swallowed.
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = createRequire(
  new URL("../../../web/package.json", import.meta.url),
)("playwright");
const { reply } = require("./coverage-fixture.cjs");

const ORIGIN = process.env.PREVIEW_ORIGIN ?? "http://127.0.0.1:8765";
const WIDTHS = [1440, 1280, 1024];
const GAP = 16;
const A_NAME = "Issuer A Holdings International Limited"; // coverage-fixture.cjs longName("a")
const SCREEN = {
  id: "1",
  name: "Stressed",
  owner: "u",
  shared: false,
  deskDefault: false,
  view: "trend",
  periodGroup: null,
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

const failures = [];
const fail = (width, id, message) => {
  failures.push(`FAIL ${String(width)}px item ${id}: ${message}`);
};
const near = (a, b, tol = 1) => Math.abs(a - b) <= tol;
const short = (error) =>
  error instanceof Error ? error.message.split("\n")[0] : String(error);

async function item(width, id, body) {
  try {
    await body();
  } catch (error) {
    fail(width, id, `threw: ${short(error)}`);
  }
}

async function load(page) {
  await page.goto(`${ORIGIN}/coverage`);
  await page.getByRole("heading", { name: "Coverage", exact: true }).waitFor();
  await page
    .getByRole("region", { name: "Coverage", exact: true })
    .waitFor({ timeout: 10000 });
}

/** The cards in DOM order with their geometry, plus W and c. */
const readCards = (page) =>
  page
    .getByRole("region", { name: "Coverage", exact: true })
    .evaluate((region) => {
      const W = region.clientWidth;
      const cards = [...region.children]
        .filter((e) => e.tagName === "SECTION")
        .map((e) => {
          const r = e.getBoundingClientRect();
          return {
            name: e.getAttribute("aria-label") ?? "",
            left: r.left,
            right: r.right,
            top: r.top,
            bottom: r.bottom,
            width: r.width,
            height: r.height,
            overflow: e.scrollHeight > e.clientHeight + 1,
          };
        });
      return { W, c: (W - 11 * 16) / 12, cards };
    });

const byName = (state, name) => {
  const card = state.cards.find((x) => x.name === name);
  if (!card)
    throw new Error(
      `no card named "${name}" (cards: ${state.cards.map((x) => x.name).join(" | ") || "none"})`,
    );
  return card;
};

const active = (page) =>
  page.evaluate(() => {
    const a = document.activeElement;
    return {
      tag: a.tagName.toLowerCase(),
      role: a.getAttribute("role"),
      text: (a.textContent ?? "").trim(),
      label: a.getAttribute("aria-label"),
    };
  });
const isHeading = (a, text) =>
  (/^h[1-6]$/.test(a.tag) || a.role === "heading") && a.text === text;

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
  await page.route("**/connected/screens", (route) =>
    route.fulfill({ json: { screens: [SCREEN] } }),
  );
  return { context, page };
}

async function checkWidth(browser, width) {
  const { context, page } = await openPage(browser, width);
  try {
    await item(width, "setup", () => load(page));

    await item(width, "1", async () => {
      const s = await readCards(page);
      const strip = byName(s, "Screens and filters");
      const issuers = byName(s, "Issuers");
      const sides = ["Scatter against DM", "Trend"].map((n) => byName(s, n));
      if (!near(strip.width, s.W))
        fail(
          width,
          "1",
          `"Screens and filters" is ${String(strip.width)} wide, not W ${String(s.W)}`,
        );
      const eight = 8 * s.c + 7 * GAP;
      if (!near(issuers.width, eight))
        fail(
          width,
          "1",
          `"Issuers" is ${String(issuers.width)} wide, not 8c+112 = ${String(eight)}`,
        );
      const four = 4 * s.c + 3 * GAP;
      for (const card of sides) {
        if (!near(card.width, four))
          fail(
            width,
            "1",
            `"${card.name}" is ${String(card.width)} wide, not 4c+48 = ${String(four)}`,
          );
        if (!near(card.left, issuers.right + GAP))
          fail(
            width,
            "1",
            `"${card.name}" left ${String(card.left)} != Issuers right + 16 = ${String(issuers.right + GAP)}`,
          );
        if (card.top > issuers.bottom)
          fail(
            width,
            "1",
            `"${card.name}" top ${String(card.top)} is below the Issuers card's bottom ${String(issuers.bottom)}`,
          );
      }
      const wide = await page.evaluate(() => ({
        s: document.documentElement.scrollWidth,
        w: window.innerWidth,
      }));
      if (wide.s > wide.w)
        fail(
          width,
          "1",
          `the page scrolls sideways (${String(wide.s)} > ${String(wide.w)})`,
        );
    });

    await item(width, "2", async () => {
      await page.waitForTimeout(300);
      const { cards } = await readCards(page);
      if (cards.length === 0) throw new Error("no cards");
      for (const x of cards) {
        if (x.overflow)
          fail(width, "2", `"${x.name}" content overflows its card`);
        const n = Math.round((x.height + GAP) / 48);
        if (n < 1 || !near(x.height, 48 * n - GAP))
          fail(
            width,
            "2",
            `"${x.name}" is ${String(x.height)} high, not 48n - 16 for a whole n`,
          );
      }
      for (let i = 0; i < cards.length; i += 1) {
        for (let j = i + 1; j < cards.length; j += 1) {
          const a = cards[i],
            b = cards[j];
          if (
            a.left < b.right &&
            b.left < a.right &&
            a.top < b.bottom &&
            b.top < a.bottom
          ) {
            fail(width, "2", `"${a.name}" and "${b.name}" intersect`);
          }
        }
      }
    });

    await item(width, "3", async () => {
      await load(page);
      await page
        .getByRole("button", { name: "Expand Trend", exact: true })
        .click();
      await page.waitForTimeout(300);
      const s = await readCards(page);
      const strip = byName(s, "Screens and filters");
      const trend = byName(s, "Trend");
      const issuers = byName(s, "Issuers");
      if (!near(trend.width, s.W))
        fail(
          width,
          "3",
          `expanded "Trend" is ${String(trend.width)} wide, not W ${String(s.W)}`,
        );
      if (!near(trend.top, strip.bottom + GAP))
        fail(
          width,
          "3",
          `expanded "Trend" top ${String(trend.top)} != strip bottom + 16 = ${String(strip.bottom + GAP)}`,
        );
      if (!(issuers.top >= trend.bottom + GAP - 1))
        fail(
          width,
          "3",
          `"Issuers" top ${String(issuers.top)} is not below Trend's bottom + 16 (${String(trend.bottom + GAP)})`,
        );
      if (!near(issuers.width, 8 * s.c + 7 * GAP))
        fail(
          width,
          "3",
          `"Issuers" is ${String(issuers.width)} wide while Trend is expanded, not 8c+112`,
        );
      const a = await active(page);
      if (!isHeading(a, "Trend"))
        fail(
          width,
          "3",
          `after Expand, focus is on <${a.tag}> "${a.text.slice(0, 30)}", not the heading "Trend"`,
        );
      await page
        .getByRole("button", { name: "Collapse Trend", exact: true })
        .click();
      await page.waitForTimeout(300);
      const after = byName(await readCards(page), "Trend");
      if (!near(after.width, 4 * s.c + 3 * GAP))
        fail(
          width,
          "3",
          `collapsed "Trend" is ${String(after.width)} wide, not 4c+48`,
        );
      const focused = await page
        .getByRole("button", { name: "Expand Trend", exact: true })
        .evaluate((e) => e === document.activeElement);
      if (!focused)
        fail(
          width,
          "3",
          `after Collapse, focus is not on the button "Expand Trend"`,
        );
    });

    await item(width, "4", async () => {
      await load(page);
      await page
        .getByRole("button", { name: "Expand Trend", exact: true })
        .click();
      await page.reload();
      await page
        .getByRole("region", { name: "Coverage", exact: true })
        .waitFor({ timeout: 10000 });
      const s = await readCards(page);
      const trend = byName(s, "Trend");
      if (!near(trend.width, 4 * s.c + 3 * GAP))
        fail(
          width,
          "4",
          `after reload "Trend" is ${String(trend.width)} wide, not 4c+48 (an expansion must not be kept)`,
        );
    });

    await item(width, "5", async () => {
      const compactEverywhere = async (label) => {
        const groups = page.locator('[aria-label$=" depth"]');
        const n = await groups.count();
        if (n < 2)
          fail(
            width,
            "5",
            `${label}: expected the depth groups of Scatter and Trend, found ${String(n)}`,
          );
        for (let i = 0; i < n; i += 1) {
          const name = await groups.nth(i).getAttribute("aria-label");
          if (
            !(await groups
              .nth(i)
              .getByRole("radio", { name: "Compact" })
              .isChecked())
          )
            fail(
              width,
              "5",
              `${label}: "${name}" does not have Compact checked`,
            );
        }
      };
      await load(page);
      await page.getByRole("button", { name: "Stressed", exact: true }).click();
      await page.waitForTimeout(300);
      let s = await readCards(page);
      for (const x of s.cards) {
        if (x.name !== "Screens and filters" && near(x.width, s.W))
          fail(
            width,
            "5",
            `after the saved screen "${x.name}" is W wide (expanded)`,
          );
      }
      await compactEverywhere("saved screen");
      // The brief's second case: an expanded Scatter and a Detailed Trend survive pressing the screen.
      await load(page);
      await page
        .getByRole("button", { name: "Expand Scatter against DM", exact: true })
        .click();
      await page
        .getByRole("group", { name: "Trend depth" })
        .or(page.getByRole("radiogroup", { name: "Trend depth" }))
        .getByRole("radio", { name: "Detailed" })
        .click();
      await page.getByRole("button", { name: "Stressed", exact: true }).click();
      await page.waitForTimeout(300);
      s = await readCards(page);
      if (!near(byName(s, "Scatter against DM").width, s.W))
        fail(
          width,
          "5",
          `pressing the saved screen collapsed "Scatter against DM"`,
        );
      const detailed = await page
        .locator('[aria-label="Trend depth"]')
        .getByRole("radio", { name: "Detailed" })
        .isChecked();
      if (!detailed)
        fail(
          width,
          "5",
          `pressing the saved screen changed Trend's depth from Detailed`,
        );
    });

    await item(width, "6", async () => {
      await load(page);
      const button = page.getByRole("button", {
        name: "2 with no end date",
        exact: true,
      });
      const r = await button.evaluate((e) => {
        const b = e.getBoundingClientRect();
        return { w: b.width, h: b.height };
      });
      if (r.w < 32 || r.h < 32)
        fail(
          width,
          "6",
          `"2 with no end date" is ${String(r.w)} x ${String(r.h)}, under 32 x 32`,
        );
      await page.evaluate(() => {
        document.activeElement?.blur();
      });
      let reached = false;
      for (let i = 0; i < 60 && !reached; i += 1) {
        await page.keyboard.press("Tab");
        reached = await button.evaluate((e) => e === document.activeElement);
      }
      if (!reached)
        return fail(
          width,
          "6",
          `"2 with no end date" is not reachable with Tab within 60 presses`,
        );
      await page.keyboard.press("Enter");
      const dialog = page.getByRole("dialog", {
        name: "Issuers with no end date",
      });
      await dialog.waitFor();
      const items = await dialog.getByRole("listitem").allTextContents();
      if (
        JSON.stringify(items.map((t) => t.trim())) !==
        JSON.stringify(["Issuer Y", "Issuer Z"])
      )
        fail(
          width,
          "6",
          `the list reads ${JSON.stringify(items)}, not ["Issuer Y","Issuer Z"]`,
        );
    });

    await item(width, "7", async () => {
      await load(page);
      const open = page.getByRole("button", {
        name: `Open ${A_NAME} panel`,
        exact: true,
      });
      await open.click();
      await page.waitForTimeout(300);
      const s = await readCards(page);
      const issuers = byName(s, "Issuers");
      const card = byName(s, "Quartiles and peers");
      if (!near(card.width, 4 * s.c + 3 * GAP))
        fail(
          width,
          "7",
          `"Quartiles and peers" is ${String(card.width)} wide, not 4c+48`,
        );
      if (!near(card.left, issuers.right + GAP))
        fail(
          width,
          "7",
          `"Quartiles and peers" is not in the side stack (left ${String(card.left)} != ${String(issuers.right + GAP)})`,
        );
      const a = await active(page);
      if (
        !(/^h[1-6]$/.test(a.tag) || a.role === "heading") ||
        !a.text.startsWith("Issuer A")
      )
        fail(
          width,
          "7",
          `after opening the panel, focus is on <${a.tag}> "${a.text.slice(0, 30)}", not the heading of issuer a`,
        );
      await page
        .getByRole("button", { name: "Close panel", exact: true })
        .click();
      await page.waitForTimeout(300);
      const back = await open.evaluate((e) => e === document.activeElement);
      if (!back)
        fail(
          width,
          "7",
          `"Close panel" did not return focus to the row's "Open ... panel" button`,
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
      fail(width, "setup", short(error));
    }
  }
} finally {
  await browser.close();
}
for (const line of failures) console.error(line);
console.error(
  failures.length === 0
    ? "coverage-bento-browser: all items passed"
    : `coverage-bento-browser: ${String(failures.length)} failure(s)`,
);
process.exit(failures.length === 0 ? 0 : 1);
