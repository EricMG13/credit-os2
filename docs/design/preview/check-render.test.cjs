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

// Answer key for --fixture status: a designed 404 from /connected/* logs a console error that the
// check counts; a fixture that sets the status to 200 removes it, and one that does not leaves it.
const http = require("node:http");
const fs = require("node:fs");
const os = require("node:os");
const { spawn } = require("node:child_process");

const CONNECTED_PAGE = `<!doctype html><html><body><main><h1>Saved screens</h1>
<script>fetch("/connected/screens").then((r) => r.json()).then((j) => {
  document.querySelector("h1").textContent = j.title;
});</script></main></body></html>`;

async function runCheckWithFixture(fixtureSource) {
  const server = http.createServer((req, res) => {
    if (req.url.startsWith("/connected/")) {
      res.writeHead(404, { "content-type": "application/json" });
      res.end(JSON.stringify({ title: "Saved screens are unavailable here" }));
      return;
    }
    res.writeHead(200, { "content-type": "text/html" });
    res.end(CONNECTED_PAGE);
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "check-render-status-"));
  const fixture = path.join(dir, "fixture.cjs");
  fs.writeFileSync(fixture, fixtureSource);
  try {
    const child = spawn(
      process.execPath,
      [
        CHECK,
        "--out",
        path.join(dir, "out"),
        "--fixture",
        fixture,
        "--widths",
        "1280",
        "/",
      ],
      {
        env: {
          ...process.env,
          PREVIEW_ORIGIN: `http://127.0.0.1:${server.address().port}`,
        },
      },
    );
    let output = "";
    child.stdout.on("data", (chunk) => (output += chunk));
    child.stderr.on("data", (chunk) => (output += chunk));
    const code = await new Promise((resolve) => child.on("close", resolve));
    return { output, code };
  } finally {
    server.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

test("8. a /connected 404 without a fixture status still reports the console error", async () => {
  const { output, code } = await runCheckWithFixture(
    "module.exports = (url, json) => json;",
  );
  assert.match(output, /console error:/, output);
  assert.notEqual(code, 0, output);
});

test("9. a fixture status of 200 for a /connected 404 reports no console error", async () => {
  const { output, code } = await runCheckWithFixture(
    "const f = (url, json) => json; f.status = (url, status) => 200; module.exports = f;",
  );
  assert.doesNotMatch(output, /console error:/, output);
  assert.equal(code, 0, output);
});
