// Answer key for check-render.cjs `measure`: the target-size rule must skip react-aria's hidden
// native <select> (aria-hidden ancestor-or-self AND tabIndex < 0) and nothing else.
const test = require("node:test");
const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const path = require("node:path");
const { launchBrowser } = require("./test-browser.cjs");

const CHECK = path.join(__dirname, "check-render.cjs");

// Copied from react-aria HiddenSelect: visuallyHidden container, aria-hidden, select tabIndex -1.
const HIDDEN_SELECT = `
<div aria-hidden="true" data-react-aria-prevent-focus="true" data-a11y-ignore="aria-hidden-focus"
  style="border:0;clip:rect(0 0 0 0);clip-path:inset(50%);height:1px;margin:-1px;overflow:hidden;padding:0;position:absolute;width:1px;white-space:nowrap">
  <label>Status
    <select tabindex="-1" style="width:150px;height:23px">
      <option value=""></option>
      <option value="a">Alpha</option>
      <option value="b">Beta</option>
    </select>
  </label>
</div>`;

const SMALL = "width:20px;height:20px;padding:0;border:0";
const TARGET_UNDER = /^target under 32px/;

let browser;

test.before(async () => {
  browser = await launchBrowser();
});

test.after(async () => {
  if (browser) await browser.close();
});

function loadMeasure() {
  const { measure } = require("./check-render.cjs");
  assert.equal(typeof measure, "function", "check-render.cjs exports measure");
  return measure;
}

async function targetFailures(html) {
  const measure = loadMeasure();
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  try {
    await page.setContent(`<!doctype html><body>${html}</body>`);
    const failures = await page.evaluate(measure, 32);
    return failures.filter((failure) => TARGET_UNDER.test(failure));
  } finally {
    await page.close();
  }
}

test("requiring check-render.cjs does not start the CLI", () => {
  const run = spawnSync(
    process.execPath,
    ["-e", `require(${JSON.stringify(CHECK)}); console.log("required-ok")`],
    { encoding: "utf8", timeout: 20000 },
  );
  assert.equal(run.status, 0, `exit ${run.status}: ${run.stderr}`);
  assert.ok(run.stdout.includes("required-ok"), run.stdout);
  assert.ok(!/usage:/.test(run.stderr), run.stderr);
});

test("1. react-aria HiddenSelect gives no target failure", async () => {
  assert.deepEqual(await targetFailures(HIDDEN_SELECT), []);
});

test("2. aria-hidden container with a tabbable 20x20 button fails", async () => {
  const failures = await targetFailures(
    `<div aria-hidden="true"><button tabindex="0" style="${SMALL}">Go</button></div>`,
  );
  assert.equal(failures.length, 1, failures.join("\n"));
  assert.match(failures[0], /target under 32px \(20x20\)/);
});

test("3. visible 20x20 button fails", async () => {
  const failures = await targetFailures(`<button style="${SMALL}">Go</button>`);
  assert.equal(failures.length, 1, failures.join("\n"));
  assert.match(failures[0], /target under 32px \(20x20\)/);
});

test("4. 20x20 tabindex=-1 button without aria-hidden still fails", async () => {
  const failures = await targetFailures(
    `<button tabindex="-1" style="${SMALL}">Go</button>`,
  );
  assert.equal(failures.length, 1, failures.join("\n"));
  assert.match(failures[0], /target under 32px \(20x20\)/);
});

test("5. visible 40x40 button passes", async () => {
  assert.deepEqual(
    await targetFailures(
      `<button style="width:40px;height:40px;padding:0;border:0">Go</button>`,
    ),
    [],
  );
});

async function textSizeFailures(html) {
  const measure = loadMeasure();
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  try {
    await page.setContent(`<!doctype html><body>${html}</body>`);
    const failures = await page.evaluate(measure, 32);
    return failures.filter((failure) => /^text at /.test(failure));
  } finally {
    await page.close();
  }
}

const rotatedText = (size) =>
  `<svg width="200" height="200"><g transform="translate(20 100)"><g transform="rotate(-90)"><text x="0" y="0" font-size="${size}">Axis title</text></g></g></svg>`;

test("6. rotated 13px SVG text is measured at its real size, not 0px", async () => {
  assert.deepEqual(await textSizeFailures(rotatedText(13)), []);
});

test("7. rotated 10px SVG text fails at 10.0px", async () => {
  const failures = await textSizeFailures(rotatedText(10));
  assert.equal(failures.length, 1, failures.join("\n"));
  assert.match(failures[0], /^text at 10\.0px/);
});
