// Browser proof of the signed-out front page. It serves the built web/dist as static files from a
// fixed list (never from the request path), opens /front.html in a real browser and checks what is
// drawn. Captures go to proof-artifacts/front/<commit SHA>/. Exit status is non-zero when a check fails.
//
//   node web/scripts/front-proof.mjs [--channel msedge] [--dist <folder>] [--out <folder>]
//
// There is no service behind the page. A path the proof has not set gets a 404, which the page
// words as "could not be reached"; proveAnswers sets /auth/... replies to drive every other ending.
// Without --dist the page is built from this checkout into a temporary folder, so the proof never
// judges an old web/dist. /workspace answers a one-line page: it is only a landing place for the
// sign-in redirect and proves nothing about the Workspace.
import { spawnSync } from "node:child_process";
import { mkdir, mkdtemp, readFile, readdir, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import { createServer } from "node:http";
import path from "node:path";
import { chromium } from "playwright";
import { sourceProvenance } from "./source-provenance.mjs";

// The words come from the frozen copy key, never from the page being proved.
const copy = JSON.parse(
  await readFile(path.resolve(import.meta.dirname, "../src/front/keys/panel-copy.json"), "utf8"),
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

function option(name, fallback) {
  const at = process.argv.indexOf(`--${name}`);
  const value = at === -1 ? undefined : process.argv[at + 1];
  return value ?? fallback;
}

const channel = option("channel", "msedge");
const givenDist = option("dist", undefined);
const sha = spawnSync("git", ["rev-parse", "HEAD"], { cwd: repo, encoding: "utf8" }).stdout.trim();
const out = path.resolve(option("out", path.join(repo, "proof-artifacts", "front", sha)));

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
const WORKSPACE = ["200", "<!doctype html><title>Landing</title><p>Landing place.</p>"];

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
function record(viewport, state, expected, observed, capture) {
  const ok = JSON.stringify(expected) === JSON.stringify(observed);
  records.push({ viewport, state, expected, observed, capture, ok });
  if (!ok)
    console.error(
      `FAIL ${viewport} ${state}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(observed)}`,
    );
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
    const mark = document.querySelector("svg.stillmark");
    const box = mark?.getBoundingClientRect();
    const ground = document.querySelector(".ground");
    const hidden = [document.documentElement, document.body, ground].map((element) =>
      element ? getComputedStyle(element).overflow : "missing",
    );
    return {
      ground: getComputedStyle(document.body).backgroundColor,
      symbol: mark ? getComputedStyle(mark).fill : null,
      symbolInside: box
        ? box.width > 0 &&
          box.height > 0 &&
          box.top >= 0 &&
          box.bottom <= innerHeight &&
          box.left >= 0 &&
          box.right <= innerWidth
        : false,
      // From 1024 wide the form takes the right 40%: the symbol stays in the left 60%.
      symbolLeft: box ? innerWidth < 1024 || box.right <= innerWidth * 0.6 : false,
      hasGround: ground !== null,
      clipped: hidden.some((value) => value.includes("hidden")),
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      fonts: [...document.fonts].filter((face) => face.status === "loaded").length,
    };
  });
  record(name, "ground", GROUND, seen.ground, shot);
  record(name, "symbol colour", SYMBOL, seen.symbol, shot);
  record(name, "symbol inside the window, all four sides", true, seen.symbolInside, shot);
  record(name, "symbol left of the form column", true, seen.symbolLeft, shot);
  record(name, "the .ground element exists", true, seen.hasGround, shot);
  record(name, "no overflow hidden on html, body or the ground", false, seen.clipped, shot);
  record(name, "both Geist faces loaded", 2, seen.fonts, shot);
  record(name, "no sideways scroll", false, seen.sideways, shot);
  record(name, "policy and script errors in the console", [], problems.splice(0), shot);
}

const labelled = (page, label) => page.getByLabel(label, { exact: true });
const slug = (text) => text.replaceAll(/\W+/gu, "-");

// Click a submit button and wait for the reply to that very post, then for the button to be idle.
async function submitAndWait(page, button, endpoint, idleName) {
  await Promise.all([
    page.waitForResponse(
      (reply) => reply.request().method() === "POST" && new URL(reply.url()).pathname === endpoint,
    ),
    button.click(),
  ]);
  const idle = page.getByRole("button", { name: idleName, exact: true });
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
  // Edge leaves the page's controls for its own chrome and reports the body as the active element.
  const leaves = await page.evaluate(() => document.activeElement === document.body);
  record(name, `${mode}: tab order`, expected, seen, shot);
  record(
    name,
    `${mode}: focus outline on every stop`,
    expected.map(() => FOCUS),
    outlines,
    shot,
  );
  record(name, `${mode}: each control keeps its corners while focused`, resting, radii, shot);
  record(name, `${mode}: one more Tab rests the focus on document.body`, true, leaves, shot);
}

// The whole form can be reached by scrolling, at any window height.
async function reachable(page, name, state, lastControl) {
  const seen = await page.evaluate((selector) => {
    window.scrollTo(0, 0);
    const top = document.querySelector("h1").getBoundingClientRect().top;
    window.scrollTo(0, document.documentElement.scrollHeight);
    const bottom = document.querySelector(selector).getBoundingClientRect().bottom;
    const form = document.querySelector("form").getBoundingClientRect();
    const mark = document.querySelector("svg.stillmark").getBoundingClientRect();
    window.scrollTo(0, 0);
    return {
      topReachable: top >= 0,
      bottomReachable: bottom <= innerHeight,
      // From 1024 wide the symbol is left of the form; being above it does not count.
      markClear: innerWidth < 1024 || mark.right <= form.left,
    };
  }, lastControl);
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
  await side.waitForSelector("svg.stillmark");
  const markTop = () =>
    side.evaluate(
      () => document.querySelector("svg.stillmark").getBoundingClientRect().top + scrollY,
    );
  const resting = await markTop();
  await side.getByRole("button", { name: copy.signIn.button, exact: true }).click();
  await side.locator('[role="alert"]').waitFor();
  record(name, "sign-in: a message does not move the symbol", resting, await markTop(), "");
  await side.close();
}

async function proveSignIn(page, name) {
  const words = copy.signIn;
  const button = page.getByRole("button", { name: words.button, exact: true });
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
  const button = page.getByRole("button", { name: words.button, exact: true });
  const [email, code, passcode] = words.fields.map((label) => labelled(page, label));
  await page.getByRole("button", { name: copy.signIn.switch, exact: true }).click();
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
  const show = page.getByRole("button", { name: words.showPasscode, exact: true });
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
  await page.getByRole("button", { name: words.switch, exact: true }).click();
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
  const page = await context.newPage();
  const fresh = async (state, reply) => {
    answers.clear();
    answers.set("/workspace", WORKSPACE);
    for (const [route, one] of Object.entries(reply)) answers.set(route, one);
    asked.length = 0;
    await page.goto(`${base}/front.html`);
    await page.waitForSelector("svg.stillmark");
  };
  const [email, passcode] = copy.signIn.fields.map((label) => labelled(page, label));
  const signInButton = page.getByRole("button", { name: copy.signIn.button, exact: true });

  let state = "sign-in 401";
  await fresh(state, { "/auth/sign-in": ["401", '{"error":"no"}'] });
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
  await fresh(state, { "/auth/sign-in": ["429", '{"error":"locked"}'] });
  await fillSignIn(page, "proof-passcode-not-real");
  await signInButton.click();
  await expectAlert(page, name, state, copy.messages.locked429);
  await cleanAddress(page, name, state, base);

  state = "invite 401 with Show on";
  await fresh(state, { "/auth/invite": ["401", '{"error":"no"}'] });
  await page.getByRole("button", { name: copy.signIn.switch, exact: true }).click();
  await labelled(page, copy.invite.fields[0]).fill("proof@example.org");
  await labelled(page, copy.invite.fields[1]).fill("ABCD-EFGH-JKLM");
  await labelled(page, copy.invite.fields[2]).fill("proof-passcode-not-real");
  await page.getByRole("button", { name: copy.invite.showPasscode, exact: true }).click();
  await page.getByRole("button", { name: copy.invite.button, exact: true }).click();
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
  await fresh(state, { "/auth/invite": ["200", "{}"], "/auth/me": ["200", '{"account":null}'] });
  await page.getByRole("button", { name: copy.signIn.switch, exact: true }).click();
  await labelled(page, copy.invite.fields[0]).fill("proof@example.org");
  await labelled(page, copy.invite.fields[1]).fill("ABCD-EFGH-JKLM");
  await labelled(page, copy.invite.fields[2]).fill("proof-passcode-not-real");
  await page.getByRole("button", { name: copy.invite.button, exact: true }).click();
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
  await fresh(state, {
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
    .catch(() => undefined);
  await page.waitForSelector("svg.stillmark");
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
  await context.close();
}

await mkdir(out, { recursive: true });
const temporary = givenDist ? null : await mkdtemp(path.join(os.tmpdir(), "front-proof-"));
let browser;
let server;
let failed = false;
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
  const served = await serve(await servedFiles(dist, givenDist ? dist : path.join(web, "public")));
  server = served.server;
  const port = served.port;
  browser = await chromium.launch({ channel, ignoreDefaultArgs: ["--disable-back-forward-cache"] });
  const version = browser.version();
  for (const viewport of VIEWPORTS) {
    const context = await browser.newContext({ viewport, reducedMotion: "reduce" });
    const page = await context.newPage();
    const problems = [];
    page.on("console", (message) => {
      // The page's own posts get a 404 or are aborted here, which the browser logs as an error.
      if (message.location().url.includes("/auth/")) return;
      if (message.type() === "error" || /content security policy|refused/iu.test(message.text()))
        problems.push(message.text());
    });
    page.on("pageerror", (error) => problems.push(error.message));
    await page.goto(`http://127.0.0.1:${port}/front.html`);
    await page.waitForSelector("svg.stillmark");
    await page.evaluate(() => document.fonts.ready);
    await proveShell(page, viewport, problems);
    await proveSignIn(page, viewport.name);
    await proveInvite(page, viewport.name);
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
  await proveAnswers(browser, `http://127.0.0.1:${port}`);
  failed = records.some((one) => !one.ok);
  await writeFile(
    path.join(out, "record.json"),
    `${JSON.stringify(
      {
        commit: sha,
        built,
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
console.log(
  `${records.length} checks, ${records.filter((one) => !one.ok).length} failed; captures in ${out}`,
);
process.exit(failed ? 1 : 0);
