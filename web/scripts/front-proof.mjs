// Browser proof of the signed-out front page. It serves the built web/dist as static files from a
// fixed list (never from the request path), opens /front.html in a real browser and checks what is
// drawn. Captures go to proof-artifacts/front/<commit SHA>/. Exit status is non-zero when a check fails.
//
//   node web/scripts/front-proof.mjs [--channel msedge] [--dist <folder>] [--out <folder>]
//
// There is no service behind the page, so a post to /auth/... gets a 404: the "could not be
// reached" state, which is the state this proof drives.
import { spawnSync } from "node:child_process";
import { mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import path from "node:path";
import { chromium } from "playwright";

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
const dist = path.resolve(option("dist", path.join(web, "dist")));
const sha = spawnSync("git", ["rev-parse", "HEAD"], { cwd: repo, encoding: "utf8" }).stdout.trim();
const out = path.resolve(option("out", path.join(repo, "proof-artifacts", "front", sha)));

// The files that may be served: this list, read once, and nothing the request names beyond it.
async function servedFiles() {
  const files = new Map([["/front.html", path.join(dist, "front.html")]]);
  for (const name of await readdir(path.join(dist, "front-assets")))
    files.set(`/front-assets/${name}`, path.join(dist, "front-assets", name));
  files.set("/symbol.svg", path.join(dist, "symbol.svg"));
  for (const name of ["Geist-Regular.woff2", "Geist-SemiBold.woff2"])
    files.set(`/fonts/${name}`, path.join(dist, "fonts", name));
  return files;
}

function serve(files) {
  const server = createServer((request, response) => {
    const pathname = new URL(request.url ?? "/", "http://localhost").pathname;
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

await mkdir(out, { recursive: true });
const { server, port } = await serve(await servedFiles());
const browser = await chromium.launch({ channel });
let failed = false;
try {
  const version = browser.version();
  for (const viewport of VIEWPORTS) {
    const context = await browser.newContext({ viewport, reducedMotion: "reduce" });
    const page = await context.newPage();
    const problems = [];
    page.on("console", (message) => {
      if (message.type() === "error" || /content security policy|refused/iu.test(message.text()))
        problems.push(message.text());
    });
    page.on("pageerror", (error) => problems.push(error.message));
    await page.goto(`http://127.0.0.1:${port}/front.html`);
    await page.waitForSelector("svg.stillmark");
    await page.evaluate(() => document.fonts.ready);
    await proveShell(page, viewport, problems);
    await context.close();
  }
  failed = records.some((one) => !one.ok);
  await writeFile(
    path.join(out, "record.json"),
    `${JSON.stringify({ commit: sha, browser: `${channel} ${version}`, records }, null, 2)}\n`,
  );
} finally {
  await browser.close();
  server.close();
}
console.log(
  `${records.length} checks, ${records.filter((one) => !one.ok).length} failed; captures in ${out}`,
);
process.exit(failed ? 1 : 0);
