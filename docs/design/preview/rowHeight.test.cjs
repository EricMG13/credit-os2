// Answer key for table row sizing (design-grill spec 02-spec-amendments.md section 1.9.8).
// A kit row class (h-10, h-9, h-8, h-auto) wins over the house row height (--cs-row-h); a py-1
// cell wins only inside an h-9 or h-8 row; plain rows and cells keep the house height and padding.
// Runs against the built CSS in web/dist/connected-assets.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { launchBrowser } = require("./test-browser.cjs");

const ASSETS = path.join(
  __dirname,
  "..",
  "..",
  "..",
  "web",
  "dist",
  "connected-assets",
);

function builtCss() {
  assert.ok(fs.existsSync(ASSETS), `${ASSETS} is missing: run npm run build`);
  const files = fs.readdirSync(ASSETS).filter((name) => name.endsWith(".css"));
  assert.ok(files.length > 0, `no .css in ${ASSETS}: run npm run build`);
  return files
    .map((name) => fs.readFileSync(path.join(ASSETS, name), "utf8"))
    .join("\n");
}

const BODY = `
<div class="cs-root" data-density="comfortable"><main class="cs-main">
  <table><tbody>
    <tr id="r36" class="h-9"><td>a</td></tr>
    <tr id="r32" class="h-8"><td>b</td></tr>
    <tr id="rplain"><td id="tplain">c</td></tr>
    <tr id="rkitpad" class="h-9"><td id="tkitpad" class="py-1">d</td></tr>
    <tr id="rplainpad"><td id="tplainpad" class="py-1">e</td></tr>
    <tr id="rauto" class="h-auto"><td id="tauto"><div style="height:24px"></div></td></tr>
  </tbody></table>
</main></div>`;

let browser;
let css;
let page;

test.before(async () => {
  css = builtCss();
  browser = await launchBrowser();
  page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.setContent(
    `<!doctype html><html><head><style>${css}</style></head><body>${BODY}</body></html>`,
  );
});

test.after(async () => {
  if (browser) await browser.close();
});

const height = (id) =>
  page.evaluate(
    (i) => document.getElementById(i).getBoundingClientRect().height,
    id,
  );
const paddingTop = (id) =>
  page.evaluate(
    (i) => getComputedStyle(document.getElementById(i)).paddingTop,
    id,
  );

test("a. row with h-9 measures 36px", async () => {
  assert.equal(await height("r36"), 36);
});

test("b. row with h-8 measures 32px", async () => {
  assert.equal(await height("r32"), 32);
});

const houseRowHeight = () =>
  page.evaluate(() => {
    const root = document.querySelector(".cs-root");
    const probe = document.createElement("div");
    probe.style.height = "var(--cs-row-h)";
    root.appendChild(probe);
    const px = probe.getBoundingClientRect().height;
    probe.remove();
    return px;
  });

test("c. plain row measures --cs-row-h of .cs-root (40px comfortable)", async () => {
  const token = await houseRowHeight();
  assert.equal(token, 40);
  assert.equal(await height("rplain"), token);
});

test("d. a py-1 cell in a kit row (h-9) has padding-top 4px; a py-1 cell in a plain row and a plain td keep 0px", async () => {
  assert.equal(await paddingTop("tkitpad"), "4px");
  assert.equal(await paddingTop("tplainpad"), "0px");
  assert.equal(await paddingTop("tplain"), "0px");
  assert.equal(await height("rkitpad"), 36);
  assert.equal(await height("rplainpad"), await houseRowHeight());
});

test("e. h-9, h-8, h-auto and py-1 exist in the built CSS", () => {
  for (const name of ["h-9", "h-8", "h-auto", "py-1"]) {
    assert.ok(
      new RegExp(`\\.${name}\\b`).test(css),
      `.${name} is not in the built CSS`,
    );
  }
});

test("f. an h-auto (full) row is as tall as its content, not --cs-row-h", async () => {
  const rowH = await height("rauto");
  assert.ok(rowH < 40, `h-auto row is ${rowH}px`);
  assert.equal(rowH, await height("tauto"));
});
