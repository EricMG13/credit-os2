// Cloud browser proof for IQ Slice 2 Task 5c (Order 1 Library marks, Overview leading section,
// WCAG AA contrast, column alignment, and reader read-only) on the `order1` seed.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createIqArtifacts, startIqService } from "./iq-proof-harness.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";
import {
  EMPTY,
  FIELD,
  JUNE,
  SEPTEMBER,
  button,
  capture,
  captureBlock,
  choose,
  issuer,
  park,
  runGuarded,
  runLine,
} from "./iq-proof-steps.mjs";

const BIAS_STR =
  "S1:Starter Position:0,H1:Core Hold:0,N2:Neutral:0,O1:Overweight:1," +
  "U2:Underweight:1,A2:Add / Increase:1,R2:Reduce / Trim:1,E2:Exit:1,V2:Avoid:1";

async function expectMark(scope, expected, label) {
  const marks = scope.locator("[data-outline]");
  const count = await marks.count();
  if (expected === null) return assert.equal(count, 0, label);
  assert.equal(count, 1, `${label}: one mark`);
  const held = marks.first();
  const tri = (await held.locator('[data-shape="triangle"]').count()) > 0;
  const actual = [
    (await held.innerText()).replace(/\s+/gu, ""),
    await held.getAttribute("data-outline"),
    await held.getAttribute("data-fill"),
    (await held.getAttribute("data-differs")) === "true",
    tri,
  ];
  assert.deepEqual(actual, expected, label);
  const aria = await held.getAttribute("aria-label");
  assert.equal(await held.getAttribute("title"), aria, `${label}: title`);
  assert.ok(aria?.includes("Recommendation"), `${label}: Recommendation`);
  if (expected[3]) assert.ok(aria?.includes("differs from the model"), `${label}: differs`);
}

async function verifyContrast(page) {
  const ratios = await page.evaluate(() => {
    const lum = (css) => {
      const rgb = css.match(/\d+/gu).slice(0, 3);
      return rgb
        .map((n) => (Number(n) / 255 <= 0.03928 ? n / 3294.6 : ((n / 255 + 0.055) / 1.055) ** 2.4))
        .reduce((a, v, i) => a + v * [0.2126, 0.7152, 0.0722][i], 0);
    };
    const ratio = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const bgOf = (el) => {
      for (let c = el; c; c = c.parentElement) {
        const bg = getComputedStyle(c).backgroundColor;
        if (bg !== "rgba(0, 0, 0, 0)" && bg !== "transparent") return lum(bg);
      }
      return 1;
    };
    const mark = document.querySelector('[data-fill="filled"][data-differs="true"]');
    const badge = mark?.querySelector("span");
    const tri = mark?.querySelector('[data-shape="triangle"]');
    if (!badge || !tri) throw new Error("Missing filled differing mark or triangle");
    return {
      badge: ratio(lum(getComputedStyle(badge).color), bgOf(badge)),
      triangle: ratio(lum(getComputedStyle(tri).color), bgOf(tri.parentElement ?? badge)),
    };
  });
  assert.ok(ratios.badge >= 4.5 && ratios.triangle >= 4.5, JSON.stringify(ratios));
}

async function checkLibrary(context, endpoint, artifacts) {
  const page = await context.newPage();
  const expectLine = async (name, date, exp) => {
    await button(page, `Show runs of ${name}`).click();
    await runLine(page, date).waitFor();
    await expectMark(runLine(page, date), exp, `${name} ${date}`);
    await button(page, `Hide runs of ${name}`).click();
  };
  try {
    await page.goto(new URL("/", endpoint).href);
    await park(page);
    await page.getByRole("button", { name: FIELD }).waitFor();
    await page.getByRole("rowheader").first().waitFor();
    await choose(page, "Needs analyst view");
    await issuer(page, "Example Q").waitFor();
    const box0 = await page.getByRole("columnheader", { name: /Total lev/u }).boundingBox();
    await choose(page, "All");
    await issuer(page, "Example P").waitFor();
    const box1 = await page.getByRole("columnheader", { name: /Total lev/u }).boundingBox();
    assert.ok(box0 && box1 && box1.x === box0.x, "AB+1 + triangle shifts no column");
    const slot = issuer(page, "Example P").locator("[data-mark-slot]");
    const sb = await slot.boundingBox();
    const mb = await slot.locator("[data-outline]").boundingBox();
    assert.ok(sb && mb && mb.x + mb.width <= sb.x + sb.width + 0.5, "w-20 fits AB+1 + triangle");
    await verifyContrast(page);
    const pMark = ["AB+1", "solid", "filled", true, true];
    const wDashed = ["AA", "dashed", "filled", false, false];
    const nSolid = ["AA", "solid", "filled", true, true];
    await expectMark(issuer(page, "Example P"), pMark, "Example P row");
    await expectMark(issuer(page, "Example W"), wDashed, "Example W row");
    await expectMark(issuer(page, "Example N"), nSolid, "Example N row");
    for (const q of ["Example Q", "Example U", "Example D"]) {
      await expectMark(issuer(page, q), null, `${q} row`);
    }
    await expectLine("Example P", SEPTEMBER, pMark);
    await expectLine("Example P", JUNE, null);
    await expectLine("Example W", JUNE, nSolid);
    await expectLine("Example W", SEPTEMBER, wDashed);
    await button(page, "Show runs of Example P").click();
    await capture(artifacts, page, "order1-library-marks");
  } finally {
    await page.close();
  }
}

async function checkOverview(context, role, endpoint, artifacts) {
  const open = async (folder) => {
    const page = await context.newPage();
    await page.goto(new URL(`/report/${folder}`, endpoint).href);
    await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    const block = page.getByRole("region", { name: "Analyst view", exact: true });
    await block.waitFor();
    await page.mouse.move(page.viewportSize().width - 2, 2);
    await page.locator("nav.cs-rail[data-expanded='false']").waitFor();
    return { page, block };
  };
  const p2 = await open("P2");
  try {
    const p2Text = [
      "Modest UW",
      "Differs from the model: analyst Underweight, model Core Hold",
      "computed",
      "Differs: MW, Analyst A",
      "superseded",
    ];
    for (const s of p2Text) await p2.block.getByText(s, { exact: true }).waitFor();
    assert.equal(await p2.block.locator('[data-shape="triangle"]').count(), 1);
    const body = await p2.block.innerText();
    assert.equal(body.includes("Strong OW") || body.includes("Strong UW"), false, "M6/replaced");
    assert.equal(/\$\d|\b(?:budget|charge|price|balance)\b/iu.test(body), false, "D1474");
    if (role === "reader") {
      assert.equal(await p2.block.getByRole("button").count(), 0, "reader has zero buttons");
      await captureBlock(artifacts, p2.page, p2.block, "order1-overview-reader");
      return;
    }
    await captureBlock(artifacts, p2.page, p2.block, "order1-overview-p2-differs");
  } finally {
    await p2.page.close();
  }
  const none = "No model call to compare";
  const cases = [
    ["P1", none, 0, 0, "order1-overview-p1-none"],
    ...["W2", "Z1", "B1", "C1"].map((f) => [f, none, 0, 0, null]),
    ["W1", "Differs from the model: analyst Underweight, model Core Hold", 1, 1, null],
    ["S2", "Differs from the model: analyst Overweight, model Starter Position", 1, 1, null],
    ["D1", "retracted", 0, 0, null],
    ["Q1", EMPTY, 0, 0, null],
    ...BIAS_STR.split(",").map((entry) => {
      const [f, b, d] = entry.split(":");
      const diff = d === "1";
      const text = diff
        ? `Differs from the model: analyst Market weight, model ${b}`
        : "Agrees with the model: Market weight";
      return [f, text, 1, diff ? 1 : 0, f === "S1" ? "order1-overview-s1-agrees" : null];
    }),
  ];
  for (const [folder, text, comp, tri, step] of cases) {
    const view = await open(folder);
    try {
      await view.block.getByText(text, { exact: true }).waitFor();
      assert.equal(await view.block.getByText("computed", { exact: true }).count(), comp);
      assert.equal(await view.block.locator('[data-shape="triangle"]').count(), tri);
      if (folder === "D1") assert.equal(await view.block.getByText(EMPTY).count(), 0);
      if (step) await captureBlock(artifacts, view.page, view.block, step);
    } finally {
      await view.page.close();
    }
  }
}

await using resources = new AsyncDisposableStack();
const artifacts = await createIqArtifacts();
console.log(`IQ proof artifacts: ${artifacts.directory}`);
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const browser = await chromium.launch({ proxy: proxy.settings });
resources.defer(() => browser.close());
const service = await startIqService(resources, { scenario: "order1" });
const analyst = await service.context(browser, "a");
const reader = await service.context(browser, "reader");
const guards = [await installOfflineGuard(analyst), await installOfflineGuard(reader)];
await runGuarded(async () => {
  await checkLibrary(analyst, service.endpoint, artifacts);
  await checkOverview(analyst, "a", service.endpoint, artifacts);
  await checkOverview(reader, "reader", service.endpoint, artifacts);
}, guards);
