// S1 acceptance probe. This is the S1 controller's answer key: implementers do not edit it.
//
// Usage:
//   node docs/design/preview/s1-acceptance.cjs --run /report/<id> [--landing a|b|all]
//   PREVIEW_ORIGIN=http://127.0.0.1:8765 (default) names the preview server, as in check-render.cjs.
//   CHROMIUM_PATH (optional) is used by launchBrowser (./test-browser.cjs) as executablePath after
//   installed Chrome and bundled Chromium, for a machine whose Playwright and browser builds differ.
// Prints one line per check, `PASS <id> <detail>` or `FAIL <id> <detail>`. Exits 0 only if every
// selected check passed, 1 otherwise, 2 on bad usage. Each check has its own browser context and
// catches its own error as a FAIL line, so one failing check never hides another.
//
// Landing a (L-S1a): item2-os-dark, item2-os-light, item2-menu, item2-stored-beats-os,
//   item2-init-script, item3-check-render, item3-check-render-stress, item3-screenshot, item7-button-click, item7-keyboard-focus,
//   item11-card-shadow-light, item11-card-shadow-dark, item11-card-shadow-dim.
// Landing b (L-S1b): item4-rail, item5-library, item6-foundation, item8-downside, item9-used-by.
//
// What each id checks:
//   item2-os-dark / item2-os-light: with nothing stored, <html data-theme> follows the OS scheme.
//   item2-menu: the Account menu has a radiogroup "Theme" with System, Light, Dark, Dim (in that
//     order); choosing Dim sets data-theme and localStorage["credit-os:theme"], survives reload,
//     and the radio reads checked when the menu is opened again.
//   item2-stored-beats-os: a stored "light" wins over an OS dark scheme.
//   item2-init-script: /assets/theme-init.js (loaded by index.html) answers 200 as JavaScript on
//     /library and on Overview, and with dim stored and every **/connected-assets/*.js request
//     aborted, /library still gets data-theme="dim" (the theme is set before the app bundle).
//   item3-*: both preview scripts take `--theme light|dark|dim`. Contract for T1: they set the
//     stored choice with addInitScript before navigation, read document.documentElement.dataset.theme
//     after load, print `theme=<measured>` per page and width (check-render) or "theme" in the JSON
//     (screenshot), and check-render records a failure when the measured theme differs.
//   item3-check-render-stress: the same with --stress and --theme dark.
//   item7-button-click: the Overview control "Open issuer calendar" (a link drawn with the Button
//     component; at base it carries the Navy shadow and ring) has box-shadow none at rest, while
//     the mouse is down and after a click. Every visible element the base Button renders (both
//     <a> and <button>; signature: class contains "group relative inline-flex h-max"), the
//     button / [role=button] elements in the top bar and main, and anything aria-pressed or
//     aria-selected are scanned at rest, and up to 10 base Buttons plus the pressed or selected
//     ones are mouse-clicked (a link's navigation is cancelled; a click that navigates is
//     skipped). FAIL when a base Button shows a rgb(10, 10, 10) (Navy) or rgb(29, 78, 216)
//     (brand blue) shadow; other elements (Select trigger, page tabs) only print INFO lines.
//   item7-keyboard-focus: reaching that control by Tab shows a focus ring (outline >= 2px, or a
//     box-shadow with spread >= 2px).
//   item11-card-shadow-*: the first .cs-report-card in main on Overview has a box-shadow in Light
//     and none in Dark and Dim.
//   item4-rail: the 56 px "Areas" rail's first item is the symbol (an img, or a link or button holding it); "Credit OS" shows on hover or focus
//     (width 240) and not at rest; the top bar holds neither the symbol nor "Credit OS".
//   item5-library: no "N issuers . N published" pill and no "State" control on /library.
//   item6-foundation: no "Periods" heading or region on the Financial foundation page; the
//     "Debt maturities" tile is a chart card: 6 of the bento grid's 12 tracks above 1024 px, 8 at
//     1024 (owner O-19, 2026-12-02, S3's sizes approved as built).
//   item8-downside: Overview's "Cost and rate shock" stressed FCF reads exactly "–$5m"; the page
//     text holds neither "5.1250" nor "USD 5.13 million"; neither does any aria-label or <title>/<desc>.
//   item9-used-by: every "Used by" cell on the Evidence sources table is a bare count equal to the
//     number of modules that read that file (the run's snapshot JSON, `evidence.sources[].readBy`;
//     there is no separate file pane at base); the page has no "Read by all". At base Northbridge's
//     sources table has 3 rows, all read by 17 modules, and none shows "Use not recorded" or "Not
//     read by any module" (checked 2026-12-01), so every row must be all digits; a run with such
//     gap rows would need them exempted from the digit rule and asserted to show the words, never 0.
const { launchBrowser } = require("./test-browser.cjs");
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ORIGIN = process.env.PREVIEW_ORIGIN || "http://127.0.0.1:8765";
const ROOT = path.resolve(__dirname, "..", "..", "..");
const THEME_KEY = "credit-os:theme";

function usage(message) {
  console.error(
    `${message}\nusage: s1-acceptance.cjs --run /report/<id> [--landing a|b|all]`,
  );
  process.exit(2);
}

function options(argv) {
  const found = { landing: "all", run: undefined };
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === "--run") found.run = argv[(i += 1)];
    else if (argv[i] === "--landing") found.landing = argv[(i += 1)];
    else usage(`unknown argument ${argv[i]}`);
  }
  if (!found.run || !/^\/report\/[^/#?]+$/.test(found.run))
    usage("--run /report/<id> is required");
  if (!["a", "b", "all"].includes(found.landing))
    usage("--landing is a, b or all");
  return found;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function open(
  browser,
  { scheme = "light", stored, width = 1440, height = 1000 } = {},
) {
  const context = await browser.newContext({
    viewport: { width, height },
    colorScheme: scheme,
  });
  if (stored) {
    await context.addInitScript(
      ([key, value]) => window.localStorage.setItem(key, value),
      [THEME_KEY, stored],
    );
  }
  return { context, page: await context.newPage() };
}

async function settle(page, address) {
  await page.goto(ORIGIN + address);
  await page.waitForSelector("main");
  await page.waitForTimeout(2500);
}

const theme = (page) =>
  page.evaluate(() => document.documentElement.dataset.theme);

// Splits a computed box-shadow into its top-level layers.
const SHADOW_SPLIT = `(s) => {
  const out = []; let depth = 0; let from = 0;
  for (let i = 0; i < s.length; i += 1) {
    if (s[i] === "(") depth += 1;
    else if (s[i] === ")") depth -= 1;
    else if (s[i] === "," && depth === 0) { out.push(s.slice(from, i).trim()); from = i + 1; }
  }
  out.push(s.slice(from).trim());
  return out;
}`;

const CALENDAR = "Open issuer calendar";

function calendarLocator(page) {
  return page
    .getByRole("link", { name: CALENDAR, exact: true })
    .or(page.getByRole("button", { name: CALENDAR, exact: true }))
    .first();
}

function must(condition, message) {
  if (!condition) throw new Error(message);
}

const checks = [];
const add = (landing, id, run) => checks.push({ landing, id, run });

// ---- item 2 -------------------------------------------------------------------------------
for (const [scheme, expected] of [
  ["dark", "dark"],
  ["light", "light"],
]) {
  add("a", `item2-os-${scheme}`, async (browser) => {
    const { context, page } = await open(browser, { scheme });
    try {
      await settle(page, "/library");
      const got = await theme(page);
      must(
        got === expected,
        `data-theme is ${String(got)}, expected ${expected} for an OS ${scheme} scheme`,
      );
      return `OS ${scheme} gives data-theme=${got}`;
    } finally {
      await context.close();
    }
  });
}

add("a", "item2-menu", async (browser) => {
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    await settle(page, "/library");
    const openMenu = async () => {
      await page.getByRole("button", { name: "Account menu" }).click();
      const group = page.getByRole("radiogroup", { name: "Theme" });
      await group.waitFor({ state: "visible", timeout: 4000 }).catch(() => {
        throw new Error('the Account menu has no radiogroup named "Theme"');
      });
      return group;
    };
    let group = await openMenu();
    const snapshot = await group.ariaSnapshot();
    const names = [...snapshot.matchAll(/radio "([^"]+)"/g)].map((m) => m[1]);
    must(
      names.join(",") === "System,Light,Dark,Dim",
      `radios are [${names.join(", ")}], expected [System, Light, Dark, Dim]`,
    );
    await group.getByRole("radio", { name: "Dim", exact: true }).click();
    await page.waitForTimeout(300);
    const after = await theme(page);
    const stored = await page.evaluate(
      (key) => window.localStorage.getItem(key),
      THEME_KEY,
    );
    must(after === "dim", `after choosing Dim, data-theme is ${String(after)}`);
    must(
      stored === "dim",
      `after choosing Dim, ${THEME_KEY} is ${String(stored)}`,
    );
    await page.reload();
    await page.waitForSelector("main");
    await page.waitForTimeout(2500);
    const reloaded = await theme(page);
    must(reloaded === "dim", `after reload, data-theme is ${String(reloaded)}`);
    group = await openMenu();
    const checked = await group
      .getByRole("radio", { name: "Dim", exact: true })
      .isChecked();
    must(checked, "after reload, the Dim radio is not checked");
    return "radios System, Light, Dark, Dim; Dim sets data-theme and storage, survives reload, shows checked";
  } finally {
    await context.close();
  }
});

add("a", "item2-stored-beats-os", async (browser) => {
  const { context, page } = await open(browser, {
    scheme: "dark",
    stored: "light",
  });
  try {
    await settle(page, "/library");
    const got = await theme(page);
    must(
      got === "light",
      `OS dark with stored light gives data-theme=${String(got)}`,
    );
    return "stored light beats OS dark";
  } finally {
    await context.close();
  }
});

add("a", "item2-init-script", async (browser, { run }) => {
  // The before-paint script is web/public/assets/theme-init.js, loaded by index.html.
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    for (const address of ["/library", `${run}#overview`]) {
      const seen = [];
      const listener = (r) => {
        if (r.url().endsWith("/assets/theme-init.js")) {
          seen.push(
            `${String(r.status())} ${r.headers()["content-type"] || "no content-type"}`,
          );
        }
      };
      page.on("response", listener);
      await page.goto(ORIGIN + address);
      await page.waitForSelector("main");
      await page.waitForTimeout(1000);
      page.off("response", listener);
      must(
        seen.length > 0,
        `${address}: no response for a URL ending /assets/theme-init.js`,
      );
      must(
        seen.every(
          (v) => v.startsWith("200 ") && /javascript|ecmascript/i.test(v),
        ),
        `${address}: theme-init.js answered ${seen.join("; ")}`,
      );
    }
  } finally {
    await context.close();
  }
  const blocked = await open(browser, { scheme: "light", stored: "dim" });
  try {
    await blocked.page.route("**/connected-assets/*.js", (route) =>
      route.abort(),
    );
    await blocked.page.goto(`${ORIGIN}/library`, { waitUntil: "load" });
    await blocked.page.waitForTimeout(800);
    const got = await theme(blocked.page);
    must(
      got === "dim",
      `with the app bundle blocked and dim stored, data-theme is ${String(got)}`,
    );
    return "theme-init.js served as JavaScript with 200 on /library and Overview; dim applied with the app bundle blocked";
  } finally {
    await blocked.context.close();
  }
});

// ---- item 3 -------------------------------------------------------------------------------
function runScript(args) {
  return spawnSync("node", args, {
    cwd: ROOT,
    env: process.env,
    encoding: "utf8",
    timeout: 180000,
  });
}

function renderCheck(extra, expected) {
  return async (_browser, { run }) => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "s1-render-"));
    const result = runScript([
      "docs/design/preview/check-render.cjs",
      "--out",
      dir,
      "--widths",
      "1440",
      ...extra,
      "--theme",
      expected,
      `${run}#overview`,
    ]);
    const text = `${result.stdout}${result.stderr}`;
    const seen = [...text.matchAll(/theme=([\w-]+)/g)].map((m) => m[1]);
    must(
      result.status === 0,
      `check-render exited ${String(result.status)}: ${text.slice(-300).trim()}`,
    );
    must(seen.length > 0, "check-render printed no theme=<measured>");
    must(
      seen.every((v) => v === expected),
      `check-render printed theme=${seen.join(",")}`,
    );
    return `exit 0, theme=${seen.join(",")}`;
  };
}

add("a", "item3-check-render", renderCheck([], "dim"));
add("a", "item3-check-render-stress", renderCheck(["--stress"], "dark"));

add("a", "item3-screenshot", async (_browser, { run }) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "s1-shot-"));
  const result = runScript([
    "docs/design/preview/screenshot.cjs",
    `${run}#overview`,
    path.join(dir, "s.png"),
    "1440",
    "--theme",
    "dim",
  ]);
  must(
    result.status === 0,
    `screenshot exited ${String(result.status)}: ${(result.stderr || result.stdout).slice(-300).trim()}`,
  );
  let json;
  try {
    json = JSON.parse(result.stdout.trim().split("\n").pop());
  } catch (error) {
    throw new Error(`screenshot printed no JSON: ${result.stdout.slice(-200)}`);
  }
  must(json.theme === "dim", `screenshot JSON theme is ${String(json.theme)}`);
  return 'exit 0, JSON "theme":"dim"';
});

// ---- item 7 -------------------------------------------------------------------------------
// The base Button (web/src/components/base/buttons/button.tsx) draws both <a> and <button>
// with a class string that begins "group relative inline-flex h-max"; that is its signature.
const BASE_BUTTON = '[class*="group relative inline-flex h-max"]';
const STYLED = /rgba?\((?:10, 10, 10|29, 78, 216)/;

add("a", "item7-button-click", async (browser, { run, info }) => {
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    await settle(page, `${run}#overview`);
    const control = calendarLocator(page);
    await control.waitFor({ state: "visible", timeout: 4000 }).catch(() => {
      throw new Error(
        `no visible link or button named "${CALENDAR}" on Overview`,
      );
    });
    const shadow = () =>
      control.evaluate((el) => getComputedStyle(el).boxShadow);
    const rest = await shadow();
    must(rest === "none", `at rest the control's box-shadow is ${rest}`);
    // Cancel navigation of a real click so the page stays and the style can be read afterwards.
    await control.evaluate((el) =>
      el.addEventListener("click", (e) => e.preventDefault(), true),
    );
    const box = await control.boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    const pressed = await shadow();
    await page.mouse.up();
    await page.waitForTimeout(200);
    const clicked = await shadow();
    must(
      pressed === "none",
      `while the mouse is down the control's box-shadow is ${pressed}`,
    );
    must(
      clicked === "none",
      `after a mouse click the control's box-shadow is ${clicked}`,
    );
    await page.mouse.move(5, 5);
    await page.waitForTimeout(300);

    // Mark every candidate: base Buttons (a and button), plus button / [role=button] in the top
    // bar and main, plus anything pressed or selected.
    const candidates = await page.evaluate(
      ([sig]) => {
        const visible = (el) => {
          const r = el.getBoundingClientRect();
          return (
            r.width > 0 &&
            r.height > 0 &&
            getComputedStyle(el).visibility !== "hidden"
          );
        };
        const nameOf = (el) =>
          (
            el.getAttribute("aria-label") ||
            el.innerText ||
            el.title ||
            el.tagName
          )
            .trim()
            .replace(/\s+/g, " ")
            .slice(0, 60);
        const set = new Set();
        for (const el of document.querySelectorAll(sig)) set.add(el);
        for (const root of [
          document.querySelector("header.cs-topbar"),
          document.querySelector("main"),
        ]) {
          if (root)
            for (const el of root.querySelectorAll('button, [role="button"]'))
              set.add(el);
        }
        for (const el of document.querySelectorAll(
          '[aria-pressed="true"], [aria-selected="true"]',
        ))
          set.add(el);
        const out = [];
        let i = 0;
        for (const el of set) {
          if (!visible(el)) continue;
          el.setAttribute("data-s1-scan", String(i));
          out.push({
            i,
            name: nameOf(el),
            base: el.matches(sig),
            marked: el.matches('[aria-pressed="true"], [aria-selected="true"]'),
            shadow: getComputedStyle(el).boxShadow,
          });
          i += 1;
        }
        return out;
      },
      [BASE_BUTTON],
    );
    must(candidates.length > 0, "the scan found no button to look at");
    const bad = [];
    for (const c of candidates) {
      if (!STYLED.test(c.shadow)) continue;
      if (c.base) bad.push(`${c.name} (rest): ${c.shadow}`);
      else
        info(
          `INFO item7-button-click ${c.name} (rest, not the base Button) ${c.shadow}`,
        );
    }
    // After a mouse click: up to 10 base Buttons and the pressed or selected ones.
    const picks = [
      ...candidates.filter((c) => c.base).slice(0, 10),
      ...candidates.filter((c) => c.marked && !c.base).slice(0, 10),
    ];
    const start = page.url();
    let clickedCount = 0;
    for (const c of picks) {
      const target = page.locator(`[data-s1-scan="${String(c.i)}"]`);
      if ((await target.count()) === 0) continue;
      const tag = await target.evaluate((el) => el.tagName);
      if (tag === "A")
        await target.evaluate((el) =>
          el.addEventListener("click", (e) => e.preventDefault(), true),
        );
      const rect = await target.boundingBox();
      if (!rect) continue;
      await page.mouse.move(rect.x + rect.width / 2, rect.y + rect.height / 2);
      await page.mouse.down();
      await page.mouse.up();
      await page.waitForTimeout(150);
      if (page.url() !== start) {
        info(`INFO item7-button-click ${c.name} skipped: its click navigated`);
        await settle(page, `${run}#overview`);
        continue;
      }
      const after = await target
        .evaluate((el) => getComputedStyle(el).boxShadow)
        .catch(() => null);
      clickedCount += 1;
      if (after !== null && STYLED.test(after)) {
        if (c.base) bad.push(`${c.name} (after click): ${after}`);
        else
          info(
            `INFO item7-button-click ${c.name} (after click, not the base Button) ${after}`,
          );
      }
      await page.keyboard.press("Escape");
      await page.mouse.move(5, 5);
    }
    must(
      bad.length === 0,
      `Navy or brand-blue shadow on a base Button: ${bad.join(" ; ")}`,
    );
    return `calendar link none at rest, pressed and after click; ${String(candidates.length)} controls scanned at rest, ${String(clickedCount)} clicked, none Navy or brand blue`;
  } finally {
    await context.close();
  }
});

add("a", "item7-keyboard-focus", async (browser, { run }) => {
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    await settle(page, `${run}#overview`);
    const control = calendarLocator(page);
    await control.waitFor({ state: "visible", timeout: 4000 }).catch(() => {
      throw new Error(
        `no visible link or button named "${CALENDAR}" on Overview`,
      );
    });
    await control.evaluate((el) =>
      el.setAttribute("data-s1-probe", "calendar"),
    );
    await page.evaluate(() => {
      window.scrollTo(0, 0);
      if (document.activeElement && document.activeElement !== document.body)
        document.activeElement.blur();
    });
    let reached = false;
    for (let i = 0; i < 200 && !reached; i += 1) {
      await page.keyboard.press("Tab");
      reached = await page.evaluate(
        () =>
          document.activeElement?.getAttribute("data-s1-probe") === "calendar",
      );
    }
    must(reached, "Tab did not reach the control in 200 presses");
    const style = await control.evaluate((el, split) => {
      const cs = getComputedStyle(el);
      const layers = cs.boxShadow === "none" ? [] : eval(split)(cs.boxShadow);
      const spreads = layers.map((layer) => {
        const px =
          layer.replace(/rgba?\([^)]*\)/g, "").match(/-?[\d.]+px/g) || [];
        return px.length >= 4 ? Number.parseFloat(px[3]) : 0;
      });
      return {
        outlineStyle: cs.outlineStyle,
        outlineWidth: Number.parseFloat(cs.outlineWidth),
        boxShadow: cs.boxShadow,
        maxSpread: spreads.length ? Math.max(...spreads) : 0,
      };
    }, SHADOW_SPLIT);
    const detail = `outline ${style.outlineStyle} ${String(style.outlineWidth)}px; box-shadow ${style.boxShadow}; max spread ${String(style.maxSpread)}px`;
    const ring =
      (style.outlineStyle !== "none" && style.outlineWidth >= 2) ||
      (style.boxShadow !== "none" && style.maxSpread >= 2);
    must(ring, `no focus ring on keyboard focus: ${detail}`);
    return detail;
  } finally {
    await context.close();
  }
});

// ---- item 11 ------------------------------------------------------------------------------
for (const t of ["light", "dark", "dim"]) {
  add("a", `item11-card-shadow-${t}`, async (browser, { run }) => {
    const { context, page } = await open(browser, {
      scheme: "light",
      stored: t,
    });
    try {
      await settle(page, `${run}#overview`);
      const got = await theme(page);
      const shadow = await page.evaluate(() => {
        const card = [
          ...document.querySelectorAll("main .cs-report-card"),
        ].find((el) => {
          const r = el.getBoundingClientRect();
          return r.width > 0 && r.height > 0;
        });
        return card ? getComputedStyle(card).boxShadow : null;
      });
      must(shadow !== null, "no visible .cs-report-card in main on Overview");
      // Light is judged on the shadow first; Dark and Dim on the theme first, because "none"
      // there means nothing until the theme is actually applied.
      if (t === "light")
        must(shadow !== "none", "Light card has no box-shadow");
      must(got === t, `data-theme is ${String(got)}, expected ${t}`);
      if (t !== "light")
        must(shadow === "none", `${t} card has box-shadow ${shadow}`);
      return `first .cs-report-card box-shadow: ${shadow}`;
    } finally {
      await context.close();
    }
  });
}

// ---- item 4 -------------------------------------------------------------------------------
// The rect, visibility and opacity of the element in `root` whose own text is "Credit OS".
const LABEL_READING = `(root) => {
  const nodes = [...root.querySelectorAll("*")].filter((el) =>
    [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim() === "Credit OS"));
  const box = root.getBoundingClientRect();
  if (nodes.length === 0) return { found: false };
  const el = nodes[0];
  const r = el.getBoundingClientRect();
  let opacity = 1;
  let visible = true;
  for (let e = el; e && e !== root.parentElement; e = e.parentElement) {
    const cs = getComputedStyle(e);
    opacity *= Number.parseFloat(cs.opacity);
    if (cs.visibility === "hidden" || cs.display === "none") visible = false;
  }
  const inside = r.left >= box.left - 1 && r.right <= box.right + 1 && r.width > 0 && r.height > 0;
  return { found: true, visible, opacity, inside };
}`;

add("b", "item4-rail", async (browser) => {
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    await settle(page, "/library");
    await page.mouse.move(1400, 900);
    await page.waitForTimeout(500);
    const nav = page.getByRole("navigation", { name: "Areas", exact: true });
    await nav.waitFor({ state: "attached", timeout: 4000 }).catch(() => {
      throw new Error('no navigation landmark named "Areas"');
    });
    // The expanded rail is the absolute .cs-rail-content overlaying the page; the <nav> keeps its
    // 56 px slot. Content is measured in every state (it is 56 px collapsed, like the nav).
    const content = nav.locator(".cs-rail-content");
    const width = async () => Math.round((await content.boundingBox()).width);
    const label = () =>
      content.evaluate((el, fn) => eval(fn)(el), LABEL_READING);
    const mainX = async () => (await page.locator("main#main").boundingBox()).x;
    const hidden = (r) =>
      !r.found || !r.visible || r.opacity < 0.01 || !r.inside;
    const shown = (r) => r.found && r.visible && r.opacity >= 0.99 && r.inside;
    const near = (w, want) => Math.abs(w - want) <= 1;

    const rest = await width();
    must(
      near(rest, 56),
      `at rest the rail is ${String(rest)} px wide, expected 56`,
    );
    // The brief: "its first item is the logo (img whose src ends symbol.svg)". The first visible
    // img, link or button in the rail is that img, or a link or button holding it.
    const first = await nav.evaluate((el) => {
      const shown = (x) => {
        const r = x.getBoundingClientRect();
        return (
          r.width > 0 &&
          r.height > 0 &&
          getComputedStyle(x).visibility !== "hidden"
        );
      };
      const items = [...el.querySelectorAll("img, a, button")].filter(shown);
      const lead = items[0];
      if (!lead) return { lead: null };
      const img = lead.tagName === "IMG" ? lead : lead.querySelector("img");
      return { lead: lead.tagName, src: img ? img.getAttribute("src") : null };
    });
    must(first.lead !== null, "the rail has no visible img, link or button");
    must(
      first.src !== null && first.src.endsWith("symbol.svg"),
      `the rail's first item (${first.lead}) is not the symbol`,
    );
    const restLabel = await label();
    must(
      hidden(restLabel),
      `"Credit OS" shows at rest: ${JSON.stringify(restLabel)}`,
    );

    const box = await nav.boundingBox();
    const mainXRest = await mainX();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.waitForTimeout(500);
    const hoverWidth = await width();
    const mainXHover = await mainX();
    must(
      mainXHover === mainXRest,
      `on hover main#main moved: x ${String(mainXRest)} at rest, ${String(mainXHover)} hovered`,
    );
    const hoverLabel = await label();
    must(
      near(hoverWidth, 240),
      `on hover the rail is ${String(hoverWidth)} px wide, expected 240`,
    );
    must(
      shown(hoverLabel),
      `on hover "Credit OS" is not shown: ${JSON.stringify(hoverLabel)}`,
    );

    await page.mouse.move(1400, 900);
    await page.reload();
    await page.waitForSelector("main");
    await page.waitForTimeout(2500);
    await page.mouse.move(1400, 900);
    await page.waitForTimeout(500);
    let inNav = false;
    for (let i = 0; i < 50 && !inNav; i += 1) {
      await page.keyboard.press("Tab");
      inNav = await nav.evaluate((el) => el.contains(document.activeElement));
    }
    must(inNav, "Tab did not reach the rail in 50 presses");
    await page.waitForTimeout(500);
    const focusWidth = await width();
    const focusLabel = await label();
    must(
      near(focusWidth, 240),
      `on focus the rail is ${String(focusWidth)} px wide, expected 240`,
    );
    must(
      shown(focusLabel),
      `on focus "Credit OS" is not shown: ${JSON.stringify(focusLabel)}`,
    );

    const bar = await page.evaluate((fn) => {
      const header =
        document.querySelector("header.cs-topbar") ||
        [...document.querySelectorAll('header, [role="banner"]')].find(
          (h) => !h.closest("nav"),
        );
      if (!header) return { header: false };
      return {
        header: true,
        symbol: header.querySelectorAll('img[src$="symbol.svg"]').length,
        label: eval(fn)(header),
      };
    }, LABEL_READING);
    must(
      bar.header,
      "no top bar (header.cs-topbar or banner outside the rail)",
    );
    must(
      bar.symbol === 0,
      `the top bar holds ${String(bar.symbol)} symbol.svg image(s)`,
    );
    must(
      !(bar.label.found && bar.label.visible && bar.label.opacity > 0.01),
      'the top bar shows the text "Credit OS"',
    );
    return `56 px at rest with symbol first and no label; 240 px with label on hover and on focus (${String(hoverWidth)}, ${String(focusWidth)}); top bar holds no logo`;
  } finally {
    await context.close();
  }
});

// ---- item 5 -------------------------------------------------------------------------------
add("b", "item5-library", async (browser) => {
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    await settle(page, "/library");
    // At base the State control is <label for=id>State</label> + <select aria-label="State">
    // (role combobox); the roles below cover its other likely forms.
    const heading = await page
      .getByRole("heading", { name: "Library", exact: true })
      .count();
    must(
      heading > 0,
      "the Library page did not draw (no heading named Library)",
    );
    const text = await page.evaluate(() => document.body.innerText);
    const pill = /\d+ issuers? · \d+ published/.exec(text);
    must(!pill, `the pill is present: "${pill?.[0]}"`);
    const found = [];
    for (const role of ["combobox", "button", "listbox"]) {
      const n = await page
        .getByRole(role, { name: "State", exact: true })
        .count();
      if (n > 0) found.push(`${role} x${String(n)}`);
    }
    const labelled = await page.getByLabel("State", { exact: true }).count();
    if (labelled > 0) found.push(`label x${String(labelled)}`);
    must(
      found.length === 0,
      `a control named "State" is present: ${found.join(", ")}`,
    );
    return "no issuers/published pill; no control named State";
  } finally {
    await context.close();
  }
});

// ---- item 6 -------------------------------------------------------------------------------
add("b", "item6-foundation", async (browser, { run }) => {
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    await settle(page, `${run}#modules/CP-1`);
    const page1 = await page
      .getByRole("heading", { name: "Financial foundation", exact: true })
      .count();
    must(
      page1 > 0,
      "the Financial foundation page did not draw (#modules/CP-1)",
    );
    const headings = await page
      .getByRole("heading", { name: "Periods", exact: true })
      .count();
    const regions = await page
      .getByRole("region", { name: "Periods", exact: true })
      .count();
    must(
      headings === 0 && regions === 0,
      `a Periods card is present (${String(headings)} heading, ${String(regions)} region)`,
    );
    // Debt maturities is a chart card: 6 of the bento grid's 12 tracks above 1024 px, 8 at 1024
    // (owner O-19, 2026-12-02, S3's sizes approved as built).
    const expected = await measureTile(page, 6, "1440");
    const context2 = await open(browser, { scheme: "light", width: 1024 });
    let narrow;
    try {
      await settle(context2.page, `${run}#modules/CP-1`);
      narrow = await measureTile(context2.page, 8, "1024");
    } finally {
      await context2.context.close();
    }
    return `no Periods card; Debt maturities ${expected.toFixed(1)} of 6 tracks at 1440, ${narrow.toFixed(1)} of 8 tracks at 1024`;
  } finally {
    await context.close();
  }
});

// Width of the Debt maturities tile, asserted against N tracks of its grid (+ N-1 gaps).
async function measureTile(page, n, label) {
  const tile = page.getByRole("region", {
    name: "Debt maturities",
    exact: true,
  });
  must(
    (await tile.count()) === 1,
    `found ${String(await tile.count())} regions named "Debt maturities" at ${label}`,
  );
  const measure = await tile.evaluate((el, span) => {
    let grid = el.parentElement;
    for (
      let i = 0;
      i < 12 && grid && getComputedStyle(grid).display !== "grid";
      i += 1
    )
      grid = grid.parentElement;
    if (!grid) return null;
    const cs = getComputedStyle(grid);
    const tracks = cs.gridTemplateColumns
      .split(/\s+/)
      .map((t) => Number.parseFloat(t));
    const gap = Number.parseFloat(cs.columnGap) || 0;
    const sum = tracks.slice(0, span).reduce((a, b) => a + b, 0);
    return {
      tile: el.getBoundingClientRect().width,
      tracks: tracks.length,
      expected: sum + (span - 1) * gap,
    };
  }, n);
  must(measure !== null, "the Debt maturities tile has no grid ancestor");
  must(
    measure.tracks === 12,
    `the grid has ${String(measure.tracks)} tracks at ${label}, expected 12`,
  );
  must(
    Math.abs(measure.tile - measure.expected) <= 2,
    `the Debt maturities tile is ${measure.tile.toFixed(1)} px wide at ${label}; expected ${measure.expected.toFixed(1)} px for ${String(n)} of 12 tracks`,
  );
  return measure.tile;
}

// ---- item 8 -------------------------------------------------------------------------------
add("b", "item8-downside", async (browser, { run }) => {
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    await settle(page, `${run}#overview`);
    // Pinned at base: an <svg> inside <section aria-label="Downside scenarios"> with one
    // <g data-panel="Stressed FCF (USD millions)">. The case labels are <text> at the same x in
    // the order Control, Cost shock, Cost and rate shock; the panel's value <text> elements
    // (class font-mono, not inside [data-axis]) follow the same order. Base reads
    // "-5.1250 (−USD5.13 million)" for the third.
    const read = await page.evaluate(() => {
      const norm = (s) => s.replace(/\s+/g, " ").trim();
      const panel = document.querySelector('g[data-panel^="Stressed FCF"]');
      if (!panel) return { error: 'no <g data-panel="Stressed FCF ...">' };
      const svg = panel.closest("svg");
      const labels = [...svg.querySelectorAll("text")].filter(
        (t) => !panel.contains(t) && !t.closest("g[data-panel]"),
      );
      const target = labels.find((t) =>
        /^Cost and rate\s*shock$/.test(
          norm(t.textContent).replace("rateshock", "rate shock"),
        ),
      );
      if (!target) return { error: 'no case label "Cost and rate shock"' };
      const same = labels.filter(
        (t) => t.getAttribute("x") === target.getAttribute("x"),
      );
      const index = same.indexOf(target);
      const values = [...panel.querySelectorAll("text")].filter(
        (t) =>
          !t.closest("[data-axis]") &&
          /font-mono/.test(t.getAttribute("class") || "") &&
          /fill-text-primary/.test(t.getAttribute("class") || ""),
      );
      const value = values[index];
      return {
        index,
        count: values.length,
        value: value ? norm(value.textContent) : null,
      };
    });
    must(!read.error, read.error);
    must(
      read.value !== null,
      `no stressed FCF value at index ${String(read.index)} of ${String(read.count)}`,
    );
    must(
      read.value === "–$5m",
      `Cost and rate shock stressed FCF reads "${read.value}", expected "–$5m"`,
    );
    const text = await page.evaluate(() => document.body.innerText);
    must(!text.includes("5.1250"), 'the page text still holds "5.1250"');
    must(
      !/USD\s?5\.13\s?million/.test(text),
      'the page text still holds "USD 5.13 million"',
    );
    const accessible = await page.evaluate(() => {
      const found = [];
      for (const el of document.querySelectorAll("[aria-label], title, desc")) {
        const t = el.matches("title, desc")
          ? el.textContent
          : el.getAttribute("aria-label");
        if (t && (t.includes("5.1250") || /USD\s?5\.13\s?million/.test(t))) {
          found.push(
            `${el.tagName.toLowerCase()}: ${t.replace(/\s+/g, " ").slice(0, 120)}`,
          );
        }
      }
      return found;
    });
    must(
      accessible.length === 0,
      `an accessible name still holds the raw figure: ${accessible.join(" ; ")}`,
    );
    return `reads "${read.value}"; no 5.1250 and no USD 5.13 million in the page text`;
  } finally {
    await context.close();
  }
});

// ---- item 9 -------------------------------------------------------------------------------
// Every object in `json` that has a string `name` and an array `readBy`: name -> count.
function readByCounts(json) {
  const counts = new Map();
  const stack = [json];
  for (let visits = 0; stack.length > 0 && visits < 2000000; visits += 1) {
    const node = stack.pop();
    if (Array.isArray(node)) stack.push(...node);
    else if (node && typeof node === "object") {
      if (
        typeof node.name === "string" &&
        Array.isArray(node.readBy) &&
        !counts.has(node.name)
      ) {
        counts.set(node.name, node.readBy.length);
      }
      stack.push(...Object.values(node));
    }
  }
  return counts;
}

add("b", "item9-used-by", async (browser, { run }) => {
  const { context, page } = await open(browser, { scheme: "light" });
  try {
    const folder = decodeURIComponent(run.split("/").pop());
    const response = await page.request.get(
      `${ORIGIN}/connected/snapshot?run=${encodeURIComponent(folder)}`,
    );
    must(
      response.ok(),
      `snapshot request returned ${String(response.status())}`,
    );
    const expected = readByCounts(await response.json());
    must(
      expected.size > 0,
      "the snapshot JSON lists no file with a readBy list",
    );
    // Pinned at base: #evidence/sources draws the "Used by a module" table (caption), whose
    // cell reads "17" then "Read by all 17 modules". There is no separate file pane at base.
    await settle(page, `${run}#evidence/sources`);
    const table = await page.evaluate(() => {
      const t = [...document.querySelectorAll("table")].find((x) =>
        [...x.querySelectorAll("th")].some(
          (h) => h.textContent.trim() === "Used by",
        ),
      );
      if (!t) return null;
      const heads = [...t.querySelectorAll("thead th")].map((h) =>
        h.textContent.trim(),
      );
      const column = heads.indexOf("Used by");
      return [...t.querySelectorAll("tbody tr")].map((row) => ({
        file: row.children[0].innerText.split("\n")[0].trim(),
        used: row.children[column]
          ? row.children[column].innerText.trim()
          : null,
      }));
    });
    must(
      table !== null,
      'no table with a "Used by" column on #evidence/sources',
    );
    must(
      table.length >= 3,
      `the table has ${String(table.length)} rows, expected at least 3`,
    );
    for (const row of table.slice(0, 1000)) {
      must(
        row.used !== null && /^\d+$/.test(row.used),
        `"${row.file}": Used by reads "${String(row.used)}", expected a bare count`,
      );
      must(
        expected.has(row.file),
        `"${row.file}": not in the snapshot's evidence sources`,
      );
      must(
        Number(row.used) === expected.get(row.file),
        `"${row.file}": Used by is ${row.used}, the snapshot lists ${String(expected.get(row.file))} modules`,
      );
    }
    const text = await page.evaluate(() => document.body.innerText);
    must(!text.includes("Read by all"), 'the page still says "Read by all"');
    return `${String(table.length)} rows, each a bare count equal to its readBy length; no "Read by all"`;
  } finally {
    await context.close();
  }
});

(async () => {
  const { run, landing } = options(process.argv.slice(2));
  const chosen = checks.filter(
    (c) => landing === "all" || c.landing === landing,
  );
  const browser = await launchBrowser();
  let failed = 0;
  try {
    for (const check of chosen) {
      try {
        const detail = await check.run(browser, {
          run,
          info: (line) => console.log(line),
        });
        console.log(`PASS ${check.id} ${detail}`);
      } catch (error) {
        failed += 1;
        console.log(
          `FAIL ${check.id} ${String(
            error && error.message ? error.message : error,
          )
            .replace(/\u001b\[[0-9;]*m/g, "")
            .trim()
            .replace(/\s*\n\s*/g, " / ")}`,
        );
      }
    }
  } finally {
    await browser.close();
  }
  process.exit(failed === 0 ? 0 : 1);
})();
