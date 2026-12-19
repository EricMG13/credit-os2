// Opens the built library from file:// in a headless Chromium browser and checks the page.
// Usage: node scripts/open-from-disk.mjs [distDir]
// Exit 0: every page check passed. 1: a check failed. 77: no browser found and CI is unset.
import { spawnSync } from "node:child_process";
import {
  cpSync,
  existsSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { chromium } from "playwright";
import { readConnectedAsset } from "./connected-static.mjs";
import { assetProblems, fontProblems, referencedAssets } from "./assets.mjs";
import { classProblems, focusOutlineProblems, NOT_CLASSES } from "./classes.mjs";
import { checkKitInChrome } from "./kit-chrome.mjs";
import { checkRoutes, defaultAddressProblems, libraryDeclaresHome } from "./route-visits.mjs";

const connectedOnly = process.argv.includes("--connected-only");
const distArg = process.argv.slice(2).find((arg) => !arg.startsWith("--"));
const distDir = path.resolve(distArg ?? "dist");
// A hung browser must fail the run, not hold the CI job until the runner limit.
const browserTimeoutMs = Number(process.env["CREDIT_OS_BROWSER_TIMEOUT_MS"] ?? 60000);

function windowsCandidates() {
  const roots = [process.env["ProgramFiles"], process.env["ProgramFiles(x86)"]].filter(Boolean);
  return roots.flatMap((root) => [
    path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"),
    path.join(root, "Google", "Chrome", "Application", "chrome.exe"),
  ]);
}

function onPath(name) {
  const finder = process.platform === "win32" ? "where" : "which";
  const found = spawnSync(finder, [name], { encoding: "utf8" });
  if (found.status !== 0) return undefined;
  return found.stdout.split(/\r?\n/).find((line) => line.trim() !== "");
}

function findBrowser() {
  const fromEnv = process.env["CHROME_PATH"];
  if (fromEnv) return existsSync(fromEnv) ? fromEnv : undefined;
  const fixed = [
    ...windowsCandidates(),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
  ].find((candidate) => existsSync(candidate));
  if (fixed) return fixed;
  for (const name of ["google-chrome", "chromium", "microsoft-edge"]) {
    const found = onPath(name);
    if (found) return found;
  }
  return undefined;
}

function dumpPage(browser, folder, hash = "") {
  const profile = mkdtempSync(path.join(tmpdir(), "credit-os-profile-"));
  const url = pathToFileURL(path.join(folder, "index.html")).href + hash;
  const args = [
    "--headless=new",
    "--dump-dom",
    "--virtual-time-budget=5000",
    "--enable-logging=stderr",
    `--user-data-dir=${profile}`,
    "--disable-gpu",
    ...(process.env["CI"] ? ["--no-sandbox"] : []),
    url,
  ];
  const run = spawnSync(browser, args, {
    encoding: "utf8",
    maxBuffer: 64 * 1024 * 1024,
    timeout: browserTimeoutMs,
    killSignal: "SIGKILL",
  });
  // Windows can hold profile files briefly after the browser exits, so removal retries.
  rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  if (run.error?.code === "ETIMEDOUT") {
    throw new Error(`the browser did not finish within ${browserTimeoutMs} ms and was killed`);
  }
  if (run.error) throw run.error;
  return { dom: run.stdout, log: run.stderr };
}

// Chrome logs page console output and security violations to stderr. A violation is reported
// as "... violates the following Content Security Policy directive ..."; an uncaught page
// error is logged as "Uncaught ...". Other stderr lines (GPU, updater, dbus) are ignored.
// A stylesheet or script that Chrome refuses from file:// (for example a leftover crossorigin
// attribute) is logged as "Access to CSS stylesheet at ... has been blocked by CORS policy".
function problems(log) {
  return ["Content Security Policy", "Uncaught", "blocked by CORS policy"].filter((needle) =>
    log.includes(needle),
  );
}

function checkAssets(folder) {
  const problems = assetProblems(folder);
  const ok = problems.length === 0;
  console.log(
    `${ok ? "PASS" : "FAIL"} referenced assets are sound: ${referencedAssets(folder).assets.length} found`,
  );
  for (const problem of problems) console.log(`  ${problem}`);
  return ok;
}

function checkStyleUrls(folder) {
  const problems = fontProblems(folder);
  const ok = problems.length === 0;
  console.log(`${ok ? "PASS" : "FAIL"} every url() in the stylesheet is relative and exists`);
  for (const problem of problems) console.log(`  ${problem}`);
  return ok;
}

// A class with no rule in the built stylesheet draws nothing, because the default palette is off.
function checkClasses(folder) {
  const css = referencedAssets(folder)
    .assets.filter(({ kind, ref }) => kind === "stylesheet" && ref !== undefined)
    .map(({ ref }) => readFileSync(path.join(folder, ...ref.split("/")), "utf8"))
    .join("\n");
  const srcDir = path.resolve(import.meta.dirname, "..", "src");
  // The standalone snapshot and the signed-out front page are each checked against their own
  // stylesheet and nothing else; no other page loads either.
  const snapshotCss = readFileSync(path.join(folder, "snapshot-assets", "snapshot.css"), "utf8");
  const frontDir = path.join(folder, "front-assets");
  const frontCss = readdirSync(frontDir)
    .filter((name) => name.endsWith(".css"))
    .map((name) => readFileSync(path.join(frontDir, name), "utf8"))
    .join("\n");
  const own = [`snapshot${path.sep}`, `front${path.sep}`];
  const problems = [
    ...classProblems(srcDir, css, NOT_CLASSES).filter(
      (problem) => !own.some((prefix) => problem.startsWith(prefix)),
    ),
    ...classProblems(path.join(srcDir, "snapshot"), snapshotCss, NOT_CLASSES),
    ...classProblems(path.join(srcDir, "front"), frontCss, NOT_CLASSES),
    ...focusOutlineProblems(srcDir),
  ];
  const ok = problems.length === 0;
  console.log(`${ok ? "PASS" : "FAIL"} every colour, shadow, radius and size class has a rule`);
  for (const problem of problems) console.log(`  ${problem}`);
  return ok;
}

function check(label, browser, folder, expected, hash = "", forbidden = []) {
  const { dom, log } = dumpPage(browser, folder, hash);
  const found = problems(log);
  const present = forbidden.filter((text) => dom.includes(text));
  const ok = dom.includes(expected) && found.length === 0 && present.length === 0;
  console.log(`${ok ? "PASS" : "FAIL"} ${label}: expects "${expected}"`);
  if (!ok) {
    if (!dom.includes(expected)) console.log(`  the page text did not contain it`);
    for (const needle of found) console.log(`  stderr contains "${needle}"`);
    for (const text of present) console.log(`  the live DOM contains "${text}"`);
    console.log(`  stderr:\n${log}\n  dom:\n${dom}`);
  }
  return ok;
}

// While the library declares no home, its default address draws the placeholder library and the
// check expects the placeholder's text. Once it declares one, that address draws the home page, so
// the check expects a real page: one main, one h1 and none of the failure texts.
function checkDefaultAddress(label, browser, folder, expected) {
  if (!libraryDeclaresHome()) return check(label, browser, folder, expected);
  const { dom, log } = dumpPage(browser, folder);
  const found = problems(log);
  const present = defaultAddressProblems(dom);
  const ok = found.length === 0 && present.length === 0;
  console.log(`${ok ? "PASS" : "FAIL"} ${label}: the library home page at the default address`);
  if (!ok) {
    for (const needle of found) console.log(`  stderr contains "${needle}"`);
    for (const problem of present) console.log(`  ${problem}`);
    console.log(`  stderr:\n${log}\n  dom:\n${dom}`);
  }
  return ok;
}

function connectedNewsSnapshot() {
  const sha = "a".repeat(64);
  const b = (line, value) => ({ type: "text", line, end: line, text: value });
  const sec = (heading, level, line, blocks = []) => ({ heading, level, line, blocks });
  return {
    catalogue: {
      real: [
        {
          id: "northbridge-energy",
          name: "Northbridge Energy",
          issuer: "Northbridge Energy",
          title: "",
          date: "",
          period: "3Q26",
          sector: "Energy",
          metrics: {},
          ratings: [],
        },
      ],
    },
    workspace: {
      runs: {
        nbRunKey: {
          folder: "nb-news",
          issuer: "Northbridge Energy",
          issuerKey: "northbridge-energy",
          asOf: "2026-10-15",
          period: "3Q26",
          pathway: "full",
          modules: { "CP-NEWS": { outputs: ["nb-news/cpnews"], default: "nb-news/cpnews" } },
          record: { steps: [{ module: "CP-NEWS" }] },
          publicationVerified: true,
          lead: {
            module: "CP-NEWS",
            output: "nb-news/cpnews",
            sha256: sha,
            line: 4,
            text: "Liquidity strengthened after senior notes pricing.",
          },
          evidence: {
            sources: [
              {
                name: "Northbridge Energy prices senior secured notes",
                documentDate: "2026-10-10",
                type: "news",
                readBy: ["CP-NEWS"],
                sha256: null,
              },
            ],
            unused: [],
            unrecorded: [],
            noSourcesModules: [],
            handoffs: [],
            downloads: [],
            zip: null,
            record: { hashes: [], instructions: [], calls: [], cap: null },
            newsPack: {
              windowLabel: "Trailing 3M",
              windowFrom: "2026-07-15",
              windowTo: "2026-10-15",
              asOf: "2026-10-15",
              lookbackPreset: "3M",
              links: {
                "news_pack:np-001": {
                  citationId: "news_pack:np-001",
                  title: "Northbridge Energy prices senior secured notes",
                  sourceName: "Bloomberg News",
                  publishedAt: "2026-10-10",
                  displayOnlyUrl: "https://www.bloomberg.com/news/articles/nb-001",
                  badge: "Vendor login",
                  fetchEligible: false,
                },
              },
            },
          },
        },
      },
      outputs: {
        "nb-news/cpnews": {
          id: "nb-news/cpnews",
          run: "nbRunKey",
          module: "CP-NEWS",
          sha256: sha,
          label: "CP-NEWS",
          href: "",
        },
      },
      handoffs: {
        [sha]: [
          sec("Sources", 2, 1, [
            {
              type: "table",
              line: 2,
              headers: ["ID", "Source"],
              rows: [
                {
                  line: 3,
                  cells: [
                    "news_pack:np-001",
                    "Bloomberg News — Senior secured notes pricing (2026-10-10)",
                  ],
                },
              ],
            },
          ]),
          sec("Findings", 2, 5),
          sec("Bottom line", 3, 7, [
            b(
              8,
              "Liquidity strengthened after senior notes pricing.\nBasis: Bloomberg [news_pack:np-001].",
            ),
          ]),
          sec("Key findings", 3, 11, [
            b(12, "1. Senior notes extend near-term maturities to 2031."),
          ]),
          sec("Contrary evidence and what would change the view", 3, 14, [
            b(15, "Commodity price weakness would compress interest cover."),
          ]),
          sec("Credit event timeline", 3, 17, [
            {
              type: "table",
              line: 18,
              headers: ["Date", "Pillar", "Event", "Direction", "Corroboration", "Source", "Notes"],
              rows: [
                {
                  line: 19,
                  cells: [
                    "2026-10-10",
                    "Financing",
                    "Priced senior secured notes",
                    "Positive",
                    "Official release",
                    "news_pack:np-001",
                    "Proceeds retire term loan",
                  ],
                },
              ],
            },
          ]),
          sec("Events: Issuer news catalysts", 3, 23, [
            {
              type: "table",
              line: 24,
              headers: [
                "Event date",
                "Date precision",
                "Published",
                "Event",
                "Status",
                "Source",
                "Credit relevance",
              ],
              rows: [
                {
                  line: 25,
                  cells: [
                    "2026-12-01",
                    "day",
                    "2026-10-10",
                    "Quarterly leverage covenant test",
                    "Scheduled",
                    "news_pack:np-001",
                    "Wall",
                  ],
                },
              ],
            },
          ]),
          sec("Source coverage and gaps", 3, 29, [
            b(30, "Covered window: 2026-07-15 to 2026-10-15 (as of 2026-10-15)."),
          ]),
          sec("Limitations", 3, 32, [b(33, "Vendor article bodies require vendor login.")]),
        ],
      },
      models: [],
    },
    chips: {},
  };
}

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
  ".json": "application/json; charset=utf-8",
};

// The connected proof serves an in-memory HTML copy over HTTP. The shipped file:// policy stays
// at connect-src 'none' and is exercised by the offline checks.
async function checkConnectedNewsAndEvidence({ browser, folder }) {
  const { body: html } = readConnectedAsset(folder, "/connected.html");
  if (!html) {
    console.log("FAIL connected bundle present: missing connected.html");
    return false;
  }
  const connectedHtml = html
    .toString("utf8")
    .replace("connect-src 'none'", "connect-src 'self'")
    .replaceAll('src="./', 'src="/')
    .replaceAll('href="./', 'href="/');
  const snapshotJson = JSON.stringify(connectedNewsSnapshot());
  const server = createServer((req, res) => {
    let url;
    try {
      url = new URL(req.url ?? "/", "http://127.0.0.1");
    } catch (error) {
      if (!(error instanceof TypeError)) console.error("Invalid connected request", error);
      res.writeHead(400).end();
      return;
    }
    if (url.pathname === "/connected/snapshot" && url.searchParams.get("run") === "nb-news") {
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      res.end(snapshotJson);
      return;
    }
    if (url.pathname.startsWith("/connected/") || url.pathname.startsWith("/api/")) {
      res.writeHead(404, { "Content-Type": "application/json; charset=utf-8" });
      res.end('{"error":"not found"}');
      return;
    }
    if (url.pathname === "/report/nb-news") {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(connectedHtml);
      return;
    }
    const { status, body, extension } = readConnectedAsset(folder, url.pathname);
    res.writeHead(status, { "Content-Type": MIME_TYPES[extension] ?? "application/octet-stream" });
    res.end(body);
  });
  let chrome;
  try {
    await new Promise((resolve, reject) => {
      server.once("error", reject);
      server.listen(0, "127.0.0.1", resolve);
    });
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("No assigned HTTP port");
    const origin = `http://127.0.0.1:${address.port}`;
    for (const [request, expected] of [
      ["/%", 400],
      ["/assets/", 404],
    ]) {
      const response = await fetch(origin + request);
      await response.text();
      if (response.status !== expected) throw new Error(`${request}: expected HTTP ${expected}`);
    }
    chrome = await chromium.launch({ executablePath: browser, timeout: browserTimeoutMs });
    const page = await chrome.newPage();
    page.setDefaultTimeout(Math.min(browserTimeoutMs, 10_000));
    const issues = [];
    page.on("pageerror", (error) => issues.push(error.message));
    page.on("console", (message) => issues.push(...problems(message.text())));
    const base = `${origin}/report/nb-news`;
    await page.goto(`${base}#news`);
    await page.getByRole("heading", { name: "Issuer news", level: 2 }).waitFor();
    for (const expected of ["Trailing 3M", "Priced senior secured notes"]) {
      await page.getByText(expected, { exact: true }).first().waitFor();
    }
    await page.getByRole("grid", { name: "Credit event timeline" }).waitFor();
    const newsHtml = await page.content();
    for (const forbidden of ["CP-NEWS", "news_pack:np-001", "https://www.bloomberg.com"]) {
      if (newsHtml.includes(forbidden)) issues.push(`News displays "${forbidden}"`);
    }
    await page.getByRole("button", { name: "Show sources for the news bottom line" }).click();
    const drawer = page.getByRole("dialog");
    await checkVendorAnchor(drawer, "Trace", issues);
    await page.goto(`${base}#evidence/sources`);
    await checkVendorAnchor(page.locator('[data-report-tab="evidence"]'), "Evidence", issues);
    for (const issue of issues) console.log(`  ${issue}`);
    console.log(`${issues.length === 0 ? "PASS" : "FAIL"} connected HTTP News, Trace and Evidence`);
    return issues.length === 0;
  } catch (error) {
    console.log(
      `FAIL connected News & Evidence check threw: ${error instanceof Error ? error.message : String(error)}`,
    );
    return false;
  } finally {
    await chrome?.close();
    if (server.listening) await new Promise((resolve) => server.close(resolve));
  }
}

async function checkVendorAnchor(scope, label, issues) {
  const anchor = scope.locator('a[href="https://www.bloomberg.com/news/articles/nb-001"]').first();
  await anchor.waitFor();
  const hasBadge = await anchor
    .locator("..")
    .getByText("Vendor login", { exact: true })
    .first()
    .isVisible();
  if (!hasBadge) issues.push(`${label} Vendor login badge is missing beside its anchor`);
  if (
    (await anchor.getAttribute("target")) !== "_blank" ||
    (await anchor.getAttribute("rel")) !== "noopener noreferrer"
  ) {
    issues.push(`${label} Vendor login anchor lacks target="_blank" or rel="noopener noreferrer"`);
  }
}

// Positive control for the violation detector. A copy of the built page gets an inline <style>
// element, which the policy forbids, so the browser must log a violation. If it does not, the
// browser's log never reaches this script and a green run on the real page proves nothing.
function canary(browser, folder, scratch) {
  const copy = path.join(scratch, "canary");
  cpSync(folder, copy, { recursive: true });
  const page = path.join(copy, "index.html");
  const html = readFileSync(page, "utf8");
  const marked = html.replace("</head>", "<style>body{color:red}</style></head>");
  if (marked === html) throw new Error("the canary could not be added: no </head> in index.html");
  writeFileSync(page, marked);
  const { log } = dumpPage(browser, copy);
  const ok = problems(log).includes("Content Security Policy");
  console.log(`${ok ? "PASS" : "FAIL"} violation canary: an inline <style> must be reported`);
  if (!ok) {
    console.log(
      "  the browser did not report the deliberate violation, so its logging cannot be trusted",
    );
    console.log(`  stderr:\n${log}`);
  }
  return ok;
}

const browser = findBrowser();
if (!browser) {
  const reason = "no supported browser found (set CHROME_PATH, or install Chrome or Edge)";
  if (process.env["CI"]) {
    console.error(`FAIL ${reason}`);
    process.exit(1);
  }
  console.log(`SKIP ${reason}`);
  process.exit(77);
}
console.log(`browser: ${browser}`);

const work = mkdtempSync(path.join(tmpdir(), "credit-os-file-"));
const folder = path.join(work, "credit os é");
let allOk = false;
try {
  cpSync(distDir, folder, { recursive: true });
  const dataFile = path.join(folder, "data.js");
  const original = readFileSync(dataFile, "utf8");
  const results = [checkAssets(folder), checkStyleUrls(folder), checkClasses(folder)];
  results.push(await checkConnectedNewsAndEvidence({ browser, folder: distDir }));
  if (!connectedOnly) {
    results.push(checkDefaultAddress("data.js present", browser, folder, "No runs yet"));
    // The dump is the live DOM: a style element injected by a library would appear in it.
    results.push(
      check("component kit, no injected style", browser, folder, "Component kit", "#/kit", [
        "<style",
      ]),
    );
    rmSync(dataFile);
    results.push(check("data.js deleted", browser, folder, "Library data is missing"));
    writeFileSync(dataFile, original.replace("credit-os-data/1", "credit-os-data/2"));
    results.push(
      check(
        "schema credit-os-data/2",
        browser,
        folder,
        "This library was written by a newer version",
      ),
    );
    const populated = original.replace(
      /issuers:\s*\[\s*\]/,
      'issuers: [{ id: "tdg", name: "TransDigm" }]',
    );
    if (populated === original) throw new Error("data.js has no empty issuers list to fill");
    writeFileSync(dataFile, populated);
    results.push(checkDefaultAddress("data.js with one issuer", browser, folder, "TransDigm"));
    writeFileSync(dataFile, original);
    results.push(await checkKitInChrome({ browser, folder }));
    results.push(checkRoutes({ browser, folder, work, dumpPage, problems }));
  }
  results.push(canary(browser, folder, work));
  allOk = results.every(Boolean);
} finally {
  rmSync(work, { recursive: true, force: true });
}
process.exit(allOk ? 0 : 1);
