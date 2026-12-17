// Browser proof of the signed-out front page. It serves the built web/dist as static files from a
// fixed list (never from the request path), opens /front.html in a real browser and checks what is
// drawn. Captures go to proof-artifacts/front/<commit SHA>/. Exit status is non-zero when a check fails.
//
//   node web/scripts/front-proof.mjs [--channel msedge] [--mode full|functional|frames] [--dist <folder>] [--out <folder>] [--mock <file>]
//
// There is no service behind the page. A path the proof has not set gets a 404, which the page
// words as "could not be reached"; proveAnswers sets /auth/... replies to drive every other ending.
// Without --dist the page is built from this checkout into a temporary folder, so the proof never
// judges an old web/dist. /workspace answers a one-line page: it is only a landing place for the
// sign-in redirect and proves nothing about the Workspace.
import { spawnSync } from "node:child_process";
import { mkdir, mkdtemp, readFile, readdir, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { chromium, errors } from "playwright";
import { sourceProvenance } from "./source-provenance.mjs";

// The words come from the frozen copy key, never from the page being proved.
const copy = JSON.parse(
  await readFile(path.resolve(import.meta.dirname, "../src/front/keys/panel-copy.json"), "utf8"),
);
const explainer = JSON.parse(
  await readFile(
    path.resolve(import.meta.dirname, "../src/front/keys/explainer-copy.json"),
    "utf8",
  ),
);
const FOCUS = "3px rgb(143, 189, 255)";
const HOVER = "rgb(47, 107, 240)";

const web = path.resolve(import.meta.dirname, "..");
const repo = path.resolve(web, "..");
const VIEWPORTS = [
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1024x768", width: 1024, height: 768 },
  { name: "390x844", width: 390, height: 844 },
  // A short window, where the page must scroll; a tall narrow one, where the symbol must stay left.
  { name: "1024x500", width: 1024, height: 500 },
  { name: "1024x1366", width: 1024, height: 1366 },
];
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".woff2": "font/woff2",
  ".svg": "image/svg+xml",
};
const GROUND = "rgb(4, 7, 19)";
const SYMBOL = "rgb(115, 173, 255)";

const CHANNELS = ["chrome", "msedge"];

export function option(name, fallback, argv = process.argv) {
  const flag = `--${name}`;
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === flag) {
      const value = argv[i + 1];
      if (value === undefined || value === "" || value.startsWith("--")) {
        throw new Error(`missing value for ${flag}`);
      }
      return value;
    }
    if (arg.startsWith(`${flag}=`)) {
      const value = arg.slice(flag.length + 1);
      if (value === "") throw new Error(`missing value for ${flag}`);
      return value;
    }
  }
  return fallback;
}

export function parseChannel(argv = process.argv) {
  const chosen = option("channel", "msedge", argv);
  if (!CHANNELS.includes(chosen)) {
    throw new Error(`--channel must be chrome or msedge, not ${JSON.stringify(chosen)}`);
  }
  return chosen;
}

export function parseProofMode(argv = process.argv) {
  const chosen = option("mode", "full", argv);
  if (!["full", "functional", "frames"].includes(chosen)) {
    throw new Error(`Unknown front-page proof mode: ${JSON.stringify(chosen)}`);
  }
  return chosen;
}

let out = "";

const WIDE = 1024;
const isWide = (page) => page.viewportSize().width >= WIDE;
// The page is ready when its symbol is there: the dot field's live canvas, or the small svg below 1024.
const ready = (page) =>
  page.waitForSelector(isWide(page) ? "canvas.dotfield:not([hidden])" : "svg.stillmark");
const near = (colour, wanted) => {
  const [a, b] = [colour, wanted].map((text) => (text.match(/\d+/gu) ?? []).map(Number));
  return a.length === 3 && a.every((value, i) => Math.abs(value - b[i]) <= 3);
};

// Runs in a page of its own. Every dot has the dot colour; inside the symbol they are big and nearly touch, outside
// they are small. The symbol is where blocks of two cells are mostly covered; give its box and the dot colour.
async function findSymbol({ base64, cell }) {
  const bitmap = await createImageBitmap(
    new Blob([Uint8Array.from(atob(base64), (c) => c.charCodeAt(0))], { type: "image/png" }),
  );
  const paint = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d");
  paint.drawImage(bitmap, 0, 0);
  const { data, width, height } = paint.getImageData(0, 0, bitmap.width, bitmap.height);
  const covered = (at) =>
    Math.abs(data[at] - 115) < 40 && Math.abs(data[at + 1] - 173) < 40 && data[at + 2] > 200;
  const colours = [[], [], []];
  const box = { left: width, top: height, right: -1, bottom: -1 };
  const block = Math.max(2, Math.round(cell * 2));
  for (let y = 0; y + block <= height; y += block)
    for (let x = 0; x + block <= width; x += block) {
      let count = 0;
      for (let j = y; j < y + block; j += 1)
        for (let i = x; i < x + block; i += 1) {
          const at = (j * width + i) * 4;
          if (!covered(at)) continue;
          count += 1;
          if (data[at + 2] >= 250) for (let k = 0; k < 3; k += 1) colours[k].push(data[at + k]);
        }
      if (count < block * block * 0.5) continue;
      Object.assign(box, {
        left: Math.min(box.left, x),
        top: Math.min(box.top, y),
        right: Math.max(box.right, x + block),
        bottom: Math.max(box.bottom, y + block),
      });
    }
  const middle = (list) => list.sort((a, b) => a - b)[list.length >> 1];
  return { ...box, fill: `rgb(${colours.map(middle).join(", ")})`, found: box.right > 0 };
}

// Where the symbol is. Below 1024 wide it is an svg; from 1024 it is drawn on a canvas, so its pixels are
// found in a capture taken with the form hidden.
async function symbolOf(page) {
  if (!isWide(page))
    return page.evaluate(() => {
      const mark = document.querySelector("svg.stillmark");
      const box = mark.getBoundingClientRect();
      return {
        found: true,
        left: box.left,
        right: box.right,
        top: box.top + window.scrollY,
        bottom: box.bottom + window.scrollY,
        fill: getComputedStyle(mark).fill,
      };
    });
  const form = (visibility) =>
    page.evaluate((value) => {
      document.querySelector(".panel").style.visibility = value;
    }, visibility);
  await form("hidden");
  const picture = await page.screenshot();
  await form("");
  const scratch = await page.context().newPage();
  try {
    return await scratch.evaluate(findSymbol, {
      base64: picture.toString("base64"),
      cell: page.viewportSize().height / 150,
    });
  } finally {
    await scratch.close();
  }
}

// The files that may be served: this list, read once, and nothing the request names beyond it.
async function servedFiles(dist, staticFolder) {
  const files = new Map([["/front.html", path.join(dist, "front.html")]]);
  for (const name of await readdir(path.join(dist, "front-assets")))
    files.set(`/front-assets/${name}`, path.join(dist, "front-assets", name));
  files.set("/symbol.svg", path.join(staticFolder, "symbol.svg"));
  for (const name of ["Geist-Regular.woff2", "Geist-SemiBold.woff2"])
    files.set(`/fonts/${name}`, path.join(staticFolder, "fonts", name));
  return files;
}

// Build the front page from this checkout into a folder of its own; a failed build stops the proof.
function buildFront(outDir) {
  const built = spawnSync(
    process.execPath,
    [
      "node_modules/vite/bin/vite.js",
      "build",
      "--config",
      "vite.front.config.ts",
      "--outDir",
      outDir,
    ],
    { cwd: web, encoding: "utf8" },
  );
  if (built.status !== 0) {
    console.error(built.stdout, built.stderr);
    throw new Error(`the front build exited ${built.status}`);
  }
}

// Replies the proof has set, by path: [status, body]. A path not set here keeps its 404.
const answers = new Map();
// Every /auth/ address the page asked for, query included.
const asked = [];
const WORKSPACE = [
  "200",
  '<!doctype html><link rel="icon" href="data:,"><title>Landing</title><p>Landing place.</p>',
];

function serve(files) {
  const server = createServer((request, response) => {
    const pathname = new URL(request.url ?? "/", "http://localhost").pathname;
    if (pathname.startsWith("/auth/")) asked.push(request.url);
    const answer = answers.get(pathname);
    if (answer) {
      const [status, body] = answer;
      response.writeHead(Number(status), {
        "content-type": body.startsWith("<") ? TYPES[".html"] : "application/json",
      });
      response.end(body);
      return;
    }
    const file = request.method === "GET" ? files.get(pathname) : undefined;
    if (!file) {
      response.writeHead(404, { "content-type": "application/json" });
      response.end('{"error":"not found"}');
      return;
    }
    readFile(file).then(
      (body) => {
        response.writeHead(200, {
          "content-type": TYPES[path.extname(file)] ?? "application/octet-stream",
        });
        response.end(body);
      },
      () => {
        response.writeHead(500);
        response.end();
      },
    );
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      resolve({ server, port: server.address().port });
    });
  });
}

const records = [];
function record(viewport, state, expected, observed, capture, { judged = true } = {}) {
  if (!judged) {
    records.push({
      viewport,
      state,
      expected,
      observed,
      capture,
      judged: false,
      status: "unjudged",
      ok: null,
    });
    console.warn(`UNJUDGED ${viewport} ${state}`);
    return;
  }
  const ok = JSON.stringify(expected) === JSON.stringify(observed);
  records.push({ viewport, state, expected, observed, capture, ok });
  if (!ok)
    console.error(
      `FAIL ${viewport} ${state}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(observed)}`,
    );
}

export function summarizeRecords(entries) {
  const judged = entries.filter((one) => one.judged !== false);
  const failedCount = judged.filter((one) => !one.ok).length;
  return {
    total: judged.length,
    failedCount,
    unjudgedCount: entries.length - judged.length,
    failed: failedCount > 0,
  };
}

export function judgeFrames(gaps, { load = os.loadavg()[0], cores = os.cpus().length } = {}) {
  if (!Array.isArray(gaps) || gaps.length === 0) return { empty: true };
  const sorted = [...gaps].sort((a, b) => a - b);
  const median = sorted[sorted.length >> 1];
  const slowest = sorted[Math.floor(sorted.length * 0.95)];
  if (!Number.isFinite(median) || !Number.isFinite(slowest)) return { empty: true };
  const judged = cores > 0 && load < cores;
  const words = `1920x1080 frames: median ${median.toFixed(1)} ms, 95th ${slowest.toFixed(1)} ms, load ${load.toFixed(1)} on ${cores} cores`;
  return {
    empty: false,
    judged,
    words,
    pass: median <= 17 && slowest <= 34,
  };
}

export function trackProblems(target, problems = []) {
  const attach = (page) => {
    page.on("console", (message) => {
      // The page's own posts get a 404 or are aborted here, which the browser logs as an error.
      if (message.location().url.includes("/auth/")) return;
      if (message.type() === "error" || /content security policy|refused/iu.test(message.text()))
        problems.push(message.text());
    });
    page.on("pageerror", (error) => problems.push(error.message));
  };
  if (typeof target.newPage === "function") target.on("page", attach);
  else attach(target);
  return problems;
}

async function proveShell(page, viewport, problems) {
  const name = viewport.name;
  const shot = path.join(out, `${name}-signed-out.png`);
  await page.screenshot({ path: shot });
  // Force both faces to load: the shell has no text, so nothing else would ask for them.
  const seen = await page.evaluate(async () => {
    await Promise.all([
      document.fonts.load("400 17px Geist"),
      document.fonts.load("600 17px Geist"),
    ]);
    const ground = document.querySelector(".ground");
    const hidden = [document.documentElement, document.body, ground].map((element) =>
      element ? getComputedStyle(element).overflow : "missing",
    );
    return {
      ground: getComputedStyle(document.body).backgroundColor,
      hasGround: ground !== null,
      clipped: hidden.some((value) => value.includes("hidden")),
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      fonts: [...document.fonts].filter((face) => face.status === "loaded").length,
    };
  });
  const symbol = await symbolOf(page);
  const inside =
    symbol.found &&
    symbol.right > symbol.left &&
    symbol.bottom > symbol.top &&
    symbol.top >= 0 &&
    symbol.bottom <= viewport.height &&
    symbol.left >= 0 &&
    symbol.right <= viewport.width;
  record(name, "ground", GROUND, seen.ground, shot);
  record(name, "symbol colour", true, symbol.found && near(symbol.fill, SYMBOL), shot);
  record(name, "symbol inside the window, all four sides", true, inside, shot);
  // From 1024 wide the form takes the right 40%: the symbol stays in the left 60%.
  record(
    name,
    "symbol left of the form column",
    true,
    symbol.found && (symbol.right <= viewport.width * 0.6 || !isWide(page)),
    shot,
  );
  record(name, "the .ground element exists", true, seen.hasGround, shot);
  record(name, "no overflow hidden on html, body or the ground", false, seen.clipped, shot);
  record(name, "both Geist faces loaded", 2, seen.fonts, shot);
  record(name, "no sideways scroll", false, seen.sideways, shot);
  if (isWide(page)) {
    const inert = await page.evaluate(
      () => document.querySelector("#explainer header")?.inert === true,
    );
    record(name, "the explainer's bar is inert at the top", true, inert, shot);
  }
  record(name, "policy and script errors in the console", [], problems.splice(0), shot);
}

// An init script for a page whose browser has no WebGL2.
const WEBGL_OFF = () => {
  const get = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
    return kind === "webgl2" ? null : get.call(this, kind, ...rest);
  };
};
const labelled = (page, label) => page.locator(".panel").getByLabel(label, { exact: true });
// The explainer's bar has its own, inert Sign in button, which Playwright's role lookup still matches: look in the form.
const formButton = (page, name) =>
  page.locator(".panel").getByRole("button", { name, exact: true });
const slug = (text) => text.replaceAll(/\W+/gu, "-");
const chapter = (page, key) => page.locator(`#explainer-${key}`);
const buttonNamed = (scope, name) => scope.getByRole("button", { name, exact: true });
const CLOSING_SIGN_IN = explainer.strings.at(-1);

// Click a submit button and wait for the reply to that very post, then for the button to be idle.
async function submitAndWait(page, button, endpoint, idleName) {
  await Promise.all([
    page.waitForResponse(
      (reply) => reply.request().method() === "POST" && new URL(reply.url()).pathname === endpoint,
    ),
    button.click(),
  ]);
  const idle = formButton(page, idleName);
  await idle.waitFor();
  await page.waitForFunction(() => !document.querySelector("button[type=submit]")?.disabled);
}

async function expectAlert(page, name, state, words) {
  const shot = path.join(out, `${name}-${slug(state)}.png`);
  await page.locator('[role="alert"]').filter({ hasText: words }).waitFor();
  await page.screenshot({ path: shot });
  record(name, state, [words], await page.locator('[role="alert"]').allTextContents(), shot);
}

const outlineOf = (page) =>
  page.evaluate(() => {
    const now = document.activeElement;
    const style = getComputedStyle(now.tagName === "INPUT" ? (now.closest(".row") ?? now) : now);
    return `${style.outlineWidth} ${style.outlineColor}`;
  });

// Click empty ground (this moves the browser's starting point, nothing in the page), then Tab
// through the controls; one more Tab must leave the form.
async function tabOrder(page, name, mode, expected) {
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.mouse.click(2, 2);
  const seen = [];
  const outlines = [];
  const radii = [];
  const corners = () =>
    page.evaluate(() => {
      const now = document.activeElement;
      return now ? getComputedStyle(now).borderRadius : "";
    });
  const resting = await page.evaluate(() =>
    [...document.querySelectorAll("form input, form button")].map(
      (control) => getComputedStyle(control).borderRadius,
    ),
  );
  for (let step = 0; step < expected.length; step += 1) {
    await page.keyboard.press("Tab");
    seen.push(
      await page.evaluate(() => {
        const now = document.activeElement;
        return now?.labels?.[0]?.textContent ?? now?.textContent ?? "";
      }),
    );
    outlines.push(await outlineOf(page));
    radii.push(await corners());
  }
  const shot = path.join(out, `${name}-${mode}-tab-end.png`);
  await page.screenshot({ path: shot });
  await page.keyboard.press("Tab");
  // The next stop is the banner that leads to the explainer at every width.
  const leaves = await page.evaluate(
    () => document.activeElement?.classList.contains("banner") === true,
  );
  record(name, `${mode}: tab order`, expected, seen, shot);
  record(
    name,
    `${mode}: focus outline on every stop`,
    expected.map(() => FOCUS),
    outlines,
    shot,
  );
  record(name, `${mode}: each control keeps its corners while focused`, resting, radii, shot);
  record(
    name,
    `${mode}: one more Tab leaves the form for the explainer banner`,
    true,
    leaves,
    shot,
  );
}

// The whole form can be reached by scrolling, at any window height.
async function reachable(page, name, state, lastControl) {
  const symbol = await symbolOf(page);
  record(
    name,
    `${state}: the symbol is found, so its position can be compared`,
    true,
    symbol.found,
    "",
  );
  const seen = await page.evaluate(
    ({ selector, markRight, markFound }) => {
      window.scrollTo(0, 0);
      const top = document.querySelector("h1").getBoundingClientRect().top;
      // The foot of the sign-in screen, which the explainer now follows.
      const ground = document.querySelector(".ground");
      window.scrollTo(0, Math.max(0, ground.offsetHeight - innerHeight));
      const bottom = document.querySelector(selector).getBoundingClientRect().bottom;
      const form = document.querySelector("form").getBoundingClientRect();
      window.scrollTo(0, 0);
      return {
        topReachable: top >= 0,
        bottomReachable: bottom <= innerHeight,
        // From 1024 wide the symbol is left of the form; being above it does not count.
        markClear: markFound && (innerWidth < 1024 || markRight <= form.left),
      };
    },
    { selector: lastControl, markRight: symbol.right, markFound: symbol.found },
  );
  record(name, `${state}: the heading is reachable`, true, seen.topReachable, "");
  record(
    name,
    `${state}: the last control is reachable by scrolling`,
    true,
    seen.bottomReachable,
    "",
  );
  record(name, `${state}: the symbol does not overlap the form`, true, seen.markClear, "");
}

// The symbol stays where it is when a message makes the page taller: a window so short that the
// form is taller than it, in a page of its own.
async function symbolSteady(page, name) {
  const side = await page.context().newPage();
  await side.setViewportSize({ width: page.viewportSize().width, height: 360 });
  await side.goto(page.url());
  await ready(side);
  // One painted frame after the page is ready, so the first capture sees the symbol drawn.
  await side.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
  );
  const before = await symbolOf(side);
  await formButton(side, copy.signIn.button).click();
  await side.locator('[role="alert"]').waitFor();
  const after = await symbolOf(side);
  record(
    name,
    "sign-in: a message does not move the symbol",
    [true, true, before.top],
    [before.found, after.found, after.top],
    "",
  );
  await side.close();
}

async function proveSignIn(page, name) {
  const words = copy.signIn;
  const button = formButton(page, words.button);
  await page.screenshot({ path: path.join(out, `${name}-sign-in.png`) });
  await button.hover();
  record(
    name,
    "sign-in: hover blue",
    HOVER,
    await button.evaluate((element) => getComputedStyle(element).backgroundColor),
    "",
  );
  await symbolSteady(page, name);
  await button.click();
  await expectAlert(page, name, "sign-in: email empty", copy.messages.emailEmpty);
  await reachable(page, name, "sign-in with a message", "button.link");
  await labelled(page, words.fields[0]).fill("proof@example.org");
  await button.click();
  await expectAlert(page, name, "sign-in: passcode empty", copy.messages.passcodeEmpty);
  await tabOrder(page, name, "sign-in", [
    words.fields[0],
    words.fields[1],
    words.button,
    words.switch,
  ]);
  // A request that gets no reply keeps every field.
  await page.route("**/auth/sign-in", (route) => route.abort());
  await labelled(page, words.fields[1]).fill("proof-passcode-not-real");
  await button.click();
  await expectAlert(page, name, "sign-in: no reply", copy.messages.unreachable);
  record(
    name,
    "sign-in: no reply puts the focus on the submit button",
    "front-submit",
    await page.evaluate(() => document.activeElement?.id),
    "",
  );
  record(
    name,
    "sign-in: no reply keeps the fields",
    ["proof@example.org", "proof-passcode-not-real"],
    [
      await labelled(page, words.fields[0]).inputValue(),
      await labelled(page, words.fields[1]).inputValue(),
    ],
    "",
  );
  await page.unroute("**/auth/sign-in");
  // No service behind the page: the post gets a 404, which the page words as unreachable.
  await page.evaluate(() => document.getElementById("front-passcode")?.blur());
  await submitAndWait(page, button, "/auth/sign-in", words.button);
  await expectAlert(page, name, "sign-in: refused as unreachable", copy.messages.unreachable);
  record(
    name,
    "sign-in: refusal empties the passcode and focuses it",
    ["", "front-passcode"],
    [
      await labelled(page, words.fields[1]).inputValue(),
      await page.evaluate(() => document.activeElement?.id),
    ],
    "",
  );
  record(
    name,
    "sign-in: refusal leaves the focus outline on the passcode",
    FOCUS,
    await outlineOf(page),
    "",
  );
}

async function proveInvite(page, name) {
  const words = copy.invite;
  const button = formButton(page, words.button);
  const [email, code, passcode] = words.fields.map((label) => labelled(page, label));
  await formButton(page, copy.signIn.switch).click();
  await page.screenshot({ path: path.join(out, `${name}-invite.png`) });
  await email.fill("");
  await button.click();
  await expectAlert(page, name, "invite: email empty", copy.messages.emailEmpty);
  await email.fill("proof@example.org");
  await button.click();
  await expectAlert(page, name, "invite: code empty", copy.messages.codeEmpty);
  await code.fill("ABCD-EFGH-JKLM");
  await passcode.fill("short");
  await button.click();
  await expectAlert(page, name, "invite: passcode short", copy.messages.passcodeShort);
  await reachable(page, name, "invite with a message", "button.link");
  await passcode.fill("x".repeat(1025));
  await button.click();
  await expectAlert(
    page,
    name,
    "invite: passcode over 1,024 characters",
    copy.messages.passcodeLong,
  );
  await tabOrder(page, name, "invite", [
    words.fields[0],
    words.fields[1],
    words.fields[2],
    words.showPasscode,
    words.button,
    words.switch,
  ]);
  const show = formButton(page, words.showPasscode);
  await show.click();
  record(name, "invite: Show passcode reveals", "text", await passcode.getAttribute("type"), "");
  const clear = await page.evaluate(() => {
    const input = document.getElementById("front-passcode").getBoundingClientRect();
    const control = document.querySelector("button.show").getBoundingClientRect();
    return control.left >= input.right - 1;
  });
  record(name, "invite: Show passcode sits beside the input, not over it", true, clear, "");
  await passcode.fill("proof-passcode-not-real");
  await submitAndWait(page, button, "/auth/invite", words.button);
  await expectAlert(page, name, "invite: refused as unreachable", copy.messages.unreachable);
  record(
    name,
    "invite: refusal empties the passcode, keeps email and code, focuses the passcode",
    ["", "proof@example.org", "ABCD-EFGH-JKLM", "front-passcode"],
    [
      await passcode.inputValue(),
      await email.inputValue(),
      await code.inputValue(),
      await page.evaluate(() => document.activeElement?.id),
    ],
    "",
  );
  record(
    name,
    "invite: refusal leaves the focus outline on the passcode row",
    FOCUS,
    await outlineOf(page),
    "",
  );
  await formButton(page, words.switch).click();
  record(
    name,
    "back to sign in: Show passcode does not carry over",
    "password",
    await labelled(page, copy.signIn.fields[1]).getAttribute("type"),
    "",
  );
}

const fillSignIn = async (page, passcode) => {
  await labelled(page, copy.signIn.fields[0]).fill("proof@example.org");
  await labelled(page, copy.signIn.fields[1]).fill(passcode);
};
const activeId = (page) => page.evaluate(() => document.activeElement?.id);
const cleanAddress = async (page, name, state, base) => {
  record(
    name,
    `${state}: address stays /front.html, no query`,
    `${base}/front.html`,
    page.url(),
    "",
  );
  record(
    name,
    `${state}: both storages are empty`,
    [0, 0],
    await page.evaluate(() => [localStorage.length, sessionStorage.length]),
    "",
  );
  record(
    name,
    `${state}: no /auth/ address carries a query`,
    [],
    asked.filter((address) => address.includes("?")),
    "",
  );
};

// Every ending of the forms that a real reply can bring, driven by replies the proof sets.
async function proveAnswers(browser, base) {
  const name = "1440x900";
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    reducedMotion: "reduce",
  });
  const problems = trackProblems(context);
  const page = await context.newPage();
  const fresh = async (reply) => {
    answers.clear();
    answers.set("/workspace", WORKSPACE);
    for (const [route, one] of Object.entries(reply)) answers.set(route, one);
    asked.length = 0;
    await page.goto(`${base}/front.html`);
    await ready(page);
  };
  const [email, passcode] = copy.signIn.fields.map((label) => labelled(page, label));
  const signInButton = formButton(page, copy.signIn.button);

  let state = "sign-in 401";
  await fresh({ "/auth/sign-in": ["401", '{"error":"no"}'] });
  await fillSignIn(page, "proof-passcode-not-real");
  await signInButton.click();
  await expectAlert(page, name, state, copy.messages.signIn401);
  record(
    name,
    `${state}: passcode empty and focused`,
    ["", "front-passcode"],
    [await passcode.inputValue(), await activeId(page)],
    "",
  );
  await cleanAddress(page, name, state, base);

  state = "sign-in 429 locked";
  await fresh({ "/auth/sign-in": ["429", '{"error":"locked"}'] });
  await fillSignIn(page, "proof-passcode-not-real");
  await signInButton.click();
  await expectAlert(page, name, state, copy.messages.locked429);
  await cleanAddress(page, name, state, base);

  state = "invite 401 with Show on";
  await fresh({ "/auth/invite": ["401", '{"error":"no"}'] });
  await formButton(page, copy.signIn.switch).click();
  await labelled(page, copy.invite.fields[0]).fill("proof@example.org");
  await labelled(page, copy.invite.fields[1]).fill("ABCD-EFGH-JKLM");
  await labelled(page, copy.invite.fields[2]).fill("proof-passcode-not-real");
  await formButton(page, copy.invite.showPasscode).click();
  await formButton(page, copy.invite.button).click();
  await expectAlert(page, name, state, copy.messages.invite401);
  record(
    name,
    `${state}: passcode hidden and empty`,
    ["password", ""],
    [
      await labelled(page, copy.invite.fields[2]).getAttribute("type"),
      await labelled(page, copy.invite.fields[2]).inputValue(),
    ],
    "",
  );
  await cleanAddress(page, name, state, base);

  state = "invite 200 then no account";
  await fresh({ "/auth/invite": ["200", "{}"], "/auth/me": ["200", '{"account":null}'] });
  await formButton(page, copy.signIn.switch).click();
  await labelled(page, copy.invite.fields[0]).fill("proof@example.org");
  await labelled(page, copy.invite.fields[1]).fill("ABCD-EFGH-JKLM");
  await labelled(page, copy.invite.fields[2]).fill("proof-passcode-not-real");
  await formButton(page, copy.invite.button).click();
  await expectAlert(page, name, state, copy.messages.cookieNotKept);
  record(
    name,
    `${state}: sign-in form, email kept, passcode empty and focused`,
    [copy.signIn.heading, "proof@example.org", "", "front-passcode"],
    [
      await page.locator("h1").textContent(),
      await page.locator("#front-email").inputValue(),
      await page.locator("#front-passcode").inputValue(),
      await activeId(page),
    ],
    "",
  );
  await cleanAddress(page, name, state, base);

  state = "sign-in 200 with an account, then Back";
  await fresh({
    "/auth/sign-in": ["200", "{}"],
    "/auth/me": ["200", '{"account":{"id":"proof"}}'],
  });
  await fillSignIn(page, "proof-passcode-not-real");
  await signInButton.click();
  await page.waitForURL(`${base}/workspace`);
  record(name, `${state}: lands on /workspace`, `${base}/workspace`, page.url(), "");
  await page.goBack({ waitUntil: "commit" });
  // A restored page is reloaded by the page itself; wait for that, and report what was seen if it never comes.
  await page
    .waitForFunction(
      () => performance.getEntriesByType("navigation")[0]?.type === "reload",
      undefined,
      { timeout: 5000 },
    )
    .catch((error) => {
      if (!(error instanceof errors.TimeoutError)) throw error;
    });
  await ready(page);
  record(
    name,
    `${state}: Back reloads the page`,
    "reload",
    await page.evaluate(() => performance.getEntriesByType("navigation")[0]?.type),
    "",
  );
  record(
    name,
    `${state}: Back gives a fresh, enabled sign-in form`,
    [copy.signIn.button, false, ""],
    await page.evaluate(() => {
      const submit = document.querySelector("button[type=submit]");
      return [submit?.textContent, submit?.disabled, document.getElementById("front-email")?.value];
    }),
    "",
  );
  await email.fill("again@example.org");
  record(
    name,
    `${state}: the email is writable after Back`,
    "again@example.org",
    await email.inputValue(),
    "",
  );
  record(name, "answers: policy and script errors in the console", [], problems, "");
  await context.close();
}

// The moving field in a window of one size. Pages with a fake clock stand still between steps, so two
// pictures at the same time can be compared; everything else runs on the real clock.
async function proveField(browser, base, viewport) {
  const name = viewport.name;
  const problems = [];
  const open = async (options, { clock = false, init } = {}) => {
    const context = await browser.newContext({ viewport, ...options });
    trackProblems(context, problems);
    if (init) await context.addInitScript(init);
    const page = await context.newPage();
    if (clock) {
      await page.clock.install({ time: 0 });
      await page.clock.pauseAt(1000);
    }
    await page.goto(`${base}/front.html`);
    await ready(page);
    return page;
  };
  const moving = { reducedMotion: "no-preference" };
  const still = { reducedMotion: "reduce" };
  const shot = (page, label) =>
    page.screenshot({ path: path.join(out, `${name}-field-${label}.png`) });
  const pairs = async (state, expected, observed) => record(name, state, expected, observed, "");

  let page = await open(moving, { clock: true });
  await page.clock.runFor(1000);
  const [first, second] = [
    await shot(page, "2s"),
    await (async () => {
      await page.clock.runFor(500);
      return shot(page, "2.5s");
    })(),
  ];
  await pairs("field: two frames 500 ms apart differ", true, !first.equals(second));
  await page.context().close();

  page = await open(still, { clock: true });
  const stillWebgl = await page.evaluate(() => {
    const [moving, flat] = document.querySelectorAll("canvas.dotfield");
    return Boolean(moving && flat && !moving.hidden && flat.hidden);
  });
  const resting = await shot(page, "rest");
  await page.clock.runFor(500);
  await pairs(
    "field: under reduced motion WebGL is shown, a symbol, and two frames 500 ms apart are the same",
    [true, true, true],
    [stillWebgl, (await symbolOf(page)).found, resting.equals(await shot(page, "after-500ms"))],
  );
  await page.context().close();

  // The pointer: the same time, with and without it.
  const centre = { x: viewport.width * 0.2 + viewport.height * 0.21, y: viewport.height * 0.48 };
  const pictureAt = async (pull) => {
    page = await open(moving, { clock: true });
    if (pull) await page.mouse.move(centre.x, centre.y);
    await page.clock.runFor(1000);
    // The last frame is drawn on the graphics side a moment after the clock stops.
    await page.waitForTimeout(300);
    const picture = await page.screenshot();
    const found = (await symbolOf(page)).found;
    await page.context().close();
    return { picture, found };
  };
  // Two pages without the pointer must agree before a page with it can be judged; a loaded machine may
  // start a page a frame late, so the pair is tried up to three times.
  let steady = false;
  let pulled = null;
  let plain = null;
  for (let round = 0; round < 3 && !steady; round += 1) {
    plain = await pictureAt(false);
    steady = plain.picture.equals((await pictureAt(false)).picture);
  }
  if (steady) pulled = await pictureAt(true);
  await pairs("field: the same time without the pointer gives the same picture", true, steady);
  await pairs(
    "field: with the pointer a symbol is found and the picture changes",
    [true, true],
    [steady && plain.found && pulled.found, steady && !plain.picture.equals(pulled.picture)],
  );

  // Each ending that leaves a symbol and a working form.
  const works = async (state) => {
    const symbol = await symbolOf(page);
    await formButton(page, copy.signIn.button).click();
    await page.locator('[role="alert"]').filter({ hasText: copy.messages.emailEmpty }).waitFor();
    await pairs(
      `field: ${state}: a symbol and a working form`,
      [true, true],
      [symbol.found && near(symbol.fill, SYMBOL), true],
    );
  };
  page = await open(moving, { init: WEBGL_OFF });
  await works("WebGL off");
  await page.context().close();

  page = await open(moving);
  const lose = (action) =>
    page.evaluate((what) => {
      // The extension is asked for once: a lost context no longer hands it out.
      window.loser ??= document
        .querySelector("canvas.dotfield")
        .getContext("webgl2")
        .getExtension("WEBGL_lose_context");
      window.loser[what]();
    }, action);
  await lose("loseContext");
  await page.waitForSelector("canvas.dotfield:nth-of-type(2):not([hidden])");
  await works("context lost");
  await lose("restoreContext");
  await page.waitForSelector("canvas.dotfield:nth-of-type(1):not([hidden])");
  // The first frame after the return comes a moment later: look for up to five seconds.
  let again = false;
  for (let tries = 0; tries < 20 && !again; tries += 1) {
    await page.waitForTimeout(250);
    again = (await symbolOf(page)).found;
  }
  const stillHidden = await page.evaluate(
    () => document.querySelectorAll("canvas.dotfield")[1]?.hidden === true,
  );
  const [one, two] = [
    await page.screenshot(),
    await page.waitForTimeout(500).then(() => page.screenshot()),
  ];
  await pairs(
    "field: context returned: a symbol, the still hidden, two frames differ",
    [true, true, true],
    [again, stillHidden, !one.equals(two)],
  );
  await page.context().close();

  // Hidden: no frame is asked for. The page reads `document.hidden`, which the proof switches.
  page = await open(moving, {
    init: () => {
      window.frames_asked = 0;
      window.is_hidden = false;
      const ask = window.requestAnimationFrame;
      window.requestAnimationFrame = (callback) => {
        window.frames_asked += 1;
        return ask(callback);
      };
      Object.defineProperty(document, "hidden", { get: () => window.is_hidden });
    },
  });
  const asked = () => page.evaluate(() => window.frames_asked);
  const hide = (hidden) =>
    page.evaluate((value) => {
      window.is_hidden = value;
      document.dispatchEvent(new Event("visibilitychange"));
      return window.frames_asked;
    }, hidden);
  const before = await hide(true);
  const after = await page.waitForTimeout(700).then(asked);
  await pairs("field: no frame is asked for while hidden", before, after);
  await hide(false);
  await page.waitForTimeout(300);
  await pairs("field: frames are asked for again when shown", true, (await asked()) > after);
  await page.context().close();
  record(name, "field: policy and script errors in the console", [], problems, "");
}

// The mean distance of a capture's pixels from the Workspace's ground, decoded in `decoder`: a page that is
// not sweeping, so opening nothing beside the swept page keeps it visible and its sweep running.
async function groundDistance(decoder, picture) {
  return decoder.evaluate(async (base64) => {
    const bitmap = await createImageBitmap(
      new Blob([Uint8Array.from(atob(base64), (c) => c.charCodeAt(0))], { type: "image/png" }),
    );
    const paint = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d");
    paint.drawImage(bitmap, 0, 0);
    const { data } = paint.getImageData(0, 0, bitmap.width, bitmap.height);
    let total = 0;
    for (let at = 0; at < data.length; at += 4)
      total +=
        Math.abs(data[at] - 245) + Math.abs(data[at + 1] - 247) + Math.abs(data[at + 2] - 251);
    return total / (data.length / 4);
  }, picture.toString("base64"));
}

// The sweep after a confirmed sign-in, on a fake clock: still on the page at 300 and 900 ms, on /workspace after 1.1 s.
async function proveSweep(browser, base) {
  const name = "1440x900";
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    reducedMotion: "no-preference",
  });
  const problems = trackProblems(context);
  const page = await context.newPage();
  answers.clear();
  answers.set("/workspace", WORKSPACE);
  answers.set("/auth/sign-in", ["200", "{}"]);
  answers.set("/auth/me", ["200", '{"account":{"id":"proof"}}']);
  await page.clock.install({ time: 0 });
  await page.clock.pauseAt(1000);
  await page.goto(`${base}/front.html`);
  await ready(page);
  await page.clock.runFor(500);
  await fillSignIn(page, "proof-passcode-not-real");
  // The opaque canvas stays under the panel while the panel's 250 ms fade runs, then covers it.
  // Read from the computed style and a real-time wait, so the checks do not depend on runner speed.
  const layers = () =>
    page.evaluate(() => {
      const canvas = getComputedStyle(document.querySelector("canvas.dotfield"));
      const panel = getComputedStyle(document.querySelector(".panel"));
      const toMs = (text) =>
        text.endsWith("ms") ? Number.parseFloat(text) : Number.parseFloat(text) * 1000;
      const names = canvas.transitionProperty.split(",").map((part) => part.trim());
      const at = names.indexOf("z-index");
      const delays = canvas.transitionDelay.split(",").map((part) => part.trim());
      return {
        canvasZ: canvas.zIndex,
        panelZ: panel.zIndex,
        property: canvas.transitionProperty,
        delay: at < 0 ? Number.NaN : toMs(delays[at % delays.length]),
        fade: toMs(panel.transitionDuration.split(",")[0].trim()),
      };
    });
  const restingLayers = await layers();
  record(name, "sweep: before it the canvas z-index is 0", "0", restingLayers.canvasZ, "");
  record(
    name,
    "sweep: before it the canvas is under the panel",
    true,
    Number.parseInt(restingLayers.canvasZ, 10) < Number.parseInt(restingLayers.panelZ, 10),
    "",
  );
  await formButton(page, copy.signIn.button).click();
  await page.waitForSelector(".panel.leaving");
  const during = await layers();
  record(
    name,
    "sweep: the canvas z-index is transitioned",
    true,
    during.property.split(",").some((part) => part.trim() === "z-index"),
    during.property,
  );
  record(
    name,
    "sweep: the canvas z-index waits for the panel's fade",
    during.fade,
    during.delay,
    "",
  );
  record(name, "sweep: the panel's fade is 250 ms", 250, during.fade, "");
  await page.waitForTimeout(600);
  const over = await layers();
  record(
    name,
    "sweep: after the fade the canvas is over the panel",
    true,
    Number.parseInt(over.canvasZ, 10) > Number.parseInt(over.panelZ, 10),
    `${over.canvasZ} vs ${over.panelZ}`,
  );
  const at = async (ms, label) => {
    await page.clock.runFor(ms);
    await page.waitForTimeout(300);
    const picture = await page.screenshot({ path: path.join(out, `${name}-sweep-${label}.png`) });
    return [picture, page.url()];
  };
  const [, earlyAddress] = await at(300, "300ms");
  const [late, lateAddress] = await at(600, "900ms");
  const front = `${base}/front.html`;
  record(name, "sweep: at 300 ms the page is still the front page", front, earlyAddress, "");
  record(name, "sweep: at 900 ms the page is still the front page", front, lateAddress, "");
  // A page that does not sweep, at the same clock time: the sweep's picture is much nearer the Workspace's ground.
  const control = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    reducedMotion: "no-preference",
  });
  trackProblems(control, problems);
  const idle = await control.newPage();
  await idle.clock.install({ time: 0 });
  await idle.clock.pauseAt(1000);
  await idle.goto(`${base}/front.html`);
  await ready(idle);
  await idle.clock.runFor(1400);
  await idle.waitForTimeout(300);
  const [swept, quiet] = [
    await groundDistance(idle, late),
    await groundDistance(idle, await idle.screenshot()),
  ];
  await control.close();
  record(
    name,
    "sweep: at 900 ms the picture is nearer the Workspace's ground than a page that does not sweep",
    true,
    swept < quiet * 0.8,
    "",
  );
  // Frames land on 16 ms steps under the fake clock, so the total (300 + 600 + 300 = 1.2 s) must pass 1.1 s by a frame.
  await page.clock.runFor(300);
  await page.waitForURL(`${base}/workspace`);
  record(name, "sweep: after 1.1 s the address is /workspace", `${base}/workspace`, page.url(), "");
  record(name, "sweep: policy and script errors in the console", [], problems, "");
  await context.close();
}

// Move the page to the middle of a pinned chapter, or to the sign-in screen.
const placeIn = ({ id, fraction = 0.5 }) => {
  if (!id) {
    window.scrollTo(0, 0);
    return;
  }
  const section = document.getElementById(id);
  if (!section) throw new Error(`Missing chapter: ${id}`);
  const top = section.getBoundingClientRect().top + window.scrollY;
  const span = Math.max(section.offsetHeight - innerHeight, 0);
  window.scrollTo(0, top + span * fraction);
};

// Frame times at 1920 x 1080 over five seconds at the sign-in screen and at each chapter, judged only when
// the machine is not busy; each also counts the draws the field made, so that a page that stopped drawing
// cannot pass by keeping its canvas visible.
async function proveFrames(browser, base, requireL4) {
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    reducedMotion: "no-preference",
  });
  const problems = trackProblems(context);
  await context.addInitScript(() => {
    window.pointDraws = 0;
    const draw = WebGL2RenderingContext.prototype.drawArrays;
    WebGL2RenderingContext.prototype.drawArrays = function (mode, first, count) {
      if (mode === this.POINTS) window.pointDraws += 1;
      return draw.call(this, mode, first, count);
    };
  });
  const page = await context.newPage();
  await page.goto(`${base}/front.html`);
  await ready(page);
  if (requireL4) {
    const renderer = await page
      .locator("canvas.dotfield")
      .first()
      .evaluate((canvas) => {
        const gl = canvas.getContext("webgl2");
        const info = gl?.getExtension("WEBGL_debug_renderer_info");
        return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : null;
      });
    console.log("Front proof WebGL renderer:", renderer);
    record(
      "1920x1080",
      "frame sampling uses ANGLE Vulkan on the NVIDIA L4",
      true,
      typeof renderer === "string" && /ANGLE.*Vulkan.*NVIDIA L4\b/iu.test(renderer),
      "",
    );
  }
  for (const [place, key, fraction] of [
    ["sign-in", ""],
    ["introduction", "intro"],
    ["information flow", "flow"],
    ["AI", "ai"],
    ["tracing a figure", "trace", 0.35],
    ...explainer.parts.map(([part], i) => [part, "parts", (i + 0.6) / 4]),
    ["what you get", "gain", 0],
  ]) {
    await page.evaluate(placeIn, { id: key ? `explainer-${key}` : "", fraction });
    await page.waitForTimeout(1500);
    const { start, end, gaps } = await page.evaluate(
      () =>
        new Promise((resolve) => {
          const sample = () => {
            const [moving, flat] = document.querySelectorAll("canvas.dotfield");
            return {
              shown: Boolean(moving && flat && !moving.hidden && flat.hidden),
              buffer: moving ? [moving.width, moving.height] : null,
              pointDraws: window.pointDraws,
            };
          };
          const gaps = [];
          let start;
          let last;
          let until;
          const next = (now) => {
            if (last === undefined) {
              start = sample();
              until = now + 5000;
            } else gaps.push(now - last);
            last = now;
            if (now < until) requestAnimationFrame(next);
            else resolve({ start, end: sample(), gaps });
          };
          requestAnimationFrame(next);
        }),
    );
    const frameResult = judgeFrames(gaps);
    const liveBuffer = ({ shown, buffer }) => shown && buffer.every((length) => length > 0);
    const dimensions = (sample) => sample.buffer?.join("x") ?? "missing";
    const pointDraws = end.pointDraws - start.pointDraws;
    const valid = [
      liveBuffer(start),
      liveBuffer(end),
      !frameResult.empty,
      pointDraws >= gaps.length,
    ];
    record(
      "1920x1080",
      `frames (${place}): WebGL buffers ${dimensions(start)} → ${dimensions(end)}, ${pointDraws} point draws across ${gaps.length} gaps`,
      [true, true, true, true],
      valid,
      "",
    );
    if (!valid.every(Boolean)) continue;
    if (requireL4) {
      console.log(frameResult.words, `(${place})`);
      record("1920x1080", `${place}: L4 timing sample is judged`, true, frameResult.judged, "");
    }
    record("1920x1080", `${place}: ${frameResult.words}`, true, frameResult.pass, "", {
      judged: frameResult.judged,
    });
  }
  record("1920x1080", "frames: policy and script errors in the console", [], problems, "");
  await context.close();
}

// The chapters with step controls. Trace's three buttons name parts of one example.
const TRACE_STEPS = [
  "Net leverage, as a report states it",
  "Illustrative figures, $m",
  "The page in the filing",
];
const TRACE_BREAKS = [0, 0.22, 0.5, 1];
const CHAPTERS = [
  ["flow", explainer.stages.map((one) => one[0]), explainer.stages.map((one) => one[2])],
  ["ai", explainer.steps.map((one) => one[0]), explainer.steps.map((one) => one[1])],
  ["trace", TRACE_STEPS, TRACE_STEPS],
  ["parts", explainer.parts.map((one) => one[0]), explainer.parts.map((one) => one[1])],
];
const LABELS_BY_PART = [
  ["Spread", "Leverage"],
  [...explainer.issuers, ...explainer.changeLabels],
  [...explainer.signalSources, "Your issuers"],
  ["Each block is a module; it fills as the module finishes"],
];
const EXPLAINER_TEXT = [
  ...explainer.strings,
  ...explainer.stages.flat(2),
  ...explainer.steps.flat(),
  ...explainer.parts.flat(),
  ...explainer.lanes,
  ...explainer.table.flat(),
  ...LABELS_BY_PART.flat(),
];

const visibleText = (scope, text) => scope.getByText(text, { exact: true });
const inWindow = (locator, minimumWidth = 1) =>
  locator.evaluateAll((elements, width) =>
    elements.some((element) => {
      const box = element.getBoundingClientRect();
      return (
        element.checkVisibility({ opacityProperty: true, visibilityProperty: true }) &&
        box.width > width &&
        box.height > 1 &&
        box.left >= 0 &&
        box.right <= innerWidth &&
        box.top >= 0 &&
        box.bottom <= innerHeight
      );
    }), minimumWidth,
  );

const missingText = async (scope, strings) => {
  const tree = await scope.ariaSnapshot();
  return [...new Set(strings)].filter((one) => !tree.includes(one));
};

async function proveNewStepText(section, key, index, name, mode, label, shot) {
  if (key === "trace") {
    const table = section.getByRole("table", { name: TRACE_STEPS[1], exact: true });
    const rows = await table.getByRole("row").evaluateAll((items) =>
      items.map((row) => [...row.cells].map((cell) => cell.textContent.trim())),
    );
    record(name, `${label}: Trace example, exact rows and caption`, explainer.table, rows, shot);
    // The table is the readable ratio when the still canvas cannot form the numeral.
    const landmarks = [
      await inWindow(buttonNamed(section, TRACE_STEPS[index])),
      await inWindow(table),
      await inWindow(visibleText(table, explainer.table.at(-1)[1])),
    ];
    record(name, `${label}: Trace caption, table and ratio fit`, [true, true, true], landmarks, shot);
  } else {
    const labels = [explainer.parts[index][1], ...LABELS_BY_PART[index]];
    const seen = await Promise.all(labels.map((words) => inWindow(visibleText(section, words))));
    record(name, `${label}: active description and labels fit`, [], labels.filter((_, i) => !seen[i]), shot);
  }
  if (mode === "reduced") {
    record(
      name,
      `${label}: no text animations in reduced motion`,
      [],
      await section.evaluate((element) => element.getAnimations({ subtree: true }).map((animation) => animation.id)),
      shot,
    );
  }
}
// The page's own pictures, without its words: the explainer, the banner and the form are hidden for a capture.
const pictureOnly = (page) =>
  page.evaluate(() => {
    for (const selector of ["#explainer", ".banner", ".panel"])
      document.querySelector(selector).style.visibility = "hidden";
  });
const wordsBack = (page) =>
  page.evaluate(() => {
    for (const selector of ["#explainer", ".banner", ".panel"])
      document.querySelector(selector).style.visibility = "";
  });

async function proveChapterPicture(page, name, mode, label, shot) {
  const visibility = () =>
    page.evaluate(() => {
      const [moving, flat] = document.querySelectorAll("canvas.dotfield");
      if (!moving || !flat) return null;
      const shown = (canvas) => {
        const style = getComputedStyle(canvas);
        return !canvas.hidden && style.display !== "none" && style.visibility === "visible";
      };
      return [shown(moving), shown(flat)];
    });
  const expected = mode === "no-webgl" ? [false, true] : [true, false];
  const canvas = page.locator("canvas.dotfield:visible").first();
  await pictureOnly(page);
  try {
    const start = await visibility();
    const first = await canvas.screenshot();
    await page.waitForTimeout(500);
    const second = await canvas.screenshot();
    const end = await visibility();
    record(
      name,
      `${label}: canvas visibility at both captures`,
      [expected, expected],
      [start, end],
      shot,
    );
    record(
      name,
      `${label}: pixels change over 500 ms`,
      mode === "moving",
      !first.equals(second),
      shot,
    );
    if (mode === "no-webgl") {
      const hasInk = await canvas.evaluate((element) =>
        element.getContext("2d").getImageData(0, 0, element.width, element.height).data
          .some((value, index) => index % 4 === 3 && value !== 0),
      );
      record(name, `${label}: the 2D still contains painted points`, true, hasInk, shot);
    }
    return first;
  } finally {
    await wordsBack(page);
  }
}

// Each chapter at each step, moving, under reduced motion and without WebGL2: the step is marked, its sentence
// is in the window, the picture changed, and the sentence animates only where motion is allowed.
async function proveSteps(browser, base, viewport) {
  const name = viewport.name;
  const modes = [
    ["moving", { reducedMotion: "no-preference" }, undefined],
    ["reduced", { reducedMotion: "reduce" }, undefined],
    ["no-webgl", { reducedMotion: "no-preference" }, WEBGL_OFF],
  ];
  for (const [mode, options, init] of modes) {
    const context = await browser.newContext({ viewport, ...options });
    const problems = trackProblems(context);
    if (init) await context.addInitScript(init);
    const page = await context.newPage();
    await page.goto(`${base}/front.html`);
    await ready(page);
    await page.evaluate(() => document.fonts.ready);
    const settle = () => page.waitForTimeout(mode === "moving" ? 1600 : 200);
    await page.evaluate(placeIn, { id: "explainer-intro" });
    await settle();
    const intro = path.join(out, `${name}-explainer-${mode}-intro.png`);
    await page.screenshot({ path: intro });
    let before = await proveChapterPicture(page, name, mode, `explainer ${mode}: intro`, intro);
    for (const [key, names, sentences] of CHAPTERS)
      for (const [i, step] of names.entries()) {
        const label = `explainer ${mode}: ${key} step ${i + 1}`;
        const section = chapter(page, key);
        await buttonNamed(section, step).click();
        // A fixed canvas can be cropped at different scroll positions while the page is moving.
        // Compare stills after the selected step has reached its place in the viewport.
        await page.waitForFunction(
          ({ chapter, fraction, interval }) => {
            const section = document.getElementById(`explainer-${chapter}`);
            if (!section) return false;
            const span = section.offsetHeight - innerHeight;
            const top = -section.getBoundingClientRect().top;
            if (interval) return top >= span * interval[0] - 1 && top < span * interval[1];
            return Math.abs(top - span * fraction) <= 1;
          },
          {
            chapter: key,
            fraction: (i + (key === "parts" ? 0.6 : 0.5)) / names.length,
            interval: key === "trace" ? TRACE_BREAKS.slice(i, i + 2) : undefined,
          },
        );
        await settle();
        const shot = path.join(out, `${name}-explainer-${mode}-${key}-${i + 1}.png`);
        await page.screenshot({ path: shot });
        record(
          name,
          `${label}: one current button for the chapter`,
          1,
          await section.locator('button[aria-current="step"]').and(buttonNamed(section, step)).count(),
          shot,
        );
        record(name, `${label}: no second current button`, 1, await section.locator('button[aria-current="step"]').count(), shot);
        if (key === "flow" || key === "ai") {
          const sentence = section.locator(".say, .stepsay").filter({ hasText: sentences[i] });
          record(name, `${label}: its sentence is in the window`, true, await inWindow(sentence, 40), shot);
          record(
            name,
            `${label}: the sentence animates only where motion is allowed`,
            mode === "reduced" ? "none" : "up",
            await sentence.evaluate((holder) => getComputedStyle(holder).animationName),
            shot,
          );
        } else await proveNewStepText(section, key, i, name, mode, label, shot);
        const picture = await proveChapterPicture(page, name, mode, label, shot);
        record(
          name,
          `${label}: the picture differs from the previous view`,
          true,
          !picture.equals(before),
          shot,
        );
        before = picture;
      }
    await page.evaluate(placeIn, { id: "explainer-gain", fraction: 0 });
    await settle();
    const gain = path.join(out, `${name}-explainer-${mode}-gain.png`);
    await page.screenshot({ path: gain });
    const closing = await proveChapterPicture(page, name, mode, `explainer ${mode}: closing`, gain);
    record(name, `explainer ${mode}: closing picture differs from Runs`, true, !closing.equals(before), gain);
    record(name, `explainer ${mode}: policy and script errors in the console`, [], problems, "");
    await context.close();
  }
}

const NAV_LABEL = "What is Credit OS";
const banner = (page) => page.locator("button.banner");
const chapterNav = (page) => page.getByRole("navigation", { name: NAV_LABEL, exact: true });

// Record page-initiated scrolls without replacing their browser behavior.
const watchScrolls = () => {
  window.proofScrolls = [];
  const scrollTo = window.scrollTo;
  window.scrollTo = function (...args) {
    if (typeof args[0] === "object") window.proofScrolls.push(args[0].behavior ?? null);
    return scrollTo.apply(this, args);
  };
  const scrollIntoView = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = function (...args) {
    window.proofScrolls.push(args[0]?.behavior ?? null);
    return scrollIntoView.apply(this, args);
  };
};

async function proveChapterNavigation(page, name) {
  await banner(page).press("Enter");
  await page.locator("#explainer header:not([inert])").waitFor();
  const nav = chapterNav(page);
  record(name, "chapter buttons in order", explainer.nav.map(([, label]) => label), await nav.getByRole("button").allTextContents(), "");
  const header = page.locator("#explainer header");
  const tabTo = async (control, label) => {
    await page.keyboard.press("Tab");
    const focused = await control.evaluate((element) => element === document.activeElement);
    record(name, `chapter bar: Tab reaches ${label} with a focus outline`, [true, FOCUS], [focused, await outlineOf(page)], "");
  };
  await tabTo(buttonNamed(header, "Credit OS"), "Credit OS");
  for (const [key, label] of explainer.nav) {
    const control = buttonNamed(nav, label);
    await tabTo(control, label);
    await page.keyboard.press("Enter");
    record(
      name,
      `chapter bar: Enter opens ${label}`,
      ["true", true],
      [await control.getAttribute("aria-current"), await inWindow(chapter(page, key).getByRole("heading").first())],
      "",
    );
  }
  await tabTo(buttonNamed(header, "Sign in"), "Sign in");
  for (const label of ["Credit OS", "Sign in", CLOSING_SIGN_IN]) {
    await page.evaluate(placeIn, { id: "explainer-gain" });
    await page.locator("#explainer header:not([inert])").waitFor();
    await buttonNamed(label === CLOSING_SIGN_IN ? chapter(page, "gain") : header, label).press("Enter");
    record(name, `Enter on ${label}: returns to top`, 0, await page.evaluate(() => scrollY), "");
    if (label !== "Credit OS")
      record(name, `Enter on ${label}: focuses email`, "front-email", await page.evaluate(() => document.activeElement?.id), "");
  }
}

// Use real scrolling, without activating a step control, to traverse the W4 intervals in both directions.
async function proveScrollSteps(page, name) {
  for (const [key, names] of CHAPTERS.slice(2)) {
    const fractions = key === "trace" ? [0.1, 0.23, 0.51] : [0.15, 0.4, 0.65, 0.9];
    for (const index of [...names.keys(), 0]) {
      await page.evaluate(placeIn, { id: `explainer-${key}`, fraction: fractions[index] });
      // The scrolling event updates the selected step before the browser paints.
      await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
      const section = chapter(page, key);
      const current = section.locator('button[aria-current="step"]');
      record(name, `${key}: scrolling alone selects ${names[index]}`, [1, 1], [await current.count(), await current.and(buttonNamed(section, names[index])).count()], "");
    }
  }
}

// Tab reaches every step and Enter marks it. The accessibility tree holds every sentence.
async function proveKeyboard(browser, base, viewport) {
  const name = viewport.name;
  const context = await browser.newContext({ viewport, reducedMotion: "reduce" });
  const problems = trackProblems(context);
  await context.addInitScript(watchScrolls);
  const page = await context.newPage();
  await page.goto(`${base}/front.html`);
  await ready(page);
  await page.mouse.click(2, 2);
  const wanted = CHAPTERS.flatMap(([, names]) => names);
  const reached = new Set();
  const outlined = new Set();
  for (let tabs = 0; tabs < 80 && reached.size < wanted.length; tabs += 1) {
    await page.keyboard.press("Tab");
    const stop = await page.evaluate(() => {
      const now = document.activeElement;
      return {
        text: now?.getAttribute("aria-label") ?? now?.textContent.trim() ?? "",
        step: now?.matches("#explainer li button") ?? false,
      };
    });
    if (!stop.step || reached.has(stop.text)) continue;
    if ((await outlineOf(page)) === FOCUS) outlined.add(stop.text);
    await page.keyboard.press("Enter");
    const now = await page.evaluate(() => document.activeElement?.getAttribute("aria-current"));
    if (now === "step") reached.add(stop.text);
  }
  const marked = wanted.filter((one) => reached.has(one));
  record(name, "explainer: Tab and Enter reach and mark every step", wanted, marked, "");
  record(name, "explainer: focus outline on every step", wanted, wanted.filter((one) => outlined.has(one)), "");
  await proveChapterNavigation(page, name);
  const scrolls = await page.evaluate(() => window.proofScrolls);
  record(name, "explainer: keyboard-triggered scrolls are instant with reduced motion", Array.from({ length: wanted.length + 9 }, () => "auto"), scrolls, "");
  await proveScrollSteps(page, name);
  const root = page.locator("#explainer");
  record(name, "explainer: the accessibility tree holds all frozen chapter text", [], await missingText(root, EXPLAINER_TEXT), "");
  record(name, "explainer: no live region", 0, await root.locator("[aria-live], [role='alert'], [role='status'], [role='log']").count(), "");
  record(name, "explainer: every canvas is aria-hidden", 0, await page.locator("canvas:not([aria-hidden=true])").count(), "");
  record(name, "explainer keyboard: policy and script errors in the console", [], problems, "");
  await context.close();
}

const CHAPTER_HEADINGS = [
  "Thousands of pages in. One credit view out.",
  "How information flows",
  "AI does the reasoning. Code does the checking. People decide.",
  "Every figure leads back to its page",
  "Four places to work",
  "What you get",
  "What it will not do",
];

async function proveNarrow(page, name) {
  const root = page.locator("#explainer");
  const form = page.locator("form");
  const email = labelled(page, copy.signIn.fields[0]);
  const closing = buttonNamed(root, CLOSING_SIGN_IN);
  const panelShot = path.join(out, `${name}-narrow-sign-in.png`);
  await page.screenshot({ path: panelShot });
  const fillsWidth = await page.locator(".panel").evaluate((panel) => {
    const box = panel.getBoundingClientRect();
    return box.left === 0 && box.right === document.documentElement.clientWidth;
  });
  record(name, "narrow: panel fills the viewport width", true, fillsWidth, panelShot);
  await email.fill("proof@example.org");
  await formButton(page, copy.signIn.button).click();
  const message = form.getByRole("alert");
  record(name, "narrow: form validates a missing passcode", copy.messages.passcodeEmpty, await message.textContent(), panelShot);

  await banner(page).press("Enter");
  const intro = path.join(out, `${name}-narrow-explainer.png`);
  await page.screenshot({ path: intro });
  record(name, "narrow: banner reaches the introduction", true, await inWindow(chapter(page, "intro").getByRole("heading").first()), intro);
  record(name, "narrow: no canvas or bar", [0, 0], [await page.locator("canvas").count(), await root.locator("header").count()], intro);
  record(name, "narrow: chapter headings in order", CHAPTER_HEADINGS, await root.getByRole("heading", { level: 2 }).allTextContents(), intro);
  const missing = await missingText(root, [...EXPLAINER_TEXT, ...explainer.nav.map(([, label]) => label)]);
  record(name, "narrow: accessibility tree holds all frozen chapter text", [], missing, intro);
  const layout = await root.evaluate((element) => {
    const sections = [...element.querySelectorAll(":scope > section")];
    const boxes = sections.map((section) => section.getBoundingClientRect());
    const defects = [...element.querySelectorAll("section, h2, ol, ul, dl, li, p, table")]
      .filter((node) => {
        const style = getComputedStyle(node);
        const box = node.getBoundingClientRect();
        return (
          /absolute|fixed|sticky/u.test(style.position) ||
          style.clipPath !== "none" ||
          box.width < 2 || box.height < 2 ||
          box.left < 0 || box.right > document.documentElement.clientWidth + 1
        );
      })
      .map((node) => node.textContent.trim().slice(0, 80));
    return {
      sections: sections.length,
      ordered: boxes.every((box, i) => i === 0 || box.top >= boxes[i - 1].bottom - 1),
      defects,
    };
  });
  record(name, "narrow: six chapters, in order, normal flow without clipping", { sections: 6, ordered: true, defects: [] }, layout, intro);
  for (const [key, , sentences] of CHAPTERS) {
    const items = await chapter(page, key).getByRole("listitem").allTextContents();
    record(name, `narrow: ${key} text in lists`, [], sentences.filter((sentence) => !items.some((item) => item.includes(sentence))), intro);
  }
  await closing.press("Enter");
  record(name, "narrow: closing sign-in button restores the form and its value", [0, "front-email", "proof@example.org"], [await page.evaluate(() => scrollY), await page.evaluate(() => document.activeElement?.id), await email.inputValue()], panelShot);
}

// At 1024 wide the diagrams fit. Below that the complete explainer is laid out as normal text.
async function proveWidths(browser, base) {
  for (const width of [1024, 1000, 320]) {
    const context = await browser.newContext({
      viewport: { width, height: 768 },
      reducedMotion: "reduce",
    });
    const problems = trackProblems(context);
    const page = await context.newPage();
    await page.goto(`${base}/front.html`);
    await page.waitForSelector("form");
    const name = `${String(width)}x768`;
    if (width < WIDE) {
      await proveNarrow(page, name);
    } else {
      await ready(page);
      await buttonNamed(chapter(page, "flow"), CHAPTERS[0][1][0]).click();
      const fit = await page.evaluate(() => {
        const extent = (element) => {
          const range = document.createRange();
          range.selectNodeContents(element);
          return range.getBoundingClientRect();
        };
        const stages = [...document.querySelectorAll(".stages > li")].map((stage) =>
          [...stage.querySelectorAll("button, li")].map(extent),
        );
        const right = stages.map((boxes) => Math.max(...boxes.map((box) => box.right)));
        const left = stages.map((boxes) => Math.min(...boxes.map((box) => box.left)));
        return {
          outside: right.some((edge) => edge > innerWidth),
          crossing: right.some((edge, i) => i + 1 < left.length && edge > left[i + 1]),
        };
      });
      record(
        name,
        "explainer: no stage leaves the window or crosses the next",
        [false, false],
        [fit.outside, fit.crossing],
        "",
      );
    }
    const sideways = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    record(name, "explainer: no sideways scroll", false, sideways, "");
    record(name, "explainer width: policy and script errors in the console", [], problems, "");
    await context.close();
  }
}

// Each chapter beside the approved mock at 1440 x 900, for a person to compare (--mock <file>).
async function proveBesideMock(browser, base, mockFile) {
  const name = "1440x900";
  if (!mockFile) {
    record(name, "explainer: captured beside the mock", true, null, "", { judged: false });
    return;
  }
  const viewport = { width: 1440, height: 900 };
  const problems = [];
  const open = async (address) => {
    const context = await browser.newContext({ viewport, reducedMotion: "reduce" });
    trackProblems(context, problems);
    const page = await context.newPage();
    await page.goto(address);
    await page.evaluate(() => document.fonts.ready);
    return page;
  };
  const [mine, mock] = [
    await open(`${base}/front.html`),
    await open(pathToFileURL(path.resolve(mockFile)).href),
  ];
  // The mock predates Trace's buttons. Its headings still let both pages use the same scroll fractions.
  const showChapter = (page, heading, fraction) =>
    page.getByRole("heading", { name: heading, exact: true }).evaluate((title, progress) => {
      const section = title.closest("section");
      const top = section.getBoundingClientRect().top + scrollY;
      window.scrollTo(0, top + Math.max(section.offsetHeight - innerHeight, 0) * progress);
    }, fraction);
  const views = [
    ["sign-in"],
    ["introduction", CHAPTER_HEADINGS[0], 0.33],
    ["information flow", CHAPTER_HEADINGS[1], 3.5 / 6],
    ["AI", CHAPTER_HEADINGS[2], 3.5 / 8],
    ...TRACE_STEPS.map((_, i) => [`trace-${i + 1}`, CHAPTER_HEADINGS[3], [0.11, 0.36, 0.75][i]]),
    ...explainer.parts.map(([label], i) => [label, CHAPTER_HEADINGS[4], (i + 0.6) / 4]),
    ["what you get", CHAPTER_HEADINGS[5], 0],
  ];
  for (const [view, heading, fraction] of views) {
    if (heading) await Promise.all([mine, mock].map((page) => showChapter(page, heading, fraction)));
    await Promise.all([mine, mock].map((page) => page.waitForTimeout(400)));
    const [left, right] = await Promise.all([mine, mock].map((page) => page.screenshot()));
    const both = await mine.context().newPage();
    const picture = (shot) =>
      `<img width="720" src="data:image/png;base64,${shot.toString("base64")}">`;
    await both.setContent(
      `<body style="margin:0;display:flex">${picture(left)}${picture(right)}</body>`,
    );
    const shot = path.join(out, `${name}-explainer-beside-mock-${slug(view)}.png`);
    await both.screenshot({ path: shot });
    await both.close();
    const words = `explainer: ${view} captured beside the mock (build left, mock right)`;
    record(name, words, true, true, shot);
  }
  record(name, "explainer beside mock: policy and script errors in the console", [], problems, "");
  await Promise.all([mine, mock].map((page) => page.context().close()));
}

async function proveTraceSpacing(page, name) {
  await page.evaluate(placeIn, { id: "explainer-trace", fraction: 0.75 });
  const trace = chapter(page, "trace");
  const filing = buttonNamed(trace, TRACE_STEPS[2]);
  await filing.and(trace.locator('button[aria-current="step"]')).waitFor();
  const shot = path.join(out, `${name}-trace-filing-spacing.png`);
  await page.screenshot({ path: shot });
  const table = await trace.getByRole("table", { name: TRACE_STEPS[1], exact: true }).boundingBox();
  const caption = await filing.boundingBox();
  const row = await trace.locator(".filing-row").boundingBox();
  // The filing caption starts at the dotted page's left edge. Both must clear the table.
  const gap = table && caption && row ? Math.min(caption.x, row.x) - (table.x + table.width) : null;
  record(
    name,
    `Trace table and filing have at least 12 px of horizontal space (measured ${gap})`,
    true,
    gap >= 12,
    shot,
  );
}

async function provePages(browser, base, mockFile) {
  for (const viewport of VIEWPORTS) {
    const context = await browser.newContext({ viewport, reducedMotion: "reduce" });
    const problems = trackProblems(context);
    const page = await context.newPage();
    await page.goto(`${base}/front.html`);
    await ready(page);
    await page.evaluate(() => document.fonts.ready);
    await proveShell(page, viewport, problems);
    await proveSignIn(page, viewport.name);
    await proveInvite(page, viewport.name);
    if (isWide(page)) await proveTraceSpacing(page, viewport.name);
    record(
      viewport.name,
      "no sideways scroll after the states",
      false,
      await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
      ),
      "",
    );
    record(viewport.name, "script errors after the states", [], problems.splice(0), "");
    await context.close();
  }
  for (const viewport of VIEWPORTS.filter((one) => one.width >= WIDE))
    await proveField(browser, base, viewport);
  for (const viewport of VIEWPORTS.slice(0, 2)) {
    await proveSteps(browser, base, viewport);
    await proveKeyboard(browser, base, viewport);
  }
  await proveWidths(browser, base);
  await proveBesideMock(browser, base, mockFile);
  await proveSweep(browser, base);
}

async function main() {
  const channel = parseChannel();
  const mode = parseProofMode();
  const mockFile = option("mock", undefined);
  const givenDist = option("dist", undefined);
  const sha = spawnSync("git", ["rev-parse", "HEAD"], {
    cwd: repo,
    encoding: "utf8",
  }).stdout.trim();
  out = path.resolve(option("out", path.join(repo, "proof-artifacts", "front", sha)));
  await mkdir(out, { recursive: true });
  const temporary = givenDist ? null : await mkdtemp(path.join(os.tmpdir(), "front-proof-"));
  let browser;
  let server;
  let summary = { total: 0, failedCount: 0, unjudgedCount: 0, failed: false };
  try {
    let dist;
    let built;
    if (givenDist) {
      dist = path.resolve(givenDist);
      built = `unverified: ${dist}`;
    } else {
      dist = path.join(temporary, "dist");
      buildFront(dist);
      built = "from source";
    }
    const served = await serve(
      await servedFiles(dist, givenDist ? dist : path.join(web, "public")),
    );
    server = served.server;
    const port = served.port;
    browser = await chromium.launch({
      channel,
      ignoreDefaultArgs: ["--disable-back-forward-cache"],
      args:
        mode === "frames"
          ? ["--enable-gpu", "--use-gl=angle", "--use-angle=vulkan", "--enable-features=Vulkan"]
          : [],
    });
    const version = browser.version();
    const base = `http://127.0.0.1:${port}`;
    if (mode !== "frames") await provePages(browser, base, mockFile);
    if (mode !== "functional") await proveFrames(browser, base, mode === "frames");
    if (mode !== "frames") await proveAnswers(browser, base);
    summary = summarizeRecords(records);
    await writeFile(
      path.join(out, "record.json"),
      `${JSON.stringify(
        {
          commit: sha,
          built,
          mode,
          source: await sourceProvenance(repo),
          browser: `${channel} ${version}`,
          records,
        },
        null,
        2,
      )}\n`,
    );
  } finally {
    await browser?.close();
    server?.close();
    if (temporary) await rm(temporary, { recursive: true, force: true });
  }
  const unjudgedNote = summary.unjudgedCount ? `, ${summary.unjudgedCount} unjudged` : "";
  console.log(
    `${summary.total} checks, ${summary.failedCount} failed${unjudgedNote}; captures in ${out}`,
  );
  process.exit(summary.failed ? 1 : 0);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  await main();
}
