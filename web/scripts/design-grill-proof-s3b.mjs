import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";

const WEB_DIR = path.resolve(import.meta.dirname, "..");
const FORBIDDEN_UI_PATTERN = /\bUSD\b|\$|Monthly Signal AI|Spend in|AI and cost/iu;

const THEMES = ["light", "dim", "dark"];
const MATRIX = THEMES.flatMap((theme) => [
  ...[1440, 1280, 1024].map((width) => ["on", theme, width]),
  ["capped", theme, 1440],
  ["off", theme, 1440],
]);

function buildAiParts(on) {
  return [
    {
      id: "ai-line",
      label: "AI line on stories",
      hint: "One line on why a story matters, marked AI.",
      on,
    },
    {
      id: "strength",
      label: "Signal strength",
      hint: "Three marks and a word on each story.",
      on,
    },
    {
      id: "digests",
      label: "Digests",
      hint: "Scheduled briefs.",
      on,
    },
  ];
}

function buildAiStates() {
  const enabledParts = buildAiParts(true);
  const disabledParts = buildAiParts(false);
  return {
    on: {
      state: "on",
      notice: null,
      spend: null,
      statusNote:
        "Digests have made today's 50 model calls, the most a day allows; " +
        "the others are written after 00:00 UTC. " +
        "2 stories this month had AI output that failed its check and show no AI line.",
      parts: enabledParts,
    },
    capped: {
      state: "capped",
      notice: {
        title: "AI has reached its monthly limit for November",
        text:
          "Stories arrive with no AI line and no signal strength, " +
          "and digests are paused until 1 December. Only the owner can adjust the limit.",
      },
      spend: null,
      statusNote: "2 stories this month had AI output that failed its check and show no AI line.",
      parts: enabledParts,
    },
    off: {
      state: "off",
      notice: {
        title: "AI is off",
        text:
          "The owner has not enabled the AI pass. " +
          "Stories arrive with no AI line and no signal strength, and digests are paused.",
      },
      spend: null,
      statusNote: null,
      parts: disabledParts,
    },
  };
}

function patchSignalHtml(html) {
  let out = html;
  const modeMeta = /<meta\s+name="credit-os-mode"\s+content="[^"]*"\s*\/?>/iu;
  const signalMeta = /<meta\s+name="credit-os-signal"\s+content="[^"]*"\s*\/?>/iu;
  out = modeMeta.test(out)
    ? out.replace(modeMeta, '<meta name="credit-os-mode" content="live">')
    : out.replace("</head>", '  <meta name="credit-os-mode" content="live">\n</head>');
  out = signalMeta.test(out)
    ? out.replace(signalMeta, '<meta name="credit-os-signal" content="on">')
    : out.replace("</head>", '  <meta name="credit-os-signal" content="on">\n</head>');
  assert.ok(out.includes('name="credit-os-mode" content="live"'));
  assert.ok(out.includes('name="credit-os-signal" content="on"'));
  return out;
}

async function assertSwitchStates(content, ai, expectChecked) {
  const switches = content.locator('[role="switch"]');
  assert.equal(await switches.count(), ai.parts.length);
  for (let i = 0; i < ai.parts.length; i += 1) {
    assert.equal(await switches.nth(i).isDisabled(), true);
    assert.equal(await switches.nth(i).isChecked(), expectChecked);
  }
}

function isSignalEntryUrl(url, origin) {
  return url.origin === origin && (url.pathname === "/signal" || url.pathname === "/signal/");
}

async function verifyCase(context, endpoint, artifacts, channel, snapshot, spec) {
  const [stateName, theme, width] = spec;
  const ai = snapshot.scenes[0].snapshot.settings.ai;
  const origin = new URL(endpoint).origin;
  const page = await context.newPage();
  const pageErrors = [];
  page.on("pageerror", (error) => {
    pageErrors.push(error.message);
  });
  try {
    await page.setViewportSize({ width, height: 900 });
    await page.addInitScript((selectedTheme) => {
      if (location.protocol === "http:") {
        localStorage.setItem("credit-os:theme", selectedTheme);
      }
    }, theme);
    await page.route(
      (url) => isSignalEntryUrl(url, origin),
      async (route) => {
        const res = await route.fetch();
        const body = patchSignalHtml(await res.text());
        await route.fulfill({ response: res, status: 200, body });
      },
    );
    await page.route(
      (url) => url.origin === origin && url.pathname === "/signal/api/snapshot",
      (route) => route.fulfill({ json: snapshot }),
    );
    await page.goto(new URL("/signal#/signal/main/settings/ai", endpoint).href);
    await page.locator(`html[data-theme="${theme}"]`).waitFor();
    await page.getByRole("heading", { level: 2, name: "AI", exact: true }).waitFor();
    await page.evaluate(() => document.fonts.ready);

    assert.equal(await page.getByText(/AI and cost/i).count(), 0);
    assert.equal(await page.getByRole("progressbar").count(), 0);
    const content = page.locator("#signal-content");
    const contentText = await content.innerText();
    assert.equal(FORBIDDEN_UI_PATTERN.test(contentText), false, `Forbidden text in ${stateName}`);

    if (ai.statusNote !== null) {
      assert.ok(contentText.includes(ai.statusNote), `Missing statusNote in ${stateName}`);
    }
    if (ai.notice === null) {
      assert.equal(await content.locator('[role="alert"], [role="status"]').count(), 0);
    } else {
      const banner = content.locator(stateName === "capped" ? '[role="alert"]' : '[role="status"]');
      assert.ok((await banner.count()) >= 1);
      const bannerText = await banner.first().innerText();
      assert.ok(bannerText.includes(ai.notice.title));
      assert.ok(bannerText.includes(ai.notice.text));
    }
    await assertSwitchStates(content, ai, stateName !== "off");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    assert.equal(overflow, false, `Horizontal overflow at ${stateName} ${theme} ${width}`);
    assert.deepEqual(pageErrors, []);
    await page.screenshot({
      path: path.join(artifacts, `${channel}-dg-s3b-${stateName}-${theme}-${width}.png`),
      fullPage: true,
    });
  } finally {
    await page.close();
  }
}

export async function checkDesignGrillS3b(context, { endpoint, artifacts, channel }) {
  const base = JSON.parse(await readFile(path.join(WEB_DIR, "fixtures/signal-live.json"), "utf8"));
  const aiStates = buildAiStates();
  for (const spec of MATRIX) {
    const [stateName] = spec;
    const snapshot = structuredClone(base);
    snapshot.scenes[0].snapshot.settings.ai = aiStates[stateName];
    await verifyCase(context, endpoint, artifacts, channel, snapshot, spec);
  }
}
