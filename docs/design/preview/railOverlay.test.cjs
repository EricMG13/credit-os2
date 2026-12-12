// Answer key for L-S1f (controller-owned): the 56px rail slot stays reserved; a hover-, focus- or
// account-menu-expanded rail overlays the page (240px wide); only the pinned rail pushes the page.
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
<div class="cs-root" data-density="comfortable">
  <nav aria-label="Areas" class="cs-rail" data-expanded="false" data-pinned="false">
    <div class="cs-rail-content"><a class="cs-rail-item" href="#">x<span class="cs-rail-label">Coverage</span></a></div>
  </nav>
  <div class="cs-workspace">
    <header class="cs-topbar"><button type="button" class="cs-util-btn cs-search">Search</button></header>
    <main id="main" class="cs-main"><button id="target" type="button">Target</button><div style="height:2000px"></div></main>
  </div>
</div>`;

let browser;
let css;

test.before(async () => {
  css = builtCss();
  browser = await launchBrowser();
});

test.after(async () => {
  if (browser) await browser.close();
});

const boxes = (page) =>
  page.evaluate(() => {
    const box = (el) => {
      const r = el.getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    };
    return {
      nav: box(document.querySelector("nav.cs-rail")),
      content: box(document.querySelector(".cs-rail-content")),
      main: box(document.getElementById("main")),
      target: box(document.getElementById("target")),
    };
  });

async function setState(page, expanded, pinned) {
  await page.evaluate(
    ([e, p]) => {
      const nav = document.querySelector("nav.cs-rail");
      nav.setAttribute("data-expanded", String(e));
      nav.setAttribute("data-pinned", String(p));
    },
    [expanded, pinned],
  );
  await page.evaluate(
    () =>
      new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      ),
  );
  // The overlay can still be resizing after #main has settled.
  await page.waitForFunction(
    () =>
      !document
        .querySelector("nav.cs-rail")
        .getAnimations({ subtree: true })
        .some((animation) => animation instanceof CSSTransition),
    undefined,
    { timeout: 2000 },
  );
  // Settle: two successive measurements of #main equal, max 2 s.
  const deadline = Date.now() + 2000;
  let previous = JSON.stringify((await boxes(page)).main);
  for (;;) {
    await page.waitForTimeout(50);
    const current = JSON.stringify((await boxes(page)).main);
    if (current === previous) return;
    assert.ok(Date.now() < deadline, "layout did not settle within 2 s");
    previous = current;
  }
}

const topBandInside = (page, selector) =>
  page.evaluate((sel) => {
    const el = document.elementFromPoint(150, 20);
    return Boolean(el && el.closest(sel));
  }, selector);

const hitInside = (page, selector) =>
  page.evaluate((sel) => {
    const el = document.elementFromPoint(150, 300);
    return Boolean(el && el.closest(sel));
  }, selector);

for (const width of [1440, 1280, 1024]) {
  test(`rail overlay at ${width}px`, async (t) => {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    try {
      await page.setContent(
        `<!doctype html><html><head><style>${css}</style></head><body>${BODY}</body></html>`,
      );

      await t.test("a. collapsed rail is 56px", async () => {
        await setState(page, false, false);
        const b = await boxes(page);
        assert.equal(b.nav.width, 56);
      });

      await setState(page, false, false);
      const { main: M0, target: T0 } = await boxes(page);

      await t.test(
        "b. hover-expanded rail overlays, page does not move",
        async () => {
          await setState(page, true, false);
          const b = await boxes(page);
          assert.equal(b.main.x, M0.x);
          assert.equal(b.main.width, M0.width);
          assert.deepEqual(b.target, T0);
          assert.equal(b.content.width, 240);
          assert.ok(
            await hitInside(page, "nav.cs-rail"),
            "point (150,300) is not inside the rail",
          );
          assert.ok(
            await topBandInside(page, "nav.cs-rail"),
            "point (150,20) in the top bar band is not inside the rail",
          );
        },
      );

      await t.test("c. leaving restores the page exactly", async () => {
        await setState(page, false, false);
        const b = await boxes(page);
        assert.deepEqual(b.main, M0);
        assert.deepEqual(b.target, T0);
        assert.ok(
          await hitInside(page, "#main"),
          "point (150,300) is not inside #main",
        );
      });

      await t.test("d. pinned rail pushes the page", async () => {
        await setState(page, true, true);
        const b = await boxes(page);
        assert.equal(b.main.x, 240);
        assert.ok(
          await hitInside(page, "nav.cs-rail"),
          "point (150,300) is not inside the rail",
        );
        assert.ok(
          await topBandInside(page, "nav.cs-rail"),
          "point (150,20) in the top bar band is not inside the rail",
        );
      });
    } finally {
      await page.close();
    }
  });
}
