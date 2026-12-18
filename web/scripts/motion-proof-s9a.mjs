import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { animationCounts, installProbe, motionState } from "./motion-probe.mjs";

const tableName = { name: "Screener table", exact: true };
const queryPath = "**/connected/coverage/query";
const cases = [
  ["light", 1440],
  ["dim", 1440],
  ["dark", 1440],
  ["light", 1024],
];
const fixtureRows = Array.from({ length: 500 }, (_, index) => {
  const key = "s9a-" + String(index + 1).padStart(3, "0");
  return {
    key,
    issuerKey: key,
    name: "Issuer " + key.slice(4),
    runState: "Delivered",
    runSector: index % 2 ? "Energy" : "Technology",
    runFolder: key + "-full",
  };
});

function coverageUrl(endpoint, issuer) {
  const url = new URL("/coverage", endpoint);
  url.searchParams.set("lens", "screener");
  url.searchParams.set("metric", "run.sector");
  if (issuer) url.searchParams.set("issuer", issuer);
  return url.href;
}

function installScreenerProbe(installProbe, animationCounts, motionState) {
  if (!window.__motionProbe) installProbe(animationCounts, motionState);
  const ready = new MutationObserver(() => {
    const table = document.querySelector(':is(table, [role="table"])[aria-label="Screener table"]');
    if (!table?.querySelector('input[aria-label="Select all matching rows"]:enabled')) return;
    ready.disconnect();
    window.__s9aMountAnimationCount = animationCounts(
      document.getAnimations(),
      table,
    ).animationCount;
    // Webfont swaps change text geometry. Check timed animations before waiting for fonts.
    window.__s9aFirstPaint = document.fonts.ready.then(() => window.__motionProbe.sample(table));
  });
  ready.observe(document, { subtree: true, childList: true, attributes: true });
}

async function configure(page, theme, width, reduced) {
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ reducedMotion: reduced ? "reduce" : "no-preference" });
  await page.addInitScript((theme) => localStorage.setItem("credit-os:theme", theme), theme);
  await page.addInitScript(
    `(${installScreenerProbe})(${installProbe}, ${animationCounts}, ${motionState});`,
  );
}

async function screener(page, theme) {
  await page.locator("html[data-theme=" + theme + "]").waitFor();
  const workspace = page.getByRole("region", { name: "Screener workspace", exact: true });
  const table = workspace.getByRole("table", tableName);
  await table.getByRole("checkbox", { name: "Select all matching rows" }).waitFor();
  assert.equal(
    await workspace.locator("table, thead, tbody, tr, th, td").count(),
    0,
    "D645 native tags",
  );
  assert.equal(await table.evaluate((element) => element.tagName), "DIV");
  assert.equal(await table.getByRole("rowgroup").count(), 2);
  assert.equal(await workspace.getByRole("grid").count(), 0);
  return { workspace, table, frame: workspace.getByRole("region", tableName) };
}

async function noMotion(page, table) {
  await page.waitForFunction(() => Boolean(window.__s9aFirstPaint));
  assert.equal(
    await page.evaluate(() => window.__s9aMountAnimationCount),
    0,
    "table mount animation",
  );
  const probe = await page.evaluate(() => window.__s9aFirstPaint);
  assert.ok(
    probe.frames >= 30 && probe.settled && !probe.overflow,
    "first paint must be sampled within probe bounds",
  );
  assert.equal(
    probe.state,
    "still",
    JSON.stringify({
      changed: probe.changed,
      membership: probe.membership,
      styleMutations: probe.styleMutations,
      animationCount: probe.animationCount,
    }),
  );
  assert.equal(await table.locator("[data-motion]").count(), 0);
  const diagnostics = await page.evaluate(() => window.__motionProbe.diagnostics);
  assert.deepEqual(diagnostics.csp, []);
  assert.equal(diagnostics.styleElementsAdded, 0);
  return { frames: probe.frames, ...diagnostics };
}

async function geometry(frame) {
  return frame.evaluate((node) => {
    const rows = [...node.querySelectorAll('[role="row"]')];
    const [head, first] = rows;
    const headRect = head.getBoundingClientRect();
    return {
      top: node.scrollTop,
      height: node.clientHeight,
      viewportWidth: node.clientWidth,
      width: node.scrollWidth,
      header: { y: headRect.top, width: headRect.width },
      rows: rows
        .slice(1)
        .map((row) => [
          Number(row.getAttribute("aria-rowindex")),
          row.getBoundingClientRect().height,
          getComputedStyle(row).display,
        ]),
      headerMargin: getComputedStyle(head.querySelector('[role="columnheader"]')).scrollMarginTop,
      bodyMargins: [first, first.querySelector('[role="cell"]')].map(
        (element) => getComputedStyle(element).scrollMarginTop,
      ),
      spacers: [...node.querySelectorAll('div[aria-hidden="true"]')]
        .filter((element) => element.style.height)
        .map((element) => [parseFloat(element.style.height), getComputedStyle(element).gridColumn]),
      scrollPadding: getComputedStyle(node).scrollPaddingTop,
    };
  });
}

async function checkWindow(page, table, frame) {
  assert.equal(await table.getAttribute("aria-rowcount"), "501");
  assert.equal(await table.getAttribute("aria-colcount"), "3");
  const key = await table.ariaSnapshot();
  const initiallyRendered = (await table.getByRole("row").count()) - 1;
  assert.match(key, /table "Screener table":/);
  const accessibleRows = key.split("\n").filter((line) => /^\s*- row /.test(line));
  assert.equal(accessibleRows.length, initiallyRendered + 1);
  assert.match(accessibleRows[0], /Select all matching rows.*Issuer.*Sector/);
  for (let i = 1; i <= initiallyRendered; i++)
    assert.match(accessibleRows[i], new RegExp("Select Issuer " + String(i).padStart(3, "0")));

  await frame.scrollIntoViewIfNeeded();
  const before = await geometry(frame);
  await frame.evaluate((node) => {
    node.scrollTop = 1380;
  });
  await page.waitForFunction(
    () =>
      Number(
        document
          .querySelector(
            '[role="table"][aria-label="Screener table"] [role="row"][aria-rowindex]:not([aria-rowindex="1"])',
          )
          ?.getAttribute("aria-rowindex"),
      ) === 24,
  );
  const after = await geometry(frame);
  assert.ok(after.top - before.top >= 500);
  assert.ok(
    Math.abs(after.header.y - before.header.y) < 1,
    "sticky header holds while the window scrolls",
  );
  for (const state of [before, after]) {
    assert.ok(state.height > 0);
    assert.ok(
      state.header.width >= state.width - 1 && state.header.width >= state.viewportWidth - 1,
    );
    assert.ok(state.rows.length > 0 && state.rows.length <= Math.ceil(state.height / 46) + 17);
    for (const [offset, [index, height, display]] of state.rows.entries()) {
      assert.equal(index, state.rows[0][0] + offset);
      assert.equal(height, 46);
      assert.notEqual(display, "contents");
    }
    assert.equal(state.headerMargin, "0px");
    assert.ok(state.scrollPadding === "auto" || state.scrollPadding === "0px");
    assert.ok(state.bodyMargins.every((margin) => parseFloat(margin) > 0));
    assert.ok(state.spacers.every(([, column]) => column === "1 / -1"));
    assert.equal(
      state.spacers.reduce((sum, [height]) => sum + height, state.rows.length * 46),
      23000,
    );
  }
  assert.ok(after.rows[0][0] > before.rows[0][0]);
  return {
    initialWindow: before.rows.length,
    scrolledWindow: after.rows.length,
    top: after.top,
    accessibility: key,
  };
}

async function checkSortAndChooser(page, table, frame) {
  for (const [name, order, first] of [
    ["Issuer", "descending", "500"],
    ["Sector", "ascending", "002"],
    ["Sector", "descending", "001"],
  ]) {
    const column = table.getByRole("columnheader", { name, exact: true });
    await column.getByRole("button", { name, exact: true }).click();
    await table
      .locator('[role="row"][aria-rowindex="2"]')
      .getByRole("checkbox", { name: "Select Issuer " + first, exact: true })
      .waitFor();
    assert.equal(await column.getAttribute("aria-sort"), order);
    assert.equal(await frame.evaluate((node) => node.scrollTop), 0);
  }
  const chooser = page.getByRole("button", { name: "Columns 2", exact: true });
  await chooser.click();
  await page.getByRole("checkbox", { name: "Currency", exact: true }).check();
  const currency = table.getByRole("columnheader", { name: "Currency", exact: true });
  await currency.waitFor();
  assert.equal(await table.getAttribute("aria-colcount"), "4");
  await page.getByRole("checkbox", { name: "Currency", exact: true }).uncheck();
  await currency.waitFor({ state: "detached" });
  assert.equal(await table.getAttribute("aria-colcount"), "3");
}

async function readExport(page, label) {
  const [download, response] = await Promise.all([
    page.waitForEvent("download"),
    page.waitForResponse(
      (res) =>
        new URL(res.url()).pathname === "/connected/coverage/export" &&
        res.request().method() === "POST",
    ),
    page.getByRole("button", { name: label, exact: true }).click(),
  ]);
  assert.equal(response.status(), 200);
  assert.equal(download.suggestedFilename(), "coverage-issuers.csv");
  const bytes = await readFile(await download.path());
  assert.deepEqual(bytes, await response.body(), "the file must match the service's exact bytes");
  const payload = response.request().postDataJSON();
  assert.deepEqual(payload.columns, ["issuer.name", "run.sector"]);
  assert.deepEqual(payload.sort, [{ field: "issuer.name", dir: "asc" }]);
  assert.equal(bytes.toString("utf8").split("\n")[0], "issuer.name,run.sector");
  return { bytes, payload };
}

async function checkLiveActions(page, table, frame, issuerName, issuerKey) {
  const selectAll = table.getByRole("checkbox", { name: "Select all matching rows" });
  const firstRow = table.getByRole("row").nth(1);
  await frame.focus();
  for (const control of [
    selectAll,
    table.getByRole("button", { name: "Issuer", exact: true }),
    table.getByRole("button", { name: "Sector", exact: true }),
    firstRow.getByRole("checkbox"),
    firstRow.getByRole("link"),
    firstRow.getByRole("button", { name: /^Open details for / }),
  ]) {
    await page.keyboard.press("Tab");
    await control.and(page.locator(":focus")).waitFor();
  }
  const row = table.getByRole("row").filter({
    has: page.getByRole("checkbox", { name: "Select " + issuerName, exact: true }),
  });
  const details = row.getByRole("button", { name: "Open details for " + issuerName, exact: true });
  const dialog = page.getByRole("dialog", { name: "Issuer inspector" });
  for (const [target, returnsTo] of [
    [row.getByRole("cell").last(), frame],
    [details, details],
  ]) {
    await returnsTo.focus();
    await target.click();
    await dialog.getByRole("heading", { name: issuerName, exact: true }).waitFor();
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
    await returnsTo.and(page.locator(":focus")).waitFor();
  }
  const full = await readExport(page, "Export CSV");
  await row.getByRole("checkbox", { name: "Select " + issuerName, exact: true }).check();
  const actions = page.getByRole("region", { name: "Selection actions" });
  await actions.getByText("1 selected", { exact: true }).waitFor();
  const selected = await readExport(page, "Export selected CSV");
  const leaf = { op: "in", field: "issuer.key", values: [issuerKey] };
  assert.deepEqual(selected.payload, {
    ...full.payload,
    filter: full.payload.filter ? { op: "and", children: [full.payload.filter, leaf] } : leaf,
  });
  const [header, data, ...remaining] = selected.bytes.toString("utf8").split("\n");
  assert.equal(header, "issuer.name,run.sector");
  assert.ok(data.includes(issuerName));
  assert.deepEqual(remaining, [""]);
  assert.ok(full.bytes.toString("utf8").split("\n").includes(data));
}

async function checkReadability(page, table, media, capture) {
  await page.emulateMedia(media);
  await table.getByRole("columnheader", { name: "Issuer", exact: true }).waitFor();
  const row = table.locator('[role="row"][aria-current="true"]');
  await row.waitFor();
  await table.screenshot({ path: capture });
  const ratios = await row.evaluate((row) => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const rgba = (value) => {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = value;
      ctx.fillRect(0, 0, 1, 1);
      return ctx.getImageData(0, 0, 1, 1).data;
    };
    const over = (top, bottom) =>
      bottom.map((channel, i) => (top[i] * top[3] + channel * (255 - top[3])) / 255);
    function background(node) {
      return node
        ? over(rgba(getComputedStyle(node).backgroundColor), background(node.parentElement))
        : [...rgba("Canvas").slice(0, 3)];
    }
    function luminance(rgb) {
      const [r, g, b] = rgb.map((byte) => {
        const v = byte / 255;
        return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    }
    function contrast(a, b) {
      const x = luminance(a);
      const y = luminance(b);
      return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
    }
    const table = row.closest('[role="table"]');
    const heading = table.querySelector('[role="columnheader"] button');
    const issuer = row.querySelector('[role="rowheader"] a');
    const text = [heading, issuer].map((node) => {
      const fill = background(node);
      return contrast(over(rgba(getComputedStyle(node).color), fill), fill);
    });
    const borders = [
      heading.closest('[role="columnheader"]'),
      heading.closest('[role="row"]'),
      row,
    ].flatMap((node) => {
      const css = getComputedStyle(node);
      const fill = background(node);
      return ["Top", "Bottom", "Left", "Right"]
        .filter((side) => parseFloat(css["border" + side + "Width"]) > 0)
        .map((side) => contrast(over(rgba(css["border" + side + "Color"]), fill), fill));
    });
    return { text, borders };
  });
  assert.ok(
    ratios.text.every((ratio) => ratio >= 3),
    JSON.stringify({ media, ratios }),
  );
  assert.ok(
    ratios.borders.some((ratio) => ratio >= 3),
    JSON.stringify({ media, ratios }),
  );
  return ratios;
}

async function liveProof(context, endpoint, artifacts, channel) {
  const page = await context.newPage();
  try {
    await configure(page, "light", 1440, false);
    const [response] = await Promise.all([
      page.waitForResponse((res) => new URL(res.url()).pathname === "/connected/coverage/query"),
      page.goto(coverageUrl(endpoint)),
    ]);
    assert.equal(response.status(), 200);
    const envelope = await response.json();
    const issuer = envelope.data.rows.find((row) => row.runFolder);
    assert.ok(
      issuer?.name && (issuer.issuerKey ?? issuer.key),
      "coverage proof needs a published issuer",
    );
    const { table, frame } = await screener(page, "light");
    const motion = await noMotion(page, table);
    const issuerKey = issuer.issuerKey ?? issuer.key;
    await checkLiveActions(page, table, frame, issuer.name, issuerKey);
    await page.goto(coverageUrl(endpoint, issuerKey));
    await page
      .getByRole("dialog", { name: "Issuer inspector" })
      .getByRole("button", { name: "Close", exact: true })
      .click();
    const linked = (await screener(page, "light")).table;
    const print = await checkReadability(
      page,
      linked,
      { media: "print" },
      path.join(artifacts, channel + "-s9a-print.png"),
    );
    const forced = await checkReadability(
      page,
      linked,
      { media: "screen", forcedColors: "active" },
      path.join(artifacts, channel + "-s9a-forced.png"),
    );
    return { envelope, live: { issuer: issuer.name, motion, print, forced } };
  } finally {
    await page.close();
  }
}

async function windowProof(context, endpoint, envelope, theme, width, reduced) {
  const page = await context.newPage();
  try {
    await configure(page, theme, width, reduced);
    // Route only the reads in the 500-issuer geometry fixture. The live interaction and export
    // proof uses the connected service unchanged.
    await page.route(queryPath, async (route) => {
      const {
        page: { offset = 0, limit },
      } = route.request().postDataJSON();
      await route.fulfill({
        json: {
          ...envelope,
          data: {
            ...envelope.data,
            unavailableFields: [],
            totalCount: fixtureRows.length,
            rows: fixtureRows.slice(offset, offset + limit),
          },
        },
      });
    });
    await page.goto(coverageUrl(endpoint));
    const { table, frame } = await screener(page, theme);
    const motion = await noMotion(page, table);
    const readings = await checkWindow(page, table, frame);
    await checkSortAndChooser(page, table, frame);
    const diagnostics = await page.evaluate(() => window.__motionProbe.diagnostics);
    assert.deepEqual(diagnostics.csp, []);
    assert.equal(diagnostics.styleElementsAdded, 0);
    return { theme, width, reduced, motion, window: readings };
  } finally {
    await page.close();
  }
}

// The connected-proof caller supplies an authenticated browser context on the offline proof service.
export async function checkMotionS9a({ context, endpoint, artifacts, channel }) {
  const { envelope, live } = await liveProof(context, endpoint, artifacts, channel);
  const windows = [];
  for (const [theme, width] of cases)
    for (const reduced of [false, true])
      windows.push(await windowProof(context, endpoint, envelope, theme, width, reduced));
  return { live, windows };
}
