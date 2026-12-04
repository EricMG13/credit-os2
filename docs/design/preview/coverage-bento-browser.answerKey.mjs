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
// Item 8 was added by S6-B7-K (B6b H1, H2).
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
      // Re-keyed (S6-C5c; phase-c-plan.md 6.2): the side stack at rest holds four cards, and
      // "Quartiles and peers" (item 7) is the fifth once an issuer is opened.
      const sides = [
        "Scatter against DM",
        "Sector averages",
        "Index statistics",
        "Trend",
      ].map((n) => byName(s, n));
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
    // Item 8 (S6-B7-K; B6b audit H1 and H2, plan "B6b audit ... task B7"): with the side cards at
    // rest, the Scatter plot is not squashed by its 240 px hint column (H1: ScatterView.tsx grid
    // `grid-cols-[minmax(0,1fr)_240px]` left the plot ~40 px wide at 1440), and no text in the
    // Scatter or Trend card is cut off (H2: `.cs-cov-multiples` clipped the figures to "1.2" at 1024).
    const checkSideCards = async (id) => {
      await load(page);
      await page.waitForTimeout(300);
      const scatter = page.locator('section[aria-label="Scatter against DM"]');
      const plot = scatter.locator('svg[role="img"]').first();
      await plot.waitFor();
      const w = (await plot.boundingBox()).width;
      if (w < 200)
        fail(
          width,
          id,
          `(a) the Scatter plot svg is ${String(w)} px wide, under 200`,
        );
      const ticks = await scatter
        .locator('svg text.cs-cov-tick[text-anchor="middle"]')
        .evaluateAll((els) =>
          els.map((e) => {
            const r = e.getBoundingClientRect();
            return { t: (e.textContent ?? "").trim(), l: r.left, r: r.right };
          }),
        );
      if (ticks.length < 2)
        fail(width, id, `(b) found ${String(ticks.length)} x tick labels`);
      ticks.sort((p, q) => p.l - q.l);
      for (let i = 1; i < ticks.length; i += 1)
        if (ticks[i].l < ticks[i - 1].r)
          fail(
            width,
            id,
            `(b) x tick "${ticks[i - 1].t}" (right ${String(ticks[i - 1].r)}) overlaps "${ticks[i].t}" (left ${String(ticks[i].l)})`,
          );
      for (const name of ["Scatter against DM", "Trend"]) {
        const bad = await page
          .locator(`section[aria-label="${name}"]`)
          .evaluate((card) => {
            const c = card.getBoundingClientRect();
            const out = [];
            const label = (e) =>
              `<${e.tagName.toLowerCase()}${typeof e.className === "string" && e.className ? "." + e.className.split(" ")[0] : ""}> "${(e.textContent ?? "").trim().slice(0, 24)}"`;
            for (const e of card.querySelectorAll("*")) {
              const hasText = [...e.childNodes].some(
                (n) => n.nodeType === 3 && (n.textContent ?? "").trim() !== "",
              );
              const r = e.getBoundingClientRect();
              // A data table inside a scroll box (the plot's text alternative) is reachable by
              // scrolling, so its cells are exempt; the scroll box must still lie inside the card
              // (checked below). Any other text, including text in the card's own scroll body
              // (where the audit's clipped "1.2" figures sat), must lie inside the card.
              const scrollsX = (x) =>
                ["auto", "scroll"].includes(getComputedStyle(x).overflowX);
              let scrolled = false;
              if (e.closest("table"))
                for (
                  let a = e.parentElement;
                  a && a !== card;
                  a = a.parentElement
                )
                  if (scrollsX(a)) scrolled = true;
              // A scroll box not drawn (a closed <details>, compact Trend) is not outside the card; when drawn it is still checked (coordinator T22, 2026-12-02).
              if (
                scrollsX(e) &&
                r.width > 0 &&
                r.height > 0 &&
                (r.left < c.left - 1 || r.right > c.right + 1)
              )
                out.push(
                  `scroll box ${label(e)} spans ${r.left.toFixed(1)}..${r.right.toFixed(1)} outside the card ${c.left.toFixed(1)}..${c.right.toFixed(1)}`,
                );
              if (
                hasText &&
                !scrolled &&
                r.width > 0 &&
                (r.left < c.left - 1 || r.right > c.right + 1)
              )
                out.push(
                  `${label(e)} spans ${r.left.toFixed(1)}..${r.right.toFixed(1)} outside the card ${c.left.toFixed(1)}..${c.right.toFixed(1)}`,
                );
              if (
                e instanceof HTMLElement &&
                e.scrollWidth > e.clientWidth + 1
              ) {
                const ox = getComputedStyle(e).overflowX;
                // A name truncated with an ellipsis (TrendView.tsx:187 `truncate`) shows that it is cut;
                // the audit's defect is a figure cut silently, so only a non-ellipsis clip fails.
                if (
                  (ox === "hidden" || ox === "clip") &&
                  getComputedStyle(e).textOverflow !== "ellipsis"
                )
                  out.push(
                    `${label(e)} is clipped (scrollWidth ${String(e.scrollWidth)} > clientWidth ${String(e.clientWidth)}, overflow-x ${ox})`,
                  );
              }
            }
            return out;
          });
        for (const message of bad) fail(width, id, `(c) "${name}": ${message}`);
      }
    };
    await item(width, "8", () => checkSideCards("8"));
    // Item 8p (S6-B7-K2; B7 re-review M-1): the same checks with the navigation rail pinned open,
    // which narrows the content column (at 1024 the x tick labels overlapped by ~1.5 px). The
    // pointer is moved off the rail so a hover cannot change its state; the rail is unpinned after.
    await item(width, "8p", async () => {
      await load(page);
      const pin = page.getByRole("button", { name: "Pin navigation" });
      await pin.click();
      try {
        if ((await pin.getAttribute("aria-pressed")) !== "true")
          fail(width, "8p", "the rail did not pin");
        await page.mouse.move(700, 500);
        await page.waitForTimeout(500);
        await checkSideCards("8p");
      } finally {
        if ((await pin.getAttribute("aria-pressed")) === "true")
          await pin.click();
        await page.mouse.move(700, 500);
      }
    });
    // Item 9 (S6-B7-K; ruling C-S6-B7): the Issuers card's scroll box ("Coverage grid") fills the
    // card's height up to its own max-height. The audit saw ~1,100 px of empty card under the grid
    // at 1440. Pass: box bottom within 24 px of the card's content bottom, or the box is at its
    // computed max-height.
    await item(width, "9", async () => {
      await load(page);
      await page.waitForTimeout(300);
      const card = page.locator('section[aria-label="Issuers"]');
      const grid = card.getByRole("region", { name: "Coverage grid" });
      await grid.waitFor();
      const m = await grid.evaluate(
        (box, cardEl) => {
          const c = cardEl.getBoundingClientRect();
          const cs = getComputedStyle(cardEl);
          const b = box.getBoundingClientRect();
          const max = parseFloat(getComputedStyle(box).maxHeight);
          return {
            contentBottom:
              c.bottom -
              parseFloat(cs.paddingBottom) -
              parseFloat(cs.borderBottomWidth),
            cardBottom: c.bottom,
            boxBottom: b.bottom,
            height: b.height,
            max: Number.isNaN(max) ? null : max,
            scrollH: box.scrollHeight,
            clientH: box.clientHeight,
          };
        },
        await card.elementHandle(),
      );
      const filled = m.contentBottom - m.boxBottom <= 24;
      const atMax = m.max !== null && Math.abs(m.height - m.max) <= 1;
      // The brief's third pass clause (scrollHeight <= clientHeight, "nothing to fill") is NOT used:
      // a box sized to its content always satisfies it, which is the very state the audit rejected
      // (box 368 px high, card 2048 px high at 1440), so it would make this item unable to fail.
      if (!filled && !atMax)
        fail(
          width,
          "9",
          `the grid box ends at ${m.boxBottom.toFixed(1)}, ${(m.contentBottom - m.boxBottom).toFixed(1)} px above the Issuers card's content bottom ${m.contentBottom.toFixed(1)} (card bottom ${m.cardBottom.toFixed(1)}); box height ${m.height.toFixed(1)}, max-height ${String(m.max)}, scrollHeight ${String(m.scrollH)}, clientHeight ${String(m.clientH)}`,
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
