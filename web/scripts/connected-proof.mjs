import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { spawn } from "node:child_process";
import { cp, mkdir, mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { arch, release } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { after, test as nodeTest } from "node:test";
import { pathToFileURL } from "node:url";
import { chromium } from "playwright";
import { checkSignalS16a } from "./motion-proof-s16a.mjs";
import { checkMotionS16b } from "./motion-proof-s16b.mjs";
import { animationCounts, installProbe, motionState } from "./motion-probe.mjs";
import { checkMotionS1 } from "./motion-proof-s1.mjs";
import { checkMotionS12a } from "./motion-proof-s12a.mjs";
import { checkIqSlice0 } from "./iq-proof-s0.mjs";
import { startIqService } from "./iq-proof-harness.mjs";
import { checkMotionS15 } from "./motion-proof-s15.mjs";
import { checkMotionS14 } from "./motion-proof-s14.mjs";
import { checkMotionS2 } from "./motion-proof-s2.mjs";
import { checkMotionS7a } from "./motion-proof-s7a.mjs";
import { checkS3aMotion } from "./motion-proof-s3a.mjs";
import { checkMotionS6 } from "./motion-proof-s6.mjs";
import { checkDesignGrillS6a } from "./design-grill-proof-s6a.mjs";
import { checkDesignGrillS1 } from "./design-grill-proof-s1.mjs";
import { checkDesignGrillS5 } from "./design-grill-proof-s5.mjs";
import { checkMotionS9a } from "./motion-proof-s9a.mjs";
import { checkMotionS3b } from "./motion-proof-s3b.mjs";
import { checkMotionS5a } from "./motion-proof-s5a.mjs";
import { checkMotionS4 } from "./motion-proof-s4.mjs";
import { checkDesignGrillS6b } from "./design-grill-proof-s6b.mjs";
import { checkMotionS5b } from "./motion-proof-s5b.mjs";
import { checkMotionS7b } from "./motion-proof-s7b.mjs";
import { checkNoReview, checkS7Review } from "./proof-s7-review.mjs";
import { checkCall, writeRecord, writeVariant as writeS8aVariant } from "./qa-proof-s8a.mjs";
import { checkMotionS13 } from "./motion-proof-s13.mjs";
import { checkDesignGrillS2 } from "./design-grill-proof-s2.mjs";
import { checkQaS8b, writeS8bVariant } from "./qa-proof-s8b.mjs";
import { checkQaS8c } from "./qa-proof-s8c.mjs";
import {
  checkDesignGrillCustomPicker,
  checkDesignGrillS3a1a,
} from "./design-grill-proof-s3a1a.mjs";
import { checkDesignGrillS3b } from "./design-grill-proof-s3b.mjs";
import { checkDesignGrillS4, checkLibraryNames } from "./design-grill-proof-s4.mjs";
import { checkDesignGrillS3a1b } from "./design-grill-proof-s3a1b.mjs";
import { checkDesignGrillS3a2 } from "./design-grill-proof-s3a2.mjs";
import {
  PARALLEL_RUN_ID,
  removeParallelRun,
  writeParallelOutcome,
  writeParallelRun,
} from "./parallel-run-fixture.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";
import { proofBrowsers } from "./proof-browsers.mjs";
import { parseProofShard } from "./proof-shard.mjs";
import {
  assertManifestMatches,
  builtBundleHashes,
  proofBase,
  requireCleanGitSource,
  sourceProvenance,
  verifyServedBundle,
} from "./source-provenance.mjs";

// CREDIT_OS_PROOF_SHARD="i/n" runs every n-th test (round-robin by registration order). Each test
// starts its own service and browser, so the tests share no state; unset runs all of them.
const [shardIndex, shardCount] = parseProofShard();
let registeredTests = 0;
const test = (...args) =>
  registeredTests++ % shardCount === shardIndex - 1 ? nodeTest(...args) : undefined;

// PRODUCT.md supports desktops at 1024px and wider. Keep narrow checks available for diagnostics.
const desktopOnly = !process.argv.includes("--include-mobile");
const project = path.resolve(import.meta.dirname, "../..");
const runAsScript = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
const selectedBrowsers = runAsScript ? proofBrowsers() : [];
const builtSource = await sourceProvenance(project);
const sourceCommit = await readFile(path.join(project, "SOURCE-COMMIT.txt"), "utf8").then(
  (text) => text.trim(),
  (error) => {
    if (error.code !== "ENOENT") throw error;
    return builtSource.git_commit;
  },
);
const zipSha256 = process.env.CREDIT_OS_PROOF_ZIP_SHA256?.toLowerCase() ?? null;
if (sourceCommit !== null && !/^[0-9a-f]{40}$/u.test(sourceCommit)) {
  throw new Error("Invalid source commit in SOURCE-COMMIT.txt");
}
if (zipSha256 !== null && (!sourceCommit || !/^[0-9a-f]{64}$/u.test(zipSha256))) {
  throw new Error("ZIP proof requires the extracted source commit and a valid archive SHA-256");
}
const provenance = {
  source_commit: sourceCommit,
  source_git_available: builtSource.git_available,
  source_git_commit: builtSource.git_commit,
  source_git_tree: builtSource.git_tree,
  source_git_clean: builtSource.git_clean,
  source_tree_sha256: builtSource.source_sha256,
  source_file_count: builtSource.source_file_count,
  source_bytes: builtSource.source_bytes,
  zip_sha256: zipSha256,
  platform: process.platform,
  os_release: release(),
  architecture: arch(),
};
const requireCleanSource =
  process.env.CREDIT_OS_REQUIRE_CLEAN_SOURCE === "1" || process.env.CI === "true";
requireCleanGitSource(builtSource, runAsScript && requireCleanSource);
// The proof's base is named only by its caller (proofBase); computed once, before any browser.
const base = runAsScript ? proofBase(project, builtSource) : null;

let retainedBuildManifest = null;

if (runAsScript) {
  const manifestBytes = await readFile(
    path.join(project, "proof-artifacts", "connected-build-manifest.json"),
  );
  retainedBuildManifest = JSON.parse(manifestBytes.toString("utf8"));
  const servedBuildManifest = JSON.parse(
    await readFile(
      path.join(project, "web", "dist", "connected-assets", "source-provenance.json"),
      "utf8",
    ),
  );
  assertManifestMatches(servedBuildManifest, retainedBuildManifest);
  assert.equal(retainedBuildManifest.source_sha256, provenance.source_tree_sha256);
  assert.equal(retainedBuildManifest.git_commit, provenance.source_git_commit);
  assert.equal(retainedBuildManifest.git_tree, provenance.source_git_tree);
  assert.equal(retainedBuildManifest.git_clean, provenance.source_git_clean);
  const localBundleHashes = await builtBundleHashes(
    path.join(project, "web", "dist", "connected-assets"),
  );
  assertManifestMatches(localBundleHashes, retainedBuildManifest.built_bundles);
  provenance.build_manifest_sha256 = createHash("sha256").update(manifestBytes).digest("hex");
}
const proofRoot = path.join(project, "proof-artifacts");
if (runAsScript) await mkdir(proofRoot, { recursive: true });
const artifacts = runAsScript ? await mkdtemp(path.join(proofRoot, "run-")) : null;
if (runAsScript) console.log(`Browser proof artifacts: ${artifacts}`);
const python = path.join(
  project,
  ".venv",
  ...(process.platform === "win32" ? ["Scripts", "python.exe"] : ["bin", "python"]),
);
const browserProofs = [];
const s1Proofs = [];

if (runAsScript)
  after(async () => {
    const expected = selectedBrowsers.length;
    if (browserProofs.length === expected && s1Proofs.length === expected) {
      await writeFile(
        path.join(artifacts, "proof.json"),
        JSON.stringify(
          { ...provenance, browser_proofs: browserProofs, s1_proofs: s1Proofs },
          null,
          2,
        ) + "\n",
      );
    }
  });

async function startService(workspace, extraEnv = {}) {
  const child = spawn(python, ["-m", "proof.serve", "--root", workspace, "--port", "0"], {
    cwd: project,
    env: { ...process.env, ...extraEnv, PYTHONPATH: path.join(project, "src") },
    stdio: ["ignore", "pipe", "pipe"],
  });
  const lines = createInterface({ input: child.stdout });
  let stderr = "";
  child.stderr.setEncoding("utf8");
  child.stderr.on("data", (text) => {
    stderr = (stderr + text).slice(-24000);
  });
  const closed = new Promise((resolve) => child.once("close", resolve));
  const origin = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Synthetic service did not start")), 15000);
    child.once("error", reject);
    child.once("close", (code) => reject(new Error(`Synthetic service exited (${code})`)));
    lines.on("line", (line) => {
      const endpoint = line.match(/http:\/\/127\.0\.0\.1:\d+\//u)?.[0];
      if (endpoint !== undefined) resolve(endpoint);
    });
    closed.then(() => clearTimeout(timer));
    lines.once("close", () => clearTimeout(timer));
  });

  async function stop() {
    lines.close();
    if (child.exitCode === null && child.signalCode === null) child.kill();
    await closed;
  }

  try {
    const endpoint = await origin;
    return { endpoint, stderr: () => stderr, stop };
  } catch (error) {
    await stop();
    throw new Error(`${String(error)}\n${stderr}`, { cause: error });
  }
}

function response(page, pathPattern, method) {
  return page.waitForResponse(
    (result) =>
      pathPattern.test(new URL(result.url()).pathname) && result.request().method() === method,
  );
}

const digest = (value) => createHash("sha256").update(value).digest("hex");

async function checkRunDocuments(page, channel, paidPreview) {
  // C1-002/T05 adds an empty-library action beside the existing header action.
  await page.locator("main footer").getByRole("link", { name: "Start run", exact: true }).click();
  const stepper = page.getByRole("list", { name: "Steps in this run" });
  await checkDesktopIntake(page, stepper);
  await stepper.getByText(paidPreview ? "Paid run" : "No-cost test", { exact: true }).waitFor();
  const readiness = page.getByRole("complementary", { name: "Readiness", exact: true });
  await readiness.getByText("Before Submit", { exact: true }).waitFor();
  assert.doesNotMatch(await readiness.innerText(), /USD|Spending cap|Unavailable/i);
  if (!paidPreview)
    await page.screenshot({ path: path.join(artifacts, `${channel}-run-documents.png`) });
  if (!desktopOnly) await checkMobileDocuments(page, channel, paidPreview);
}

async function checkDesktopIntake(page, stepper) {
  const current = stepper.locator('[aria-current="step"]');
  const readiness = page.getByRole("complementary", { name: "Readiness", exact: true });
  const dropZone = page.locator("[data-dropzone]");
  await dropZone.waitFor();
  await checkRunBundle(page);
  const [drop, side] = await Promise.all([dropZone.boundingBox(), readiness.boundingBox()]);
  assert.ok(drop, "Document drop zone has a box");
  assert.ok(side, "Readiness has a box");
  assert.ok(side.x >= drop.x + drop.width, "Readiness sits beside the form");
  assert.equal(await stepper.getByRole("listitem").count(), 4);
  assert.match(await current.innerText(), /Documents/u);
}

async function checkRunBundle(page) {
  const scripts = await page.evaluate(() =>
    performance
      .getEntriesByType("resource")
      .map((entry) => new URL(entry.name))
      .filter((url) => url.origin === location.origin && url.pathname.endsWith(".js"))
      .map((url) => url.pathname),
  );
  assert.ok(scripts.some((name) => name.includes("/StartRun-")));
  assert.ok(
    scripts.every(
      (name) => name.startsWith("/connected-assets/") || name === "/assets/theme-init.js",
    ),
  );
  assert.ok(scripts.includes("/assets/theme-init.js"), "the before-paint theme script loads");
  assert.ok(!scripts.some((name) => /\/(ReportLibrary|LibraryIndex|RunProgress)-/u.test(name)));
}

async function checkMobileDocuments(page, channel, paidPreview) {
  const desktop = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(() => {
    const drop = document.querySelector("[data-dropzone]");
    const form = drop?.closest("form");
    if (!drop || !form) return false;
    return (
      document.documentElement.scrollWidth === 390 &&
      drop.getBoundingClientRect().right <= form.getBoundingClientRect().right
    );
  });
  if (!paidPreview)
    await page.screenshot({
      path: path.join(artifacts, `${channel}-run-mobile.png`),
      fullPage: true,
    });
  await page.setViewportSize(desktop);
}

// E-ST-01: a synthetic run offers no standing-portfolio fetch. Opening Optional portfolios shows the
// plain note and a disabled Fetch on each fund, and no stored failure or alert.
async function checkStandingNoFetch(page) {
  // The answer key is src/deploy_workflow/reference_portfolios.py: the two funds have a holdings
  // address; the CLO portfolio has none, so it has no fetch button.
  const fetchable = ["High-yield bond fund (JNK)", "Loan index fund (LVLN)"];
  const portfolios = page.getByRole("button", { name: /^Optional portfolios\b/u });
  await portfolios.focus();
  await portfolios.press("Enter");
  const panel = page.getByRole("region", { name: "Standing portfolios", exact: true });
  const fetchers = panel.getByRole("button", { name: /^Fetch latest holdings: /u });
  // Wait on a named fund's button, not on whichever comes first.
  await panel
    .getByRole("button", { name: `Fetch latest holdings: ${fetchable[0]}`, exact: true })
    .waitFor();
  const labels = await Promise.all(
    (await fetchers.all()).map((one) => one.getAttribute("aria-label")),
  );
  assert.deepEqual(
    labels.toSorted(),
    fetchable.map((name) => `Fetch latest holdings: ${name}`),
  );
  for (const name of fetchable) {
    const row = panel.getByRole("listitem").filter({ hasText: name });
    await row.getByText("A no-cost test fetches no holdings.", { exact: true }).waitFor();
    assert.equal(
      await row
        .getByRole("button", { name: `Fetch latest holdings: ${name}`, exact: true })
        .isDisabled(),
      true,
    );
  }
  assert.equal(await panel.getByText(/The last fetch failed/u).count(), 0);
  assert.equal(await panel.getByRole("alert").count(), 0);
  const clo = panel.getByRole("listitem").filter({ hasText: "CLO portfolio" });
  await clo.waitFor();
  assert.equal(await clo.getByRole("button", { name: /^Fetch latest holdings/u }).count(), 0);
  await portfolios.press("Space");
  await panel.waitFor({ state: "hidden" });
}

async function uploadRunDocuments(page) {
  await page.getByLabel("Issuer name", { exact: true }).fill("Northbridge Synthetic Group");
  await page.getByLabel("As-of date", { exact: true }).fill("2025-03-31");
  const analyst = page.getByLabel("Your name", { exact: true });
  await analyst.pressSequentially("Ana L");
  assert.equal(await analyst.inputValue(), "Ana L");
  const files = [
    ["northbridge-filing.txt", "text/plain"],
    [
      "northbridge-portfolio.xlsx",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ],
    ["northbridge-credit-agreement.txt", "text/plain"],
  ];
  const uploaded = files.map(([name]) =>
    page.waitForResponse(
      async (result) =>
        /\/api\/submissions\/[^/]+\/files$/u.test(new URL(result.url()).pathname) &&
        result.request().method() === "POST" &&
        (await result.json()).name === name,
    ),
  );
  await page.getByLabel("Documents", { exact: true }).setInputFiles(
    await Promise.all(
      files.map(async ([name, mimeType]) => ({
        name,
        mimeType,
        buffer: await readFile(path.join(project, "proof", name)),
      })),
    ),
  );
  const [, ...uploads] = await Promise.all([
    page.getByRole("button", { name: "Inspect documents", exact: true }).click(),
    ...uploaded,
  ]);
  for (const upload of uploads) assert.equal(upload.status(), 200);
  await page.waitForFunction(
    () => document.activeElement?.textContent?.trim() === "Inspect documents",
  );
}

// A stepper "Go back to" button, pressed with the keyboard, lands focus on that step's heading.
async function goBackWithKeyboard(page) {
  await page.getByRole("button", { name: "Go back to Documents", exact: true }).focus();
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () =>
      document.activeElement?.matches("h2") &&
      document.activeElement.textContent.trim() === "Documents",
  );
}

// 0bda8bca moved the entered ratings from the Company band to chips in the header's run facts;
// 76ae3468 changed the outlook colour from text-error-text to text-warning-text, and d0ab4e20
// (IdentityBand RatingChip) made the chip neutral, so no signal colour is asserted.
async function checkCompanyBand(report, channel) {
  const facts = report.getByRole("list", { name: "Run facts", exact: true });
  const chip = facts.getByRole("listitem").filter({ hasText: /^Moody's B1 · Negative$/u });
  await chip.waitFor();
  assert.equal(await chip.getAttribute("title"), "Entered at run start, as of 28 Feb 2025");
  await facts.getByText("Ratings entered at run start", { exact: true }).waitFor();
  await facts.screenshot({ path: path.join(artifacts, `${channel}-company-band.png`) });
}

async function checkOverviewMobile(report, page, channel) {
  const desktop = page.viewportSize();
  await page.setViewportSize({ width: 375, height: 844 });
  await report.getByRole("link", { name: "Overview", exact: true }).click();
  await page.getByRole("heading", { name: "Overview" }).waitFor();
  const fits = await page.evaluate(() => {
    const main = document.querySelector("main");
    const over = (el) => el.scrollWidth > el.clientWidth;
    return {
      cards: document.querySelectorAll("main dl > div").length,
      wide: [...document.querySelectorAll("main dl > div")].filter(over).length,
      main: main ? over(main) : true,
    };
  });
  assert.ok(fits.cards > 0, "no headline card was found on the Overview");
  assert.equal(fits.wide, 0, "a headline card overflows at 375px");
  assert.equal(fits.main, false, "the main region overflows at 375px");
  console.log(`overview mobile: ${String(fits.cards)} headline cards fit at 375px`);
  await page.screenshot({ path: path.join(artifacts, `${channel}-overview-mobile.png`) });
  await page.setViewportSize(desktop);
}

export function openContextSection(page, name) {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&");
  return page.getByRole("button", { name: new RegExp(`^${escaped}(?:\\s|$)`, "u") }).click();
}

async function approveRunInputs(page, walkthrough) {
  const current = page
    .getByRole("list", { name: "Steps in this run" })
    .locator('[aria-current="step"]');
  await walkthrough?.captureStep("documents-inspected");
  await page.getByRole("button", { name: "Continue to purpose", exact: true }).click();
  await page.getByRole("heading", { name: "Purpose", exact: true }).waitFor();
  assert.match(await current.innerText(), /Purpose/u);
  await goBackWithKeyboard(page);
  await page.getByRole("button", { name: "Continue to purpose", exact: true }).click();
  await page.getByRole("heading", { name: "Purpose", exact: true }).waitFor();
  await page.getByRole("radio", { name: "Lite credit assessment", exact: true }).waitFor();
  await page.getByRole("radio", { name: "Full credit assessment", exact: true }).waitFor();
  await page.getByRole("radio", { name: "Deep credit assessment", exact: true }).waitFor();
  await page.getByText("21 base modules", { exact: true }).waitFor();
  await page.getByRole("radio", { name: "Full credit assessment", exact: true }).waitFor();
  if (walkthrough)
    await page
      .getByRole("group", { name: "Run form level", exact: true })
      .getByRole("button", { name: "Advanced", exact: true })
      .click();
  await walkthrough?.captureStep("purpose");
  await page.getByRole("button", { name: "Continue to context", exact: true }).click();
  assert.match(await current.innerText(), /More context/u);
  // More context is an accordion of closed sections, one open at a time: open each before its fields.
  const openSection = (name) => openContextSection(page, name);
  await openSection("For the research");
  await page
    .getByLabel(/Anything the analysis should know/u)
    .fill("Check the 2028 maturities.\nInclude refinancing risk.");
  await openSection("Files with a role");
  await page
    .getByRole("combobox", { name: "Portfolio workbook", exact: true })
    .selectOption({ label: "northbridge-portfolio.xlsx" });
  await openSection("Legal documents");
  await page
    .getByRole("combobox", { name: "Legal documents", exact: true })
    .selectOption("executed");
  await page
    .getByRole("combobox", { name: "The agreement", exact: true })
    .selectOption({ label: "northbridge-credit-agreement.txt" });
  await openSection("Ratings, quotes and facilities");
  const ratings = page.getByRole("region", { name: "Ratings", exact: true });
  await ratings.getByRole("button", { name: "Add rating", exact: true }).click();
  await ratings.getByLabel("Agency", { exact: true }).selectOption("Moody's");
  await ratings.getByLabel("Scope", { exact: true }).selectOption("issuer");
  await ratings.getByLabel("Rating", { exact: true }).fill("B1");
  await ratings.getByLabel("Outlook", { exact: true }).selectOption("Negative");
  await ratings.getByLabel("As-of", { exact: true }).fill("2025-02-28");
  await walkthrough?.captureStep("context");
  await page.getByRole("button", { name: "Review run", exact: true }).click();
  const submitButton = page.getByRole("button", { name: "Submit run", exact: true });
  await submitButton.waitFor();
  assert.match(await current.innerText(), /Review and start/u);
  await acceptRunLimits(page);
  if (walkthrough) {
    await checkAdvancedEdit(page, walkthrough);
    await acceptRunLimits(page);
  }
  await walkthrough?.captureStep("review");
  return submitButton;
}

async function acceptRunLimits(page) {
  const limits = page.getByRole("region", { name: "Limits to decide" });
  for (const checkbox of await limits.getByRole("checkbox").all()) await checkbox.check();
}

async function checkRunConfirmation(page, channel, paidPreview, consent, submitButton) {
  await consent.check();
  await submitButton.click();
  const dialog = page.getByRole("dialog", {
    name: paidPreview ? "Start a paid run?" : "Start a no-cost test?",
  });
  await dialog.waitFor();
  if (paidPreview) {
    await dialog
      .getByText(
        /\b(?:can|may) (?:stop|end)\b[^.!?]*\blimit\b|\bif\b[^.!?]*\blimit\b[^.!?]*\b(?:stop|stops|end|ends)\b|\b(?:stop|stops|end|ends)\b[^.!?]*\bif\b[^.!?]*\blimit\b/iu,
      )
      .waitFor();
    await dialog.getByRole("button", { name: "Start run", exact: true }).waitFor();
    assert.doesNotMatch(await dialog.innerText(), /USD/);
    await page.screenshot({
      path: path.join(artifacts, `${channel}-paid-confirmation.png`),
      animations: "disabled",
    });
  } else {
    assert.doesNotMatch(await dialog.innerText(), /USD/);
    await page.screenshot({
      path: path.join(artifacts, `${channel}-run-confirmation.png`),
      animations: "disabled",
    });
  }
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.waitForFunction(
    () =>
      document.activeElement?.matches("button") &&
      document.activeElement.textContent.trim().startsWith("Submit"),
  );
  return dialog;
}

async function submit(page, channel, paidPreview = false, walkthrough) {
  const shownCaps = [];
  page.on("request", (request) => {
    if (/\/api\/submissions\/[^/]+\/(?:summary|submit)$/u.test(new URL(request.url()).pathname))
      shownCaps.push(request.headers()["x-shown-cap"]);
  });
  await checkRunDocuments(page, channel, paidPreview);
  // The paid-dialog page presents the synthetic service as live, so it is not the panel under test.
  if (!paidPreview) await checkStandingNoFetch(page);
  await uploadRunDocuments(page);
  const submitButton = await approveRunInputs(page, walkthrough);
  const consent = page.getByRole("checkbox", {
    name: "Approve: I have read this summary and want this run started",
    exact: true,
  });
  assert.equal(await submitButton.isEnabled(), false);
  let submitRequests = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && /\/submit$/u.test(new URL(request.url()).pathname))
      submitRequests += 1;
  });
  const dialog = await checkRunConfirmation(page, channel, paidPreview, consent, submitButton);
  assert.equal(submitRequests, 0);
  if (paidPreview) {
    assert.equal(shownCaps.length, 1);
    assert.ok(shownCaps.every((value) => value === undefined));
    return;
  }

  const submitted = response(page, /\/api\/submissions\/[^/]+\/submit$/u, "POST");
  const activity = page.waitForURL(/\/run\/\d{8}-\d{6}-\d{2}$/u);
  await submitButton.click();
  await dialog.getByRole("button", { name: "Start no-cost test", exact: true }).click();
  const accepted = await submitted;
  assert.equal(accepted.status(), 200);
  if (walkthrough)
    assert.equal(accepted.request().postDataJSON().answers.max_turns, walkthrough.maxTurns);
  await activity;
  assert.equal(submitRequests, 1);
  assert.equal(shownCaps.length, walkthrough ? 3 : 2);
  assert.ok(shownCaps.every((value) => value === undefined));
  return new URL(page.url()).pathname.split("/").at(-1);
}

async function checkPaidConfirmation(context, endpoint, channel, standingResponses) {
  const page = await context.newPage();
  recordStandingResponses(page, standingResponses);
  try {
    // Exercise the production paid dialog with the offline service and no eligible submit URL.
    await page.route(/\/api\/submissions\/[^/]+\/submit$/u, (route) => route.abort());
    await page.route(
      (url) =>
        url.origin === new URL(endpoint).origin &&
        (url.pathname === "/" || url.pathname === "/start"),
      async (route) => {
        const result = await route.fetch({ maxRedirects: 0 });
        const body = (await result.text()).replace(
          'name="credit-os-mode" content="synthetic"',
          'name="credit-os-mode" content="live"',
        );
        await route.fulfill({ response: result, body });
      },
    );
    await page.goto(endpoint);
    await submit(page, channel, true);
  } finally {
    await page.close();
  }
}

async function checkActivity(page, channel) {
  const pipeline = page.getByRole("region", { name: "Pipeline", exact: true });
  const activity = page.getByRole("region", { name: "Activity", exact: true });
  assert.equal(await pipeline.getByRole("region", { name: "Spend", exact: true }).count(), 0);
  assert.equal(
    await pipeline.getByRole("progressbar", { name: "Spend against cap", exact: true }).count(),
    0,
  );
  assert.doesNotMatch(await pipeline.innerText(), /USD/);
  const modulesMeter = pipeline.getByRole("progressbar", { name: "Modules finished", exact: true });
  await modulesMeter.waitFor();
  assert.equal(await modulesMeter.getAttribute("aria-valuetext"), "18 of 18 modules");
  await pipeline.getByText("18 of 18", { exact: false }).waitFor();
  await pipeline.getByText(/^(?:\d+ min )?\d+ s$/u).waitFor();
  // S6-037: the pipeline includes the separately delivered report.
  await activity.getByText("Report delivered.", { exact: true }).waitFor();
  const [upper, lower] = await Promise.all([pipeline.boundingBox(), activity.boundingBox()]);
  assert.ok(upper && lower && lower.y >= upper.y + upper.height, "Activity sits below Pipeline");
  await page.screenshot({ path: path.join(artifacts, `${channel}-run-activity.png`) });
}

async function checkTraceFocus(page, source, detail, inspect) {
  const trigger = await source.elementHandle();
  try {
    await source.press("Enter");
    const drawer = page.getByRole("dialog");
    await drawer.getByText(detail).first().waitFor();
    await inspect?.(drawer);
    const href = await drawer.getByRole("link", { name: "Open in Evidence" }).getAttribute("href");
    await page.keyboard.press("Escape");
    await drawer.waitFor({ state: "hidden" });
    await page.waitForFunction((element) => document.activeElement === element, trigger);
    return href;
  } finally {
    await trigger.dispose();
  }
}

async function openExactTrace(page, source) {
  await source.press("Enter");
  const open = page.getByRole("dialog").getByRole("link", { name: "Open in Evidence" });
  const href = await open.getAttribute("href");
  assert.match(href, /#evidence\/.+~[0-9a-f]{64}-\d+$/u);
  await open.click();
  await page.waitForURL(new URL(href, page.url()).href);
  return href;
}

// 0bda8bca rebuilt the Overview from tiles: the key finding's trace now sits in the Key findings tile.
async function checkOverviewTrace(report, page) {
  const source = report
    .getByRole("region", { name: "Key findings", exact: true })
    .getByRole("button", { name: "Show sources for Key findings 1", exact: true });
  await checkTraceFocus(page, source, /annual\.txt, page 2/u);
  await openExactTrace(page, source);
  await report
    .getByText("The synthetic issuer's cover is thin at 3.1x.", { exact: false })
    .first()
    .waitFor();
  await report.getByRole("link", { name: "Overview", exact: true }).click();
}

// Redo spec §5: Evidence has four tabs; handoffs, hashes, the run record and script checks are in
// Audit, closed by default.
async function openAudit(report) {
  const records = report.getByRole("button", { name: /^Audit records$/u });
  await records.waitFor();
  if ((await records.getAttribute("aria-expanded")) === "false") await records.click();
}

async function openRunRecord(report) {
  const record = report.getByRole("button", { name: /^Show the run record/u });
  await record.waitFor();
  if ((await record.getAttribute("aria-expanded")) === "false") await record.click();
}

async function checkRecord(report, page, channel) {
  const nav = report.getByRole("navigation", { name: "Evidence sections" });
  await nav.getByRole("link", { name: "Audit", exact: true }).click();
  await page.waitForURL((url) => url.hash === "#evidence/audit");
  const handoffs = report.getByRole("heading", { name: "Handoffs", exact: true });
  await report.getByRole("button", { name: /^Audit records$/u }).waitFor();
  assert.equal(await handoffs.count(), 0, "Audit is closed by default");
  // C5-028/R4: wait for the actual run record, never accept the pending service-mode fallback.
  const loaded = response(page, /\/connected\/activity\/[^/]+$/u, "GET");
  await openAudit(report);
  await handoffs.waitFor();
  const recordResponse = await loaded;
  assert.equal(recordResponse.status(), 200);
  assert.equal((await recordResponse.json()).execution, "synthetic");
  // The run record sits in its own disclosure within Audit.
  await openRunRecord(report);
  await report.getByRole("heading", { name: "Run record" }).waitFor();
  await report
    .getByRole("definition")
    .filter({ hasText: /^Synthetic test$/u })
    .waitFor();
  await report.getByText(/^(?:\d+ min )?\d+ s$/u).waitFor();
  assert.equal(await report.getByRole("progressbar").count(), 0);
  assert.equal(await report.getByText("Cap usage", { exact: true }).count(), 0);
  await report.getByRole("combobox", { name: "Module", exact: true }).selectOption("CP-1");
  await page.waitForURL((url) => url.hash === "#evidence/audit/CP-1");
  await openAudit(report);
  await openRunRecord(report);
  await report.getByRole("columnheader", { name: "Accepted (UTC)", exact: true }).waitFor();
  await report.getByRole("columnheader", { name: "Adapter status", exact: true }).waitFor();
  await report.getByRole("cell", { name: "200", exact: true }).waitFor();
  await report.getByRole("link", { name: "Download instructions", exact: true }).waitFor();
  await report.getByText("Recorded file hashes", { exact: true }).click();
  await report
    .locator("code")
    .filter({ hasText: /^[0-9a-f]{64}$/u })
    .first()
    .waitFor();
  await page.screenshot({
    path: path.join(artifacts, `${channel}-evidence-record.png`),
    fullPage: true,
  });
  const trust = nav.getByRole("link", { name: "Trust", exact: true });
  await trust.click();
  await trust.and(nav.locator('[aria-current="page"]')).waitFor();
  await report.getByRole("heading", { name: "Highest gaps", exact: true }).waitFor();
  await report.getByRole("combobox", { name: "Module", exact: true }).selectOption("");
  await page.waitForURL((url) => url.hash === "#evidence/trust");
}

// AK-20: a run that may run every module at once shows four modules running, two finished and the
// rest waiting, read from the rendered pipeline. The run's record and log are on disk and the service answers.
async function checkParallelRun(context, endpoint, workspace, channel) {
  await writeParallelRun(workspace, process.pid);
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  try {
    await page.goto(new URL(`/run/${PARALLEL_RUN_ID}`, endpoint).href);
    const pipeline = page.getByRole("list", { name: "Modules in this run", exact: true });
    await pipeline.waitFor();
    const nodes = (state) => pipeline.locator(`[data-node="${state}"]`);
    // The rows carry the module's reader name (the Lite plan's `MODULE_NAMES` in src/pages/connected/api.ts).
    const names = async (state) =>
      (
        await nodes(state).evaluateAll((rows) =>
          rows.map((row) => row.innerText.split("\n")[0].trim()),
        )
      ).sort();
    assert.deepEqual(
      await names("delivered"),
      ["Financial foundation", "Source readiness"],
      "CP-0 and CP-1 are the finished modules",
    );
    assert.deepEqual(
      await names("running"),
      ["Business & governance", "Earnings changes", "Issuer news", "Research questions"],
      "CP-1A, CP-1B, CP-DR and CP-NEWS are the running modules",
    );
    assert.equal(await nodes("running").count(), 4, "four modules running");
    assert.equal(await nodes("delivered").count(), 2, "two modules finished");
    // The five other rows (CP-1C, CP-1D, CP-2, CP-2A and the report) wait.
    assert.equal(await nodes("queued").count(), 5, "every other row waiting");
    assert.equal(await pipeline.locator("[data-node]").count(), 11);
    assert.equal(await pipeline.locator('li[aria-current="step"]').count(), 4);
    await page.screenshot({ path: path.join(artifacts, `${channel}-run-parallel.png`) });
    await checkParallelOutcomes(page, endpoint, workspace, channel, pipeline);
  } finally {
    await page.close();
    await removeParallelRun(workspace);
  }
}

async function checkParallelOutcomes(page, endpoint, workspace, channel, pipeline) {
  const hashes = await writeParallelOutcome(workspace, "hybrid");
  const activity = async () => {
    const response = page.waitForResponse(
      (reply) => new URL(reply.url()).pathname === `/connected/activity/${PARALLEL_RUN_ID}`,
    );
    await page.goto(new URL(`/run/${PARALLEL_RUN_ID}`, endpoint).href);
    const reply = await response;
    assert.equal(reply.status(), 200);
    return reply.json();
  };
  const { module_outputs: outputs } = await activity();
  assert.deepEqual(
    outputs,
    ["CP-0", "CP-1", "CP-1A", "CP-2", "CP-5"].map((module) => ({
      module,
      assessment: "readable",
      provenance: "new-response",
      response_sha256: hashes[module],
    })),
  );
  const row = (name) =>
    pipeline.locator("[data-node]").filter({ has: page.getByText(name, { exact: true }) });
  const producers = ["Source readiness", "Financial foundation", "Business & governance"];
  for (const name of [...producers, "Fundamental credit", "Evidence validation"]) {
    await row(name).getByText("Delivered", { exact: true }).waitFor({ state: "attached" });
  }
  assert.equal(await pipeline.locator("[data-node]").count(), 6);
  await page.getByText("Assessments: 5 delivered.", { exact: true }).waitFor();
  await page.screenshot({ path: path.join(artifacts, `${channel}-run-hybrid-accepted.png`) });
  await writeParallelOutcome(workspace, "hybrid", "CP-5QL2");
  assert.deepEqual((await activity()).module_outputs, [
    ...outputs.slice(0, -1),
    { module: "CP-5", assessment: null, provenance: null, response_sha256: null },
  ]);
  await page.getByText("No assessment status is recorded for Evidence validation.").waitFor();

  await writeParallelOutcome(workspace, "stopped");
  const stopped = await activity();
  assert.equal(stopped.stopped_module, "CP-1");
  const drafts = stopped.events.filter(({ kind }) => kind === "draft_rejected");
  const rejectedModules = drafts.map((event) => event.module);
  assert.deepEqual(rejectedModules, ["CP-1A", "CP-1A"]);
  const cause = row("Financial foundation");
  const bystander = row("Business & governance");
  await cause.getByText("The run stopped here.", { exact: true }).waitFor({ state: "attached" });
  await bystander.getByText("Interrupted", { exact: true }).waitFor({ state: "attached" });
  assert.equal(await bystander.getByText(/The run stopped here/u).count(), 0);
  await cause.and(page.locator(".border-error-mark.bg-error-fill")).waitFor();
  await bystander.and(page.locator('[data-node="failed"].border-warning-mark')).waitFor();
  const alert = page.getByRole("alert");
  await alert.getByText("Where it stopped: Financial foundation. The run stopped here.").waitFor();
  await page.screenshot({ path: path.join(artifacts, `${channel}-run-causal-stop.png`) });
  await writeParallelOutcome(workspace, "legacy-cutoff");
  const legacy = await activity();
  assert.equal(Object.hasOwn(legacy, "stopped_module"), false);
  assert.equal(legacy.events.length, 80);
  const starts = legacy.events.filter(({ kind }) => kind === "module_started");
  const startedModules = starts.map((event) => event.module);
  assert.deepEqual(startedModules, ["CP-1A"]);
  await alert.getByText("Where it stopped: the run record does not say.").waitFor();
  assert.equal(await pipeline.locator(".bg-error-fill").count(), 0);

  await writeParallelOutcome(workspace, "legacy-open-audit");
  const legacyWithAudit = await activity();
  assert.ok(
    legacyWithAudit.modules.some(([code, state]) => code === "CP-2" && state === "stopped"),
  );
  assert.ok(legacyWithAudit.events.every(({ module }) => module !== "CP-5QL1"));
  assert.equal(
    legacyWithAudit.stopped_module,
    null,
    "an open audit makes the older stop ambiguous",
  );
  await alert.getByText("Where it stopped: the run record does not say.").waitFor();
  await row("Fundamental credit").getByText("Interrupted", { exact: true }).waitFor();
  assert.equal(await pipeline.locator(".bg-error-fill").count(), 0);
  await page.screenshot({ path: path.join(artifacts, `${channel}-run-legacy-open-audit.png`) });
}

async function checkChangesTrace(context, endpoint, id) {
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  try {
    // A separate fixture exercises paired-run links. The upload proof above uses the real publication.
    const response = await page.request.get(new URL("/connected/snapshot", endpoint).href, {
      maxRedirects: 0,
    });
    const snapshot = await response.json();
    const [key, current] = Object.entries(snapshot.workspace.runs).find(
      ([, run]) => run.folder === id,
    );
    const prior = {
      ...current,
      asOf: "2024-12-31",
      folder: "comparison-fixture",
      modules: { "CP-1": { outputs: ["earlier-schedule"], default: "earlier-schedule" } },
      changes: null,
    };
    snapshot.workspace.runs["comparison-fixture"] = prior;
    snapshot.workspace.outputs["earlier-schedule"] = {
      id: "earlier-schedule",
      module: "CP-1",
      run: "comparison-fixture",
      sha256: digest("earlier-schedule"),
      href: "",
      label: "Financial foundation",
    };
    snapshot.workspace.handoffs[digest("earlier-schedule")] = [
      {
        heading: "Chart data: debt maturities",
        line: 20,
        level: 3,
        blocks: [
          {
            type: "table",
            line: 22,
            headers: ["Period", "Debt maturing", "Reporting unit", "Basis and limitation"],
            rows: [{ line: 24, cells: ["FY2026", "0.00", "US$m", "Earlier schedule evidence."] }],
          },
        ],
      },
    ];
    prior.modules["CP-1"].outputs.unshift("reordered-output");
    snapshot.workspace.outputs["reordered-output"] = {
      id: "reordered-output",
      module: "CP-1",
      run: "comparison-fixture",
      sha256: digest("reordered-output"),
      href: "",
      label: "Earlier retained output",
    };
    snapshot.workspace.handoffs[digest("reordered-output")] =
      snapshot.workspace.handoffs[digest("earlier-schedule")];
    const output = "comparison-output";
    current.modules["CP-8"] = { outputs: [output], default: output };
    snapshot.workspace.outputs[output] = {
      id: output,
      module: "CP-8",
      run: key,
      sha256: digest(output),
      href: "",
      label: "Comparison",
    };
    snapshot.workspace.handoffs[digest(output)] = [
      {
        heading: "What changed: the issuer",
        line: 10,
        level: 3,
        blocks: [
          {
            type: "table",
            line: 12,
            headers: [
              "Measure or fact",
              "Earlier",
              "Current",
              "Cause",
              "Effect on the credit view",
            ],
            rows: [
              {
                line: 14,
                cells: ["**Net debt**", "600 US$m", "550 US$m", "New period", "Debt fell."],
              },
              {
                line: 15,
                cells: ["Interest cover", "3.1x", "3.2x", "New period", "Coverage improved."],
              },
            ],
          },
        ],
      },
    ];
    current.changes = {
      pack: {
        prior: { run: prior.folder, as_of: prior.asOf, pathway: current.pathway },
        current: { as_of: current.asOf, pathway: current.pathway },
        maturity_profile: {
          unit: "US$m",
          rows: [
            { period: "FY2026", prior: "0", current: "500" },
            { period: "FY2027", prior: null, current: null },
          ],
        },
        measures: [
          {
            key: "debt",
            label: "Net debt",
            prior: { value: "600", unit: "US$m" },
            current: { value: "550", unit: "US$m" },
            difference: "-50",
            unit: "US$m",
          },
        ],
      },
      verdicts: { measures: { debt: { kind: "comparable", label: "Same definition" } } },
    };
    await page.route(
      (url) =>
        url.origin === new URL(endpoint).origin &&
        url.pathname === "/connected/snapshot" &&
        url.searchParams.has("run"),
      (route) => route.fulfill({ json: snapshot }),
    );
    await page.goto(new URL(`/report/${id}#changes`, endpoint).href);
    const report = page.locator("main");
    const card = report.getByRole("listitem").filter({ hasText: "Net debt" });
    await openExactTrace(
      page,
      card.getByRole("button", { name: "Show sources for Net debt", exact: true }),
    );
    await report.getByRole("cell", { name: "Debt fell.", exact: true }).waitFor();
    assert.equal(
      await report.getByRole("cell", { name: "Coverage improved.", exact: true }).count(),
      0,
    );
    await page.reload();
    await report.getByRole("cell", { name: "550 US$m", exact: true }).waitFor();
    await page.goto(new URL(`/report/${id}#changes`, endpoint).href);
    // The comparison chart is a region with a Chart / Table button pair; its table carries the
    // per-period source links.
    const region = report.getByRole("region", { name: "Maturities then and now", exact: true });
    await region
      .getByRole("group", { name: "Maturities view", exact: true })
      .getByRole("button", { name: "Table", exact: true })
      .click();
    const year = region
      .getByRole("table", { name: "Debt maturity schedules", exact: true })
      .getByRole("row")
      .filter({ has: page.getByRole("rowheader", { name: "FY26", exact: true }) });
    const priorSource = year.getByRole("link", {
      name: "Earlier run source for FY2026",
      exact: true,
    });
    assert.equal(
      await priorSource.getAttribute("href"),
      `/report/comparison-fixture#evidence/earlier-schedule~${digest("earlier-schedule")}-24`,
    );
    await openExactTrace(
      page,
      year.getByRole("button", { name: "Show sources for FY2026, current run", exact: true }),
    );
    await report.getByRole("cell", { name: "500", exact: true }).waitFor();
    assert.equal(await report.getByRole("cell", { name: "1,250", exact: true }).count(), 0);
    await page.goto(
      new URL(
        `/report/comparison-fixture#evidence/earlier-schedule~${digest("earlier-schedule")}-24`,
        endpoint,
      ).href,
    );
    await report.getByRole("cell", { name: "0.00", exact: true }).waitFor();
    await page.goto(new URL("/report/comparison-fixture#evidence/1-24", endpoint).href);
    await report
      .getByRole("alert")
      .getByText("Evidence link unavailable", { exact: true })
      .waitFor();
  } finally {
    await page.close();
  }
}

async function checkCalendar(report, artifacts, channel, page) {
  // The section control names the page "Calendar"; "Issuer calendar" is the page's own heading.
  await report.getByRole("link", { name: "Calendar", exact: true }).click();
  await page.waitForURL((url) => url.hash === "#calendar");
  await page.reload();
  const events = report.getByRole("figure", { name: "Published events", exact: true });
  // The calendar rebuild (27cdb9f7, d0a162cb, c56b338f) draws one lane per category in place of
  // the year grouping and category toggles, and shows the events table in its own tile.
  const scenario = events.getByRole("group", { name: "Scenario lane", exact: true });
  const marker = scenario
    .getByRole("button", { name: /Synthetic review, Q3-25, quarter/u })
    .first();
  await marker.waitFor();
  assert.equal(await marker.getAttribute("data-event-category"), "Scenario");
  const list = report.getByRole("region", { name: "Event list", exact: true });
  const table = list.getByRole("table", { name: "Published events", exact: true });
  // E-RP-02: the 10 handoffs record the same 4 events, and an event with the same label, date and
  // precision is drawn once. The table is the header plus 4 folded rows, and the one "Synthetic
  // note" row states its recording modules.
  assert.equal(await table.getByRole("row").count(), 5);
  const folded = table.getByRole("row").filter({
    has: page.getByRole("rowheader", { name: "Synthetic note", exact: true }),
  });
  assert.equal(
    await table.getByRole("rowheader", { name: "Synthetic note", exact: true }).count(),
    1,
  );
  assert.match(
    (await folded
      .getByRole("cell")
      .filter({ hasText: /^Recorded by/u })
      .textContent()) ?? "",
    /^Recorded by 10 modules/u,
  );
  // S7b: the folded row has one sources control. Its drawer states the 10 recording modules and
  // gives each a link to its own Evidence row.
  await events.screenshot({ path: path.join(artifacts, `${channel}-calendar.png`) });
  const source = folded.getByRole("button", {
    name: "Show sources for Synthetic note",
    exact: true,
  });
  assert.equal(await source.count(), 1);
  await source.press("Enter");
  const drawer = page.getByRole("dialog");
  await drawer.getByText("Recorded by 10 modules", { exact: true }).waitFor();
  const links = drawer.getByRole("link", { name: /^Recorded by /u });
  assert.equal(await links.count(), 10);
  const hrefs = await links.evaluateAll((nodes) => nodes.map((node) => node.getAttribute("href")));
  assert.equal(new Set(hrefs).size, 10);
  for (const href of hrefs) assert.match(href, /#evidence\/.+~[0-9a-f]{64}-\d+$/u);
  // Closing the drawer with Escape returns focus to its trigger.
  const trigger = await source.elementHandle();
  try {
    await page.keyboard.press("Escape");
    await drawer.waitFor({ state: "hidden" });
    await page.waitForFunction((element) => document.activeElement === element, trigger);
  } finally {
    await trigger.dispose();
  }
  // The first and the last module's links each land on their own Evidence row.
  const last = hrefs.length - 1;
  for (const at of [0, last]) {
    await source.press("Enter");
    await drawer.getByText("Recorded by 10 modules", { exact: true }).waitFor();
    await links.nth(at).click();
    await page.waitForURL(new URL(hrefs[at], page.url()).href);
    await report.getByRole("cell", { name: "Filing p.1", exact: true }).waitFor();
    if (at !== last) {
      await page.goBack();
      await table.waitFor();
    }
  }
}

async function checkModuleRecords(report, page, modules) {
  await modules.getByRole("link", { name: /^Source readiness, Delivered/u }).click();
  const readiness = report.getByRole("region", { name: "Readiness by area", exact: true });
  // 44ed8a0e draws readiness as one row per area, naming its state, in place of state columns;
  // the fixed Source readiness layout gives each row its own source control.
  const area = (name) =>
    readiness.getByRole("listitem").filter({ has: page.getByText(name, { exact: true }) });
  await area("Financial statements").getByText("Ready with limitations", { exact: true }).waitFor();
  await area("Acquisition financing").getByText("Conditional", { exact: true }).waitFor();
  for (const [name, source] of [
    ["Financial statements", /Filing p\.1/u],
    ["Acquisition financing", /Filing p\.2/u],
  ]) {
    await checkTraceFocus(
      page,
      readiness.getByRole("button", { name: `Show sources for ${name}`, exact: true }),
      source,
    );
  }
  await modules.getByRole("link", { name: /^Fundamental credit, Delivered/u }).click();
  // The fixed CP-2 view keeps this table in its on-demand records tile, outside the lead.
  const records = report.getByRole("region", { name: "Statements and records", exact: true });
  await records.getByRole("button", { name: "Show records", exact: true }).click();
  await records.getByText("Below 3.1x", { exact: true }).waitFor();
  await records.getByText("Not supplied: no agreed floor", { exact: true }).waitFor();
  assert.equal(await records.getByRole("img").count(), 0);
  await checkTraceFocus(
    page,
    records.getByRole("button", { name: "Show sources for Interest cover", exact: true }),
    /Filing p\.1; synthetic threshold/u,
  );
}

// 44ed8a0e and 55fa2d6e rebuilt the lead figures: the Figure / Table radio is a two-button group
// named "<title>: figure or table", and a figure is one image whose label carries its values.
async function showTable(region, title) {
  await region
    .getByRole("group", { name: `${title}: figure or table`, exact: true })
    .getByRole("button", { name: /^Table/u })
    .click();
}

// Redo spec §4 Downside: one scenario table with a column per case (D-18), and panels by measure
// under §1.2 numbers. §1.3: a missing value is "–" with its reason in the source pane. D-18: the
// pane keeps the written value. Values are those of proof/handoffs/CP-2A.md.
async function checkDownside(report, modules, artifacts, channel, page) {
  await modules.getByRole("link", { name: /^Downside, Delivered/u }).click();
  const scenarios = report.getByRole("region", { name: "Downside scenarios", exact: true });
  const chart = scenarios.getByRole("img", { name: /^Stressed flows and credit metrics\./u });
  const reading = await chart.getAttribute("aria-label");
  // Worked by hand from T2DS.4: 10.00, 0.00 and -5.1250 USD millions under §1.2 (whole millions, a
  // minus sign outside a table, A-1). The one level T2DS.6 states on a drawn measure is FCF zero, so
  // only FCF bars carry a distance (§4 Downside): 10 over it, at it, and 5.125 below it. Cover and
  // leverage state no level. The control is named in its case name (title case, spec §4), a written
  // zero stays a figure, and the third case's leverage is missing.
  assert.equal(
    reading,
    "Stressed flows and credit metrics. " +
      "Stressed FCF ($m): Control (Unstressed) $10m · +$10m over $0m, Cost Shock $0m · at $0m, " +
      "Cost and Rate Shock –$5m · –$5m below $0m. " +
      "All-in cover (x): Control (Unstressed) 3.10x, Cost Shock 2.00x, Cost and Rate Shock 1.40x. " +
      "Net leverage (x): Control (Unstressed) 1.25x, Cost Shock 1.30x, Cost and Rate Shock missing.",
  );
  await chart.locator('[data-bar="0.00"]').waitFor({ state: "attached" });
  await chart.locator('[data-bar="-5.1250 (−USD 5.13 million)"]').waitFor({ state: "attached" });
  await checkScenarioTable(scenarios, page);
  await scenarios.screenshot({ path: path.join(artifacts, `${channel}-downside.png`) });
  await checkTraceFocus(
    page,
    scenarios.getByRole("button", {
      name: "Show sources for Stressed flows and credit metrics",
      exact: true,
    }),
    /Filing p\.2/u,
    async (drawer) => {
      // The pane covers the whole results table: page 2 must stay tied to the FCF row.
      assert.match(await drawer.innerText(), /Stressed FCF \(USD millions\)\s+p\.2 · no key/u);
      await drawer.getByText(/^Written figures · /u).click();
      const written = drawer
        .getByRole("listitem")
        .filter({ has: page.getByText("Stressed FCF (USD millions)", { exact: true }) });
      for (const value of ["10.00", "0.00", "-5.1250 (−USD 5.13 million)"])
        await written.getByText(value, { exact: true }).waitFor();
    },
  );
  await checkDownsideThresholds(report, page);
}

// J3-016 compares each stress case with the fixed control: all three are columns of one table, the
// control first and identified by its zero shocks.
async function checkScenarioTable(scenarios, page) {
  const table = scenarios.getByRole("table", { name: "Scenario comparison", exact: true });
  assert.deepEqual(await table.getByRole("columnheader").allInnerTexts(), [
    "Measure",
    "Control (Unstressed)\nControl",
    "Cost Shock\nSensitivity",
    "Cost and Rate Shock\nDownside",
    "Source",
  ]);
  const cells = (measure) =>
    table
      .getByRole("row")
      .filter({ has: page.getByRole("rowheader", { name: measure }) })
      .getByRole("cell");
  const squash = async (measure) =>
    (await cells(measure).allInnerTexts()).slice(0, 3).map((text) => text.replace(/\s+/gu, " "));
  assert.deepEqual(await squash(/^Assumptions$/u), [
    "EBITDA decline 0.0% Cash-interest increase 0.0%",
    "EBITDA decline 10.0% Cash-interest increase 0.0%",
    "EBITDA decline 20.0% Cash-interest increase 5.0% of which already scheduled 0.0%",
  ]);
  assert.deepEqual(await squash(/^Cover All-in cover$/u), ["3.10x", "2.00x", "1.40x"]);
  const leverage = cells(/^Net leverage$/u);
  assert.deepEqual((await leverage.allInnerTexts()).slice(0, 2), ["1.25x", "1.30x"]);
  await leverage.nth(2).getByText("Value not available", { exact: true }).waitFor();
  const source = table.getByRole("button", { name: "Show sources for Net leverage", exact: true });
  assert.equal(await source.getAttribute("data-trace-state"), "gap");
  await checkTraceFocus(page, source, "Not calculated: net debt is missing", (drawer) =>
    drawer
      .getByText(/Filing p\.1/u)
      .first()
      .waitFor(),
  );
}

async function checkDownsideThresholds(report, page) {
  const panel = report.getByRole("region", { name: "EBITDA break points", exact: true });
  const chart = panel.getByRole("img", { name: /^EBITDA break points, /u });
  // J3-016 uses percentages; C4-036 preserves this unranked T2DS.6 table's written order.
  assert.equal(
    await chart.getAttribute("aria-label"),
    "EBITDA break points, interest held: FCF reaches zero 10%, Cover reaches watch level 15%, Net leverage watch level 32%.",
  );
  assert.equal(await chart.locator("[data-decline]").count(), 3);
  await panel
    .getByRole("group", { name: "Cash-interest basis", exact: true })
    .getByRole("button", { name: "Cash-interest increase 5%", exact: true })
    .click();
  assert.equal(
    await chart.getAttribute("aria-label"),
    "EBITDA break points, cash-interest increase 5%: FCF reaches zero 20%, Cover reaches watch level 12%, Net leverage watch level Not calculated: net debt is missing.",
  );
  assert.equal(await chart.locator("[data-decline]").count(), 2);
  await showTable(panel, "EBITDA break points");
  await panel.getByRole("cell", { name: "Analyst watch level, not a covenant" }).waitFor();
  await checkTraceFocus(
    page,
    panel.getByRole("button", { name: "Show sources for Cover reaches watch level" }),
    /Filing p\.1/u,
  );
  await report
    .getByRole("region", { name: "Statements and records", exact: true })
    .getByRole("button", { name: "Show records", exact: true })
    .click();
  // 44ed8a0e draws the flags as a table in the module's records, the timing as its own cell in
  // place of the leading / lagging icon.
  const watches = report.getByRole("region", { name: "Monitoring sensitivity flags", exact: true });
  const flag = (indicator, timing) =>
    watches
      .getByRole("row")
      .filter({ has: page.getByRole("cell", { name: indicator, exact: true }) })
      .getByRole("cell", { name: timing, exact: true });
  await flag("Financing costs", "Leading").waitFor();
  await flag("Cash generation", "Lagging").waitFor();
  if (desktopOnly) return;
  const viewport = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(() => document.documentElement.scrollWidth === 390);
  await page.setViewportSize(viewport);
}

// 44ed8a0e and 55fa2d6e redrew the rate and currency pages: one region per figure, the rate shocks
// as a list of before/after-hedge figures, and the currency moves as a table.
async function checkMacro(report, modules, artifacts, channel, page) {
  await modules.getByRole("link", { name: /^Rates, FX & hedging, Delivered/u }).click();
  // Spec §4 keeps this module's leads on the fixed template; the tile is the "Rate sensitivity" slot.
  const rates = report.getByRole("region", { name: "Rate sensitivity", exact: true });
  // S3-T7 (G-14): the list's name now carries the drawn figures after its title, and each shock is
  // a before/after pair of labelled bars (a label, then its stated figure) with a gap chip in
  // place of the after bar when no after-hedges figure is written.
  const shocks = rates.getByRole("list", { name: /^Added annual interest by rate shock/u });
  const shock = (name) => shocks.getByRole("listitem").filter({ hasText: name });
  const figureOf = (name, label) =>
    shock(name)
      .getByText(label, { exact: true })
      .locator("xpath=following-sibling::*[1]")
      .innerText();
  await shock("+100 bp").waitFor();
  // D-18: money in whole millions; the Table view below keeps the written cell.
  assert.equal(await figureOf("+100 bp", "Before hedges"), "$8m");
  assert.equal(await figureOf("+100 bp", "After hedges"), "$5m");
  // §1.3: the unreported after-hedge result is no figure and no bar, never zero: G-14 draws its gap
  // chip and reason, with the reason also in the source pane.
  assert.equal(await figureOf("+200 bp", "Before hedges"), "$16m");
  assert.equal(await shock("+200 bp").getByText("After hedges", { exact: true }).count(), 0);
  await shock("+200 bp").getByText("Not supplied", { exact: true }).waitFor();
  await shock("+200 bp").getByText("No hedge sensitivity retained", { exact: true }).waitFor();
  const unreported = rates.getByRole("button", { name: "Show sources for +200 bp", exact: true });
  assert.equal(await unreported.getAttribute("data-trace-state"), "gap");
  await checkTraceFocus(
    page,
    unreported,
    "Reference rate up, second shock · Added annual interest after hedges",
    (drawer) =>
      drawer.getByText("Not supplied: no hedge sensitivity retained", { exact: true }).waitFor(),
  );
  await rates.screenshot({ path: path.join(artifacts, `${channel}-rate-shocks.png`) });
  await showTable(rates, "Rate sensitivity");
  await rates.getByRole("cell", { name: "USD 5.00m", exact: true }).waitFor();
  await checkTraceFocus(
    page,
    rates.getByRole("button", { name: "Show sources for Added annual interest", exact: true }),
    /northbridge-filing\.txt/u,
  );
  const currency = report.getByRole("region", {
    name: "Foreign-currency strengthening",
    exact: true,
  });
  const moves = currency.getByRole("table", {
    name: "Foreign-currency strengthening, by currency move",
    exact: true,
  });
  const measure = (name) =>
    moves
      .getByRole("rowgroup")
      .filter({ has: page.getByRole("columnheader", { name, exact: true }) });
  const debt = measure("Change in debt ($m)").getByRole("cell");
  // D-18: T2F.4's "USD 0.00m", "USD 2.00m" and "USD 4.00m" in whole millions; the pane keeps them.
  assert.deepEqual(await debt.allInnerTexts(), ["$0m", "$0m"]);
  const ebitda = measure("Change in EBITDA ($m)").getByRole("cell");
  assert.deepEqual(await ebitda.allInnerTexts(), ["$2m", "$4m"]);
  await checkTraceFocus(
    page,
    currency.getByRole("button", {
      name: "Show sources for Foreign-currency strengthening",
      exact: true,
    }),
    /^Written figures · 2 rows$/u,
    async (drawer) => {
      await drawer.getByText(/^Written figures · /u).click();
      const rows = drawer.getByRole("listitem");
      for (const value of ["USD 2.00m", "USD 4.00m"])
        await rows.getByText(value, { exact: true }).waitFor();
    },
  );
}

async function checkRateMethod(workspace, run) {
  const requests = path.join(workspace, "_engine", "runs", run, "requests", "CP-2E");
  const [request, ...others] = await readdir(requests);
  assert.ok(request && others.length === 0);
  const { checks } = JSON.parse(
    await readFile(path.join(requests, request, "1.method-checks.json"), "utf8"),
  );
  const rated = checks.filter((check) => check.script.endsWith("/rate_fx_sensitivity.py"));
  assert.deepEqual(
    Object.fromEntries(
      rated.map(({ figure, status, recomputed }) => [figure, [status, recomputed]]),
    ),
    {
      "Unhedged floating-rate debt": ["agreed", 500],
      "Unhedged debt percentage": ["agreed", 62.5],
      "+100 bps cash-interest impact": ["agreed", 5],
    },
  );
  // D-A3: a presence-only columns check is `present`, counted apart from `agreed` (AK-16, D-S4-10
  // supersedes the earlier `agreed` row).
  const columns = checks.filter(
    (check) => check.script.endsWith("/completeness_check.py") && check.figure === "columns",
  );
  assert.ok(columns.every((check) => check.status !== "agreed"));
  for (const register of ["T2F.1", "T2F.3", "T2F.4", "T2F.5"]) {
    assert.ok(
      columns.some((check) => check.register === register && check.status === "present"),
      `Expected the native completeness check to record ${register} as present`,
    );
  }
}

// Redo spec §4 Security selection: an instrument matrix (terms, the final bucket as a badge, the
// rationale behind "Why"). The module's decision table, which no slot uses, is under Records (D-49).
// Values are those of proof/handoffs/CP-3.md; its quote date draws as Mar-25 (§1.1).
async function checkSecurities(report, modules, artifacts, channel, page) {
  await modules.getByRole("link", { name: /^Security selection, Delivered/u }).click();
  const matrix = report.getByRole("region", { name: "Instrument matrix", exact: true });
  const card = (name) =>
    matrix
      .getByRole("listitem")
      .filter({ has: page.getByRole("heading", { level: 4, name, exact: true }) });
  const terms = async (name) => {
    const labels = await card(name).getByRole("term").allInnerTexts();
    const values = await card(name).getByRole("definition").allInnerTexts();
    assert.equal(labels.length, values.length, `${name}: each term has one value`);
    return Object.fromEntries(labels.map((label, i) => [label.trim(), values[i].trim()]));
  };
  await card("Synthetic term loan").waitFor();
  // The loan's EUR bid stays a bid with its own yield and margin; it is never drawn as a last trade.
  const loan = await terms("Synthetic term loan");
  assert.equal(loan["Bid price"], "99.25 points");
  // §1.2: a percentage at one place (T "Instrument data" writes 6.08).
  assert.equal(loan.YTM, "6.1%");
  assert.equal(loan["3Y DM"], "260 bp");
  assert.equal(loan["Quote date"], "Mar-25");
  assert.equal(loan.Size, "€850m");
  assert.equal(loan["Last price"], undefined, "no last trade is stated for the loan");
  assert.equal(await card("Synthetic term loan").locator("[data-bar]").count(), 0);
  await card("Synthetic term loan").getByText("Requires More Work", { exact: true }).waitFor();
  for (const [name, price, ytm, size] of [
    // §1.2: written 7.0100 and 8.9000 at one place; the records below keep the written cells.
    ["Synthetic secured notes", "93.80 points", "7.0%", "$550m"],
    ["Synthetic unsecured notes", "88.12 points", "8.9%", "$400m"],
  ]) {
    const quoted = await terms(name);
    assert.equal(quoted["Last price"], price);
    assert.equal(quoted.YTM, ytm);
    assert.equal(quoted.Size, size);
    assert.equal(quoted["Quote date"], "Mar-25");
  }
  await checkTraceFocus(
    page,
    card("Synthetic term loan").getByRole("button", {
      name: "Show sources for Synthetic term loan",
      exact: true,
    }),
    /Synthetic filing, lines 4, 6–8/u,
  );
  await matrix.screenshot({ path: path.join(artifacts, `${channel}-instrument-quotes.png`) });
  const why = card("Synthetic unsecured notes");
  await why.getByRole("button", { name: "Why Synthetic unsecured notes", exact: true }).click();
  await why.getByText("Recovery basis unavailable", { exact: true }).waitFor();
  await checkSecurityRecords(report, page);
}

async function checkSecurityRecords(report, page) {
  const records = report.getByRole("region", { name: "Statements and records", exact: true });
  await records.getByRole("button", { name: "Show records", exact: true }).click();
  const table = records
    .getByRole("region", { name: "Security decision summary", exact: true })
    .getByRole("table");
  const headers = await table.getByRole("columnheader").allInnerTexts();
  const row = (name) =>
    table.getByRole("row").filter({ has: page.getByRole("cell", { name, exact: true }) });
  const written = async (name, header) => {
    const at = headers.map((text) => text.trim()).indexOf(header);
    assert.ok(at >= 0, `the written table has a ${header} column`);
    return (await row(name).getByRole("cell").nth(at).innerText()).replace(/\s+/gu, " ").trim();
  };
  const level = "Market level (31 Mar 2025)";
  assert.equal(
    await written("Synthetic term loan", level),
    "99.25 points bid; YTM 6.08%; 3Y DM 260 bp",
  );
  assert.equal(await written("Synthetic term loan", "Recommendation"), "Requires More Work");
  assert.match(await written("Synthetic secured notes", level), /^\$93\.80; yield 7\.0100%/u);
  assert.match(await written("Synthetic unsecured notes", level), /^\$88\.12; yield 8\.9000%/u);
  assert.equal(await row("Synthetic term loan").locator("[data-bar]").count(), 0);
  await checkTraceFocus(
    page,
    row("Synthetic term loan").getByRole("button", {
      name: "Show sources for Synthetic term loan",
      exact: true,
    }),
    /Synthetic filing, line 6/u,
  );
}

async function checkCharts(report, artifacts, channel, page, run) {
  const section = (name) =>
    report
      .getByRole("navigation", { name: "Report sections" })
      .getByRole("link", { name: name === "Modules" ? /^Modules(?: \d+)?$/u : name, exact: true });
  await section("Overview").click();
  await section("Changes").click();
  await report.getByText("No earlier run to compare.", { exact: true }).waitFor();
  await section("Modules").click();
  if (!desktopOnly)
    await checkCompactModules(report, page, async () => {
      await page.waitForFunction(() => document.documentElement.scrollWidth === 390);
      await page.screenshot({ path: path.join(artifacts, `${channel}-modules-mobile.png`) });
    });
  // 891e6141 renamed the module navigator "Modules in this run".
  const modules = report.getByRole("navigation", { name: "Modules in this run", exact: true });
  await modules.getByRole("link", { name: /^Liquidity, Delivered/u }).waitFor();
  await modules.getByRole("link", { name: /^Refinancing & LME, Delivered/u }).waitFor();
  await checkModuleRecords(report, page, modules);
  await checkFundingModules(report, page, modules, artifacts, channel);
  await checkDownside(report, modules, artifacts, channel, page);
  await checkMacro(report, modules, artifacts, channel, page);
  await checkSecurities(report, modules, artifacts, channel, page);
  const sourceHref = await checkDebtEvidence(report, modules, artifacts, channel, page);
  await section("Modules").click();
  await checkPortfolioEvidence(report, modules, artifacts, channel, page);
  await section("Forecast").click();
  await checkForecastEvidence(report, artifacts, channel, page);
  await checkReadingLayout(report, page, channel);
  // S3-T2 (G-31): the chart tables are on Evidence > Audit, not Forecast.
  await section("Evidence").click();
  await report
    .getByRole("navigation", { name: "Evidence sections" })
    .getByRole("link", { name: "Audit", exact: true })
    .click();
  await checkForecastRunCharts(report, page, sourceHref);
  await checkReportEvidence(report, page, channel, run);
}

async function checkFundingModules(report, page, modules, artifacts, channel) {
  await modules.getByRole("link", { name: /^Liquidity, Delivered/u }).click();
  const liquidity = report.getByRole("region", { name: "Liquidity bridge", exact: true });
  await showTable(liquidity, "Liquidity bridge");
  await liquidity.getByRole("cell", { name: "570", exact: true }).waitFor();
  await liquidity.screenshot({ path: path.join(artifacts, `${channel}-liquidity.png`) });
  await modules.getByRole("link", { name: /^Refinancing & LME, Delivered/u }).click();
  const need = report.getByRole("region", { name: "Refinancing need", exact: true });
  await showTable(need, "Refinancing need");
  await need.getByRole("cell", { name: "1,250", exact: true }).waitFor();
  await need
    .getByRole("cell", { name: "Not supplied: no commitment is stated", exact: true })
    .waitFor();
  await need.screenshot({ path: path.join(artifacts, `${channel}-refinancing.png`) });
}

export async function checkCompactModules(report, page, captureMobile) {
  const desktop = page.viewportSize();
  const navigation = report.getByRole("navigation", { name: "Modules in this run", exact: true });
  const disclosure = navigation.locator("summary").filter({ hasText: /^Modules in this run ·/u });
  const source = navigation.getByRole("link", { name: /^Source readiness, Delivered/u });
  const current = navigation.locator('a[href="#modules/CP-0"][aria-current="page"]');

  await page.setViewportSize({ width: 390, height: 844 });
  await disclosure.waitFor();
  await source.waitFor({ state: "hidden" });
  await disclosure.click();
  await source.click();
  await page.waitForURL(/#modules\/CP-0$/u);
  await current.waitFor({ state: "attached" });
  await current.waitFor({ state: "hidden" });
  await disclosure.click();
  await navigation
    .getByRole("list", { name: "On this page", exact: true })
    .getByRole("button", { name: "Bottom line", exact: true })
    .click();
  await page.waitForFunction(() => document.activeElement?.id === "module-bottom-line");
  await current.waitFor({ state: "hidden" });
  await captureMobile();

  await page.setViewportSize({ width: 1023, height: 844 });
  await disclosure.waitFor();
  await current.waitFor({ state: "hidden" });
  await page.setViewportSize({ width: 1024, height: 844 });
  await disclosure.waitFor({ state: "hidden" });
  await current.waitFor();
  await page.setViewportSize(desktop);
}

// 5de0e9dc and 562d5125 rebuilt the Forecast page: parts (Path, What breaks, Assumptions, Scope,
// Grid) in place of the old chart cards, the cases as a "Case" radio group (L-S2b G-10), the scope as a list,
// and the cash-flow model as the "Forecast grid" table.
async function checkForecastPresentation(report, page, channel) {
  const scope = report.getByRole("region", { name: "Scope and limits", exact: true });
  await scope.getByText(/conditional illustration/u).waitFor();
  await scope.getByText("Synthetic; not analytical review.", { exact: true }).waitFor();
  await scope.getByRole("link", { name: "Full model notes and limitations" }).waitFor();
  const cases = report.getByRole("radiogroup", { name: "Case", exact: true });
  await cases.getByRole("radio", { name: "Base case", exact: true, checked: true }).waitFor();
  await cases.getByRole("radio", { name: "Downside shock", exact: true }).waitFor();
  const leverage = report.getByRole("region", { name: "Net leverage path", exact: true });
  await leverage
    .getByRole("group", { name: "Net leverage view", exact: true })
    .getByRole("button", { name: "Table", exact: true })
    .click();
  // The base is 388 / 315 = 1.23x and the downside is 452.8 / 252 = 1.80x.
  // FY2026E follows reported FY2025; CP-1 prints 500 of maturities for that year. §1.1 draws the
  // written `FY2026E` as `FY26E`.
  const byCase = leverage.getByRole("table", { name: "Net leverage by case", exact: true });
  const firstForecastYear = byCase
    .getByRole("row")
    .filter({ has: page.getByRole("rowheader", { name: "FY26E", exact: true }) });
  await firstForecastYear.waitFor();
  assert.deepEqual(await firstForecastYear.getByRole("cell").allInnerTexts(), [
    "",
    "1.23x",
    "1.80x",
    "500",
  ]);
  await report.getByRole("table", { name: "Forecast grid", exact: true }).waitFor();
  await scope.evaluate((element) => element.scrollIntoView({ block: "start" }));
  await page.screenshot({ path: path.join(artifacts, `${channel}-forecast.png`) });
}

async function checkReadingLayout(report, page, channel) {
  const desktop = page.viewportSize();
  const navigation = report.getByRole("list", { name: "Parts of this page", exact: true });
  await navigation.getByRole("button", { name: "Grid", exact: true }).click();
  // 5de0e9dc: the index button puts the keyboard on the first control inside the grid tile.
  await page.waitForFunction(
    () => document.activeElement?.closest('section[aria-label="Forecast grid"]') != null,
  );
  if (desktopOnly) return;
  await page.setViewportSize({ width: 390, height: 844 });
  await report
    .locator("summary")
    .filter({ hasText: /^On this page$/u })
    .click();
  await report
    .getByRole("combobox", { name: "Jump to section", exact: true })
    .selectOption("forecast-model");
  await page.waitForFunction(() => document.activeElement?.id === "forecast-model");
  const chart = report.getByRole("figure", { name: "Cash proxy by scenario", exact: true });
  await chart.getByRole("radio", { name: "Chart", exact: true }).check();
  const source = chart.getByRole("button", {
    name: "Show sources for Cash proxy by scenario",
    exact: true,
  });
  // 8d2089bc: the hit area is exactly 44px (26px padding box plus 9px each side), pixels -22 to +21
  // from the centre. Prove all four corners of that square reach the button.
  await source.scrollIntoViewIfNeeded();
  const reachesButton = await source.evaluate((el) => {
    const rect = el.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    return [-22, 21].every((dx) =>
      [-22, 21].every((dy) => {
        const hit = document.elementFromPoint(cx + dx, cy + dy);
        return hit !== null && el.contains(hit);
      }),
    );
  });
  assert.equal(reachesButton, true);
  const main = await page.locator("main").boundingBox();
  assert.ok(main);
  assert.ok(main.x === 0);
  assert.ok(main.width === 390);
  await chart.scrollIntoViewIfNeeded();
  await page.waitForFunction(() => document.documentElement.scrollWidth === 390);
  const labels = await chart.locator("svg text").evaluateAll((nodes) =>
    nodes
      .filter((node) => /^FY\d{4}E$/u.test(node.textContent ?? ""))
      .map((node) => {
        const rect = node.getBoundingClientRect();
        return { left: rect.left, right: rect.right };
      })
      .sort((a, b) => a.left - b.left),
  );
  assert.ok(labels.length >= 2);
  for (let i = 1; i < labels.length; i += 1) assert.ok(labels[i].left >= labels[i - 1].right);
  await page.screenshot({ path: path.join(artifacts, `${channel}-forecast-mobile.png`) });
  await page.setViewportSize(desktop);
}

// 55fa2d6e redrew the maturity wall as a region with one image whose label carries its values,
// a Figure / Table button pair, and a source control named for the wall.
async function checkDebtEvidence(report, modules, artifacts, channel, page) {
  await modules.getByRole("link", { name: /^Financial foundation, Delivered/u }).click();
  const debt = report.getByRole("region", { name: "Debt maturities", exact: true });
  // Drawn periods are compact (ruling 2026-11-30-redo-review, E-RP-08); the drawer keeps the written period.
  assert.equal(
    await debt.getByRole("img", { name: /^Debt maturities, \$m: / }).getAttribute("aria-label"),
    "Debt maturities, $m: FY26 500, FY27 not supplied, FY28 1,250.",
  );
  await debt.screenshot({ path: path.join(artifacts, `${channel}-debt-maturities.png`) });
  await showTable(debt, "Debt maturities");
  for (const value of ["500", "1,250", "Not supplied: the schedule stops here"]) {
    await debt.getByRole("cell", { name: value, exact: true }).waitFor();
  }
  const source = debt.getByRole("button", { name: "Sources · 1 gap", exact: true });
  assert.equal(await source.getAttribute("data-trace-state"), "gap");
  const sourceHref = await checkTraceFocus(page, source, "Basis");
  assert.match(sourceHref, /#evidence\/.+~[0-9a-f]{64}-\d+$/u);
  // The module table no longer carries a source per row; the run-charts table does (checked there).
  assert.equal(
    await debt.getByRole("button", { name: /^Table/u }).getAttribute("aria-pressed"),
    "true",
  );
  await source.press("Enter");
  await page.getByRole("dialog").getByRole("link", { name: "Open in Evidence" }).click();
  await page.waitForURL(new URL(sourceHref, page.url()).href);
  await report
    .getByRole("cell", { name: "Not supplied: the schedule stops here", exact: true })
    .waitFor();
  await page.reload();
  await report.getByRole("cell", { name: "1,250", exact: true }).waitFor();

  return sourceHref;
}

// The limits figure is now a list of exposure/limit images; each carries its two values in its
// label and in the `data-exposure` and `data-limit` attributes the component renders.
async function checkPortfolioEvidence(report, modules, artifacts, channel, page) {
  await modules.getByRole("link", { name: /^Committee decision, Delivered/u }).click();
  const region = report.getByRole("region", { name: "Portfolio limits", exact: true });
  const limits = region.getByRole("figure", { name: "Portfolio limits", exact: true });
  await limits
    .getByRole("img", {
      name: "Max single issuer exposure: current exposure 2.37% against a limit of 2.50%.",
      exact: true,
    })
    .waitFor();
  await limits
    .getByRole("img", {
      name: "Max unrated exposure: current exposure 3.73% against a limit of 5.00%.",
      exact: true,
    })
    .waitFor();
  const attributes = (name) =>
    limits
      .locator(`[${name}]`)
      .evaluateAll((nodes, key) => nodes.map((node) => node.getAttribute(key)), name);
  assert.deepEqual(await attributes("data-exposure"), ["2.37%", "3.73%"]);
  assert.deepEqual(await attributes("data-limit"), ["2.50%", "5.00%"]);
  await limits.screenshot({ path: path.join(artifacts, `${channel}-portfolio-limits.png`) });
  await checkTraceFocus(
    page,
    limits.getByRole("button", { name: "Show sources for Portfolio limits", exact: true }),
    /Compliance_Monitor snapshot/u,
  );
  await showTable(limits, "Portfolio limits");
  for (const value of ["2.37%", "2.50%", "3.73%", "5.00%"]) {
    await limits.getByRole("cell", { name: value, exact: true }).waitFor();
  }
  assert.equal(await limits.getByText("2.40%", { exact: true }).count(), 0);
  await report
    .getByRole("button", { name: "Published exposures and proposals", exact: true })
    .click();
  const publishedLimits = report.getByRole("table", {
    name: "Published exposures and proposals",
    exact: true,
  });
  await publishedLimits.getByRole("cell", { name: "2.40", exact: true }).waitFor();
  await publishedLimits
    .getByRole("cell", { name: "Not supplied: no proposal", exact: true })
    .waitFor();
}

// Redo spec §4: the model grid reads LTM A, then a column per forecast year, with money under §1.2.
// It opens on the module's written lines; "Calculated model" holds the grid arithmetic.
async function checkForecastEvidence(report, artifacts, channel, page) {
  await checkForecastPresentation(report, page, channel);
  const grid = report.getByRole("table", { name: "Forecast grid", exact: true });
  const gridRow = (name) =>
    grid.getByRole("row").filter({ has: page.getByRole("rowheader", { name, exact: true }) });
  const basis = report.getByRole("group", { name: "Model basis", exact: true });
  await basis
    .getByRole("button", { name: "Written forecast", exact: true, pressed: true })
    .waitFor();
  assert.deepEqual(await grid.getByRole("columnheader").allInnerTexts().then(periodHeads), [
    "LTM A",
    "FY26E",
    "FY27E",
    "FY28E",
  ]);
  const revenueRow = gridRow("Revenue");
  await revenueRow.getByRole("cell", { name: "$1,050m", exact: true }).waitFor();
  // LTM A is the reported 1,000; the first forecast year is the written 1,050.
  assert.deepEqual((await revenueRow.getByRole("cell").allInnerTexts()).slice(0, 2), [
    "$1,000m",
    "$1,050m",
  ]);
  await grid.screenshot({ path: path.join(artifacts, `${channel}-revenue.png`) });
  const revenueSource = revenueRow.getByRole("button", { name: "Sources · 1 gap", exact: true });
  await checkTraceFocus(page, revenueSource, "Recorded forecast inputs", (drawer) =>
    drawer.getByText("1050.00 USD millions", { exact: true }).waitFor(),
  );
  await openExactTrace(page, revenueSource);
  await report.locator("pre").filter({ hasText: "cpos-forecast-inputs/2" }).waitFor();
  await page.reload();
  await report.locator("pre").filter({ hasText: "cpos-forecast-inputs/2" }).waitFor();
  await report
    .getByRole("navigation", { name: "Report sections" })
    .getByRole("link", { name: "Forecast", exact: true })
    .click();
  await basis.getByRole("button", { name: "Calculated model", exact: true }).click();
  // Independent fixture arithmetic: 1,000 × 1.05 × 0.30 = 315; a 20% shock gives 252.
  // f68456d6: the inputs name no adjustment basis, so the grid row is "EBITDA", not "Adj EBITDA".
  const ebitdaRow = gridRow("EBITDA (as named in Financial foundation)");
  const firstYear = async () => (await ebitdaRow.getByRole("cell").allInnerTexts())[1];
  await ebitdaRow.getByRole("cell", { name: "$315m", exact: true }).waitFor();
  assert.equal(await firstYear(), "$315m");
  const cases = report.getByRole("radiogroup", { name: "Case", exact: true });
  await cases.getByRole("radio", { name: "Downside shock", exact: true }).click();
  // A new case drops the analyst's model-basis pick; choose the calculated model again.
  const calculated = () =>
    basis.getByRole("button", { name: "Calculated model", exact: true }).click();
  await calculated();
  await cases.getByRole("radio", { name: "Downside shock", exact: true, checked: true }).waitFor();
  await ebitdaRow.getByRole("cell", { name: "$252m", exact: true }).waitFor();
  assert.equal(await firstYear(), "$252m");
  assert.equal(await ebitdaRow.getByRole("cell", { name: "$315m", exact: true }).count(), 0);
  await checkShockBase(report, page);
  await cases.getByRole("radio", { name: "Base case", exact: true }).click();
  // A new case drops the analyst's model-basis pick; choose the calculated model again.
  await calculated();
  await ebitdaRow.getByRole("cell", { name: "$315m", exact: true }).waitFor();
  await cases.getByRole("radio", { name: "All", exact: true }).click();
  // A new case drops the analyst's model-basis pick; choose the calculated model again.
  await calculated();
  await report
    .getByRole("group", { name: "Grid columns", exact: true })
    .getByRole("button", { name: "Compare one year", exact: true })
    .click();
  // §1.1: the compared year reads as the column headers do.
  await report
    .getByRole("group", { name: "Year", exact: true })
    .getByRole("button", { name: "FY26E", exact: true })
    .click();
  await ebitdaRow.getByRole("cell", { name: "$315m", exact: true }).waitFor();
  await ebitdaRow.getByRole("cell", { name: "$252m", exact: true }).waitFor();
  await cases.getByRole("radio", { name: "Base case", exact: true }).click();
  // A new case drops the analyst's model-basis pick; choose the calculated model again.
  await calculated();
}

// CP-2G's rate-increase base (CP-2G.md: 36.00, USD millions) is drawn once, for the first
// forecast year, and again in the recorded downside shock with the value as written.
async function checkShockBase(report, page) {
  const label = "First-year cash interest before the shock";
  const planning = report
    .getByRole("region", { name: "Assumptions by case table", exact: true })
    .getByRole("table", { name: "Forecast assumptions by year", exact: true });
  const row = planning
    .getByRole("row")
    .filter({ has: page.getByRole("rowheader", { name: new RegExp(`^${label}`, "u") }) });
  const texts = (await row.getByRole("cell").allInnerTexts()).map((text) =>
    text.replace(/\s+/gu, " ").trim(),
  );
  assert.deepEqual(texts.slice(0, 3), ["$36m", "\u2013", "\u2013"]);
  await report
    .getByRole("button", { name: "Recorded drivers, rationale and limitations", exact: true })
    .click();
  const recorded = report.getByRole("region", { name: "Recorded downside shock", exact: true });
  await recorded.getByText(label, { exact: true }).waitFor();
  await recorded.getByText("$36.00m", { exact: true }).waitFor();
}

const periodHeads = (heads) =>
  heads.map((text) => text.trim()).filter((text) => /^(?:LTM A|FY\d{2}E)$/u.test(text));

// 5de0e9dc replaced the run-charts figures with an index of chart tables: each chart is a row of
// its module's group, with its own source control and a "Table for <chart>" button that opens
// the published table.
async function checkForecastRunCharts(report, page, sourceHref) {
  const runCharts = report.getByRole("region", { name: "Chart tables from this run", exact: true });
  const openTable = async (title) => {
    const row = runCharts
      .getByRole("listitem")
      .filter({ has: page.getByRole("button", { name: `Table for ${title}`, exact: true }) });
    await row.getByRole("button", { name: `Table for ${title}`, exact: true }).click();
    return row;
  };
  const forecastLimits = await openTable("Portfolio limits");
  // The table's cells are the bare numbers; the unit is its own "Reporting unit" column (main
  // asserted "3.73%"), so each value's own row must carry "% NAV".
  for (const value of ["3.73", "2.37"])
    await forecastLimits
      .getByRole("row")
      .filter({ has: page.getByRole("cell", { name: value, exact: true }) })
      .getByRole("cell", { name: "% NAV", exact: true })
      .waitFor();
  const forecastDebt = await openTable("Debt maturities");
  await forecastDebt.getByRole("cell", { name: "1,250", exact: true }).waitFor();
  const wall = await checkTraceFocus(
    page,
    forecastDebt.getByRole("button", { name: "Show sources for Debt maturities", exact: true }),
    "Basis",
  );
  assert.equal(wall, sourceHref);
  const wallRow = forecastDebt
    .getByRole("row")
    .filter({ has: page.getByRole("cell", { name: "1,250", exact: true }) });
  const rowHref = await checkTraceFocus(
    page,
    wallRow.getByRole("button", { name: /^Show sources for /u }),
    "Basis",
  );
  assert.notEqual(rowHref, sourceHref);
  const bridge = await openTable("Liquidity bridge");
  await bridge.getByRole("cell", { name: "570", exact: true }).waitFor();
  // The sign belongs to its step: -450 is the Debt repayment row's amount (CP-2D.md).
  await bridge
    .getByRole("row")
    .filter({ has: page.getByRole("rowheader", { name: "Debt repayment", exact: true }) })
    .getByRole("cell", { name: "-450", exact: true })
    .waitFor();
  const refinancing = await openTable("Refinancing need");
  // Two Debt maturing points (FY2026 500, FY2027 1,250; CP-3C.md), one committed-resource point
  // (FY2026 300), and no invented zero for the second period's missing commitment.
  for (const [period, maturing] of [
    ["FY2026", "500"],
    ["FY2027", "1,250"],
  ])
    await refinancing
      .getByRole("row", { name: new RegExp(period, "u") })
      .getByRole("cell", { name: maturing, exact: true })
      .waitFor();
  await refinancing
    .getByRole("row", { name: /FY2026/u })
    .getByRole("cell", { name: "300", exact: true })
    .waitFor();
  await refinancing
    .getByRole("cell", { name: "Not supplied: no commitment is stated", exact: true })
    .waitFor();
  await runCharts.getByRole("link", { name: "Financial foundation", exact: true }).click();
  await report.getByRole("heading", { name: "Financial foundation", exact: true }).waitFor();
}

// C5-011/OQ-04: source files are listed only, with their original identities.
async function checkListedSourceFiles(report, page) {
  for (const name of [
    "northbridge-filing.txt",
    "northbridge-portfolio.xlsx",
    "northbridge-credit-agreement.txt",
  ]) {
    // The sources page lists the supplied files as a table, one row per file (the "Used by a
    // module" table), with the digest in a `code` cell.
    const row = report
      .getByRole("table", { name: "Used by a module", exact: true })
      .getByRole("row")
      .filter({ has: page.getByRole("rowheader", { name, exact: true }) });
    await row.waitFor();
    const expectedHash = digest(await readFile(path.join(project, "proof", name)));
    await row.locator("code").getByText(expectedHash, { exact: true }).waitFor();
    assert.equal(await row.getByRole("link").count(), 0, `${name} must be listed without a link`);
  }
  assert.equal(await report.getByRole("link", { name: /^Open source file:/u }).count(), 0);
  assert.equal(await report.locator('a[href*="/connected/sources/"]').count(), 0);
}

async function checkReportEvidence(report, page, channel, run) {
  await report.getByRole("button", { name: /^Switch run:/u }).click();
  await page.getByRole("menuitem", { name: "All runs of this issuer", exact: true }).click();
  await page.waitForURL((url) => url.hash === "#history");
  await report
    .getByRole("heading", { name: "Runs of Northbridge Synthetic Group", exact: true })
    .waitFor();
  await report
    .getByRole("navigation", { name: "Report sections" })
    .getByRole("link", { name: "Evidence", exact: true })
    .click();
  const evidence = report.getByRole("navigation", { name: "Evidence sections" });
  await report.getByRole("link", { name: "View supplied files", exact: true }).click();
  await report.getByRole("heading", { name: "Sources", exact: true }).waitFor();
  await checkListedSourceFiles(report, page);
  await evidence.getByRole("link", { name: "Trust", exact: true }).click();
  await page.reload();
  await report.getByRole("heading", { name: "Highest gaps", exact: true }).waitFor();
  await checkRecord(report, page, channel);
  await checkPublishedScriptChecks(report, page, channel, run);
  await report.getByRole("combobox", { name: "Module", exact: true }).selectOption("");
  await evidence.getByRole("link", { name: "Audit", exact: true }).click();
  await openAudit(report);
  await report.getByRole("heading", { name: "Handoffs", exact: true }).waitFor();
}

async function checkPublishedScriptChecks(report, page, channel, run) {
  const snapshot = await page.request.get(
    new URL(`/connected/snapshot?run=${encodeURIComponent(run)}`, page.url()).href,
    { maxRedirects: 0 },
  );
  assert.equal(snapshot.status(), 200);
  const { workspace } = await snapshot.json();
  checkWrittenForecast(workspace);
  checkFundingHandoffs(workspace);
  checkRiskHandoffs(workspace);
  const published = Object.values(workspace.runs).find((item) => item.folder === run);
  assert.ok(published);
  const record = published.evidence.scriptChecks?.find((item) => item.module === "CP-2E");
  assert.ok(record && record.outcomes.length > 0, "The published run must retain CP-2E checks");
  const rateCheck = record.outcomes.find(
    (outcome) => outcome.figure === "Unhedged floating-rate debt",
  );
  assert.ok(rateCheck, "The published run must retain the floating-rate debt check");
  await report.getByRole("link", { name: "Review checks", exact: true }).click();
  await page.waitForURL((url) => url.hash === "#evidence/checks");
  await openAudit(report);
  await report.getByRole("heading", { name: "Script checks", exact: true }).waitFor();
  const module = report.getByRole("combobox", { name: "Module", exact: true });
  await module.selectOption("CP-2E");
  await page.waitForURL((url) => url.hash === "#evidence/audit/CP-2E");
  await openAudit(report);
  // C5-014/batch a: the check is headed by its retained register and figure.
  const rate = report
    .getByRole("heading", {
      name: [rateCheck.register, rateCheck.figure].filter(Boolean).join(" · "),
      exact: true,
    })
    .locator("..")
    .locator("..");
  await rate.getByText(rateCheck.status, { exact: true }).waitFor();
  await rate.waitFor();
  await rate.getByText(rateCheck.reason, { exact: true }).waitFor();
  await checkOutcomeValues(rate, rateCheck);
  await checkCheckMetadata(report, record);
  await page.screenshot({
    path: path.join(artifacts, `${channel}-evidence-script-checks.png`),
    fullPage: true,
  });
}

function checkWrittenForecast(workspace) {
  const [model] = workspace.models.filter((entry) => entry.cashflow);
  const written = model.cashflow.written;
  assert.equal(written.units, "USD millions");
  const base = written.columns.findIndex(
    (column) => column.case === "REFERENCE" && column.label === "FY2026E",
  );
  assert.ok(base >= 0);
  const revenue = written.rows.find((row) => row.id === "revenue").cells[base];
  assert.equal(revenue.exact, "1050.00");
  assert.equal(
    revenue.basis,
    "Synthetic FY2025 revenue of 1000 increased by the 5% revenue assumption.",
  );
  const fcf = written.rows.find((row) => row.id === "fcf").cells[base];
  assert.equal(fcf.exact, null);
  assert.equal(fcf.reason, "No independently stated amount in this proof case.");
}

function publishedHandoffTable(workspace, module, heading) {
  const output = Object.values(workspace.outputs).find((entry) => entry.module === module);
  return workspace.handoffs[output.sha256]
    .find((section) => section.heading === heading)
    .blocks.find((block) => block.type === "table");
}

function checkFundingHandoffs(workspace) {
  const liquidity = publishedHandoffTable(workspace, "CP-2D", "Coverage data");
  assert.deepEqual(liquidity.rows[0].cells, [
    "runway in months",
    "2025-03-31",
    "Not supplied: the synthetic liquidity bridge has no minimum cash assessment",
    "months",
    "Chart data: liquidity bridge",
  ]);
  const paths = publishedHandoffTable(workspace, "CP-3C", "Refinancing paths");
  assert.deepEqual(paths.headers, ["Path", "Feasibility", "Likelihood"]);
  assert.deepEqual(
    paths.rows.map((row) => row.cells),
    [["No path assessed", "Not assessed", "Not assessed"]],
  );
}

function checkRiskHandoffs(workspace) {
  const credit = publishedHandoffTable(workspace, "CP-2", "Coverage data");
  assert.equal(credit.rows.length, 17);
  const leverage = credit.rows.find((row) => row.cells[0] === "Leverage");
  assert.deepEqual(leverage.cells.slice(0, 4), ["Leverage", "2025-03-31", "4", "level"]);
  const downside = publishedHandoffTable(workspace, "CP-2A", "Coverage data");
  assert.equal(downside.rows.length, 9);
  const stress = downside.rows.find((row) => row.cells[0] === "interest cover (Cost shock)");
  assert.deepEqual(stress.cells.slice(0, 4), [
    "interest cover (Cost shock)",
    "LTM to 2025-03-31",
    "2.00",
    "x",
  ]);
  const gap = downside.rows.find(
    (row) => row.cells[0] === "stressed net leverage (Cost and rate shock)",
  );
  assert.equal(gap.cells[2], "Not supplied: net debt is missing");
}

async function checkOutcomeValues(rate, rateCheck) {
  const recomputed = [rateCheck.recomputed, rateCheck.recomputedLabel]
    .filter((value) => value !== null)
    .join(" ");
  if (recomputed) {
    await rate
      .getByText(`${recomputed}${rateCheck.unit ? ` ${rateCheck.unit}` : ""}`, {
        exact: true,
      })
      .waitFor();
  }
}

async function checkCheckMetadata(report, record) {
  // The outcome totals are a term (the status) and its definition (the count).
  const totals = report.getByRole("region", { name: "Script checks", exact: true });
  const terms = await totals.getByRole("term").allInnerTexts();
  const counts = await totals.getByRole("definition").allInnerTexts();
  for (const { status, n } of record.counts) {
    assert.equal(counts[terms.indexOf(status)], String(n), `${status} count`);
  }
  const storedScript = record.scripts.find((script) => script.sha256);
  if (storedScript?.sha256) {
    await report.locator("code").getByText(storedScript.sha256, { exact: true }).waitFor();
  }
}

async function checkCompactLibrary(page, endpoint, run) {
  const response = await page.request.get(new URL("/connected/library", endpoint).href, {
    maxRedirects: 0,
  });
  assert.equal(response.status(), 200);
  const index = await response.json();
  assert.equal(index.chips, undefined);
  // L-S5c / C-S4-4 / W6A-1: the index's top level keys.
  assert.deepEqual(Object.keys(index).sort(), [
    "catalogue",
    "completeness",
    "portfolios",
    "preview",
    "rv",
    "signalState",
    "watchlists",
    "workspace",
  ]);
  assert.deepEqual(Object.keys(index.workspace), ["runs"]);
  const found = Object.values(index.workspace.runs).find((item) => item.folder === run);
  assert.ok(found);
  // C1-025/C3-001 adds only the designated card paragraph and its exact provenance. a72326f7 added
  // the run's verified-publication facts; tests/test_react_performance.py (40571751) expects the
  // same key set. C-D3-2 adds the run's calendar payload and O-18 its Secured lev reading.
  assert.deepEqual(Object.keys(found).sort(), [
    "assessmentScope",
    "calendar",
    "folder",
    "issuerKey",
    "lead",
    "pathway",
    "publicationVerified",
    "publishedAt",
    "securedLeverage",
  ]);
  const snapshot = await page.request.get(
    new URL(`/connected/snapshot?run=${encodeURIComponent(run)}`, endpoint).href,
    { maxRedirects: 0 },
  );
  assert.equal(snapshot.status(), 200);
  const { workspace } = await snapshot.json();
  const matched = Object.entries(workspace.runs).find(([, item]) => item.folder === run);
  assert.ok(matched);
  const [key, published] = matched;
  assert.equal(found.issuerKey, published.issuerKey);
  assert.equal(found.pathway, published.pathway);
  // a72326f7: the card of a full assessment leads with CP-2's Bottom line (react_frontend/
  // library_cards.py `lead_summary`), not CP-6's.
  const output = workspace.outputs[published.modules["CP-2"].default];
  assert.ok(output);
  assert.equal(output.id, published.modules["CP-2"].default);
  assert.equal(output.run, key);
  assert.equal(output.module, "CP-2");
  assert.match(output.sha256, /^[0-9a-f]{64}$/u);
  const paragraph = workspace.handoffs[output.sha256]
    .find((section) => section.heading === "Bottom line" && section.level === 3)
    ?.blocks.find((block) => block.type === "text");
  assert.ok(paragraph);
  assert.deepEqual(found.lead, {
    module: "CP-2",
    output: output.id,
    sha256: output.sha256,
    line: paragraph.line,
    text: paragraph.text,
  });
  // R06 keeps the authored metadata and original paragraph together at the raw source locator.
  assert.equal(
    found.lead.text,
    "Lead: One item was observed\nThe synthetic issuer shows one observed item.",
  );
  assert.ok(Number.isInteger(found.lead.line) && found.lead.line > 0);
  assert.ok(
    JSON.stringify(found.lead).length < 2000,
    "The card contains one paragraph, not a handoff",
  );
  assert.ok(index.catalogue.real.some((item) => item.id === run));
}

async function checkLibrarySearch(context, endpoint) {
  const library = await context.newPage();
  library.setDefaultTimeout(15000);
  try {
    await library.goto(endpoint);
    const search = library.getByRole("searchbox", { name: "Search the library" });
    await search.fill("zz no match");
    await library.getByText(/No issuers match these filters/).waitFor();
    await search.fill("Northbridge");
    const grid = library.getByRole("grid", { name: "Library" });
    await grid.getByRole("link", { name: /^Northbridge/ }).waitFor();
    await search.fill("zz again");
    await library.getByText(/No issuers match these filters/).waitFor();
    await search.fill("");
    await grid.getByRole("rowheader").first().waitFor();
  } finally {
    await library.close();
  }
}

// The standing-portfolios statuses a page received. The GET listing is "/api/reference-portfolios"
// (no trailing slash); the POSTs are under it.
function recordStandingResponses(page, statuses) {
  page.on("response", (result) => {
    const { pathname } = new URL(result.url());
    if (
      pathname === "/api/reference-portfolios" ||
      pathname.startsWith("/api/reference-portfolios/")
    )
      statuses.push(result.status());
  });
}

function recordBrowserRequests(page) {
  const errors = [];
  const publicationRequests = [];
  const scriptRequests = [];
  const standingResponses = [];
  recordStandingResponses(page, standingResponses);
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.endsWith(".js")) scriptRequests.push(url.pathname);
    if (url.pathname.startsWith("/connected/")) publicationRequests.push(url.pathname + url.search);
  });
  page.on("pageerror", (error) => errors.push(error.message));
  return { errors, publicationRequests, scriptRequests, standingResponses };
}

function observeConnectedAssets(context, endpoint, builtBundles) {
  const origin = new URL(endpoint).origin;
  const observed = new Map();
  const failures = [];
  const pending = [];

  context.on("page", (page) => {
    page.on("response", (response) => {
      const url = new URL(response.url());
      if (
        url.origin !== origin ||
        !url.pathname.startsWith("/connected-assets/") ||
        !/\.(?:js|css)$/u.test(url.pathname)
      )
        return;

      // Chrome drops a response buffer once the page navigates away; fetch that
      // one asset again from the server and hash-verify the bytes the same way.
      const readAssetBody = async () => {
        try {
          return await response.body();
        } catch (error) {
          if (!/No resource with given identifier|navigated away/u.test(String(error?.message)))
            throw error;
          const again = await context.request.get(response.url());
          assert.equal(again.status(), 200, `connected asset ${url.pathname} fetched again`);
          return await again.body();
        }
      };

      const capture = (async () => {
        assert.equal(response.status(), 200, `connected asset ${url.pathname} loaded`);
        const sha256 = verifyServedBundle(url.pathname, await readAssetBody(), builtBundles);
        const hashes = observed.get(url.pathname) ?? new Set();
        hashes.add(sha256);
        observed.set(url.pathname, hashes);
      })().catch((error) => failures.push(error));
      pending.push(capture);
    });
  });

  return async () => {
    await Promise.all(pending);
    if (failures.length > 0)
      throw new AggregateError(failures, "A connected bundle failed build verification");
    return [...observed.entries()]
      .flatMap(([pathname, hashes]) => [...hashes].map((sha256) => ({ path: pathname, sha256 })))
      .sort((left, right) => left.path.localeCompare(right.path));
  };
}

async function checkStartRoute(page, endpoint, scriptRequests, brand) {
  await page.goto(new URL("/start", endpoint).href);
  await page.getByLabel("Issuer name", { exact: true }).waitFor();
  assert.ok(scriptRequests.some((path) => /connected-assets\/StartRun-[^/]+\.js$/u.test(path)));
  assert.ok(
    !scriptRequests.some((path) => /connected-assets\/ReportLibrary-[^/]+\.js$/u.test(path)),
  );
  assert.ok(!scriptRequests.some((path) => /\/assets\/index-[^/]+\.js$/u.test(path)));
  const startMotion = await checkMotionProof(page);
  scriptRequests.length = 0;
  await page.goto(endpoint);
  const brands = await page.evaluate(() =>
    navigator.userAgentData?.brands.map(({ brand }) => brand),
  );
  assert.ok(
    (brands ?? []).includes(brand),
    `Expected branded ${brand}, received ${String(brands)}`,
  );
  return startMotion;
}

async function waitForFinishedRun(page, endpoint, workspace, channel, run) {
  const open = page.getByRole("link", { name: "Open report", exact: true });
  const stopped = page
    .getByRole("status")
    .filter({ hasText: /^(Failed|Capped|Rejected|Interrupted)$/u });
  await open.or(stopped).waitFor({ timeout: 60000 });
  const state = await page.request.get(new URL(`/api/runs/${run}`, endpoint).href, {
    maxRedirects: 0,
  });
  assert.equal(state.status(), 200);
  const completed = await state.json();
  assert.equal(completed.status, "finished", completed.reason ?? "The run did not finish.");
  await checkActivity(page, channel);
  await checkRateMethod(workspace, run);
  return open;
}

// The proof's call has an authored lead: an open headline with its paragraph visible beneath, no
// <details> (docs/rulings/2026-12-08-shaped-credit-narrative.md, D-34 amended).
async function checkLedCall(report) {
  const call = report.getByRole("region", { name: "The call" });
  const lead = call.getByText("One item was observed", { exact: true }).first();
  await lead.waitFor();
  const body = call
    .getByText("The synthetic issuer shows one observed item.", { exact: false })
    .first();
  await body.waitFor();
  assert.equal(await lead.evaluate((el) => el.closest("details") === null), true);
  assert.equal(await body.evaluate((el) => el.closest("details") === null), true);
}

async function checkFinishedReport(page, open, scriptRequests, channel, run) {
  await checkNoReview(page, open);
  await page.waitForURL((url) => url.pathname === `/report/${run}`);
  await page.getByRole("heading", { name: "Overview" }).waitFor();
  assert.ok(
    scriptRequests.some((path) => /connected-assets\/ReportLibrary-[^/]+\.js$/u.test(path)),
  );
  const report = page.locator("main");
  await report.getByText("Full credit assessment", { exact: true }).waitFor();
  await report.getByText("As of 31 Mar 2025", { exact: true }).waitFor();
  await checkLedCall(report);
  await page.reload();
  await checkLedCall(report);
  await page.screenshot({
    path: path.join(artifacts, `${channel}-finished-report.png`),
    fullPage: true,
  });
  await checkCompanyBand(report, channel);
  if (!desktopOnly) await checkOverviewMobile(report, page, channel);
  await checkOverviewTrace(report, page);
  await report
    .getByRole("region", { name: "Downside scenarios", exact: true })
    .getByText(
      "Cost and rate shock: EBITDA decline 20%, cash interest increase 5%, of which already scheduled 0%.",
    )
    .waitFor();
  // S3-T2 (G-31) moved the run-chart tables to Evidence > Audit; "#forecast/run-charts" focuses
  // nothing now, so the proof opens the Audit tab through the report navigation.
  await report
    .getByRole("navigation", { name: "Report sections" })
    .getByRole("link", { name: "Evidence", exact: true })
    .click();
  await report
    .getByRole("navigation", { name: "Evidence sections" })
    .getByRole("link", { name: "Audit", exact: true })
    .click();
  await page.waitForURL((url) => url.hash === "#evidence/audit");
  await report.getByRole("region", { name: "Chart tables from this run", exact: true }).waitFor();
  // G-31 removed the "forecast-run-charts" element the focus check read; nothing in the app
  // focuses the Evidence tables (ReportLibrary.place.test.tsx:155), so the region's presence is checked.
  await report.getByRole("link", { name: "Overview", exact: true }).click();
  await checkCalendar(report, artifacts, channel, page);
  await checkCharts(report, artifacts, channel, page, run);
  return report;
}

async function checkPublishedRun({
  context,
  page,
  report,
  endpoint,
  run,
  publicationRequests,
  workspace,
  channel,
}) {
  // Redo spec §5: the download link is in Audit's Handoffs table.
  await report
    .getByRole("navigation", { name: "Evidence sections" })
    .getByRole("link", { name: "Audit", exact: true })
    .click();
  await openAudit(report);
  const download = report
    .getByRole("region", { name: "Handoffs", exact: true })
    .getByRole("link", { name: "Download Fundamental credit", exact: true });
  await download.waitFor();
  const [file] = await Promise.all([page.waitForEvent("download"), download.click()]);
  assert.equal(file.suggestedFilename(), "CP-2.md");
  const retired = await page.request.get(new URL("/library/index.html", endpoint).href, {
    maxRedirects: 0,
  });
  assert.equal(retired.status(), 308);
  assert.equal(retired.headers().location, "/");
  const oldScript = await page.request.get(new URL("/library/views.js", endpoint).href);
  assert.equal(oldScript.status(), 404);
  const bytes = await readFile(await file.path());
  assert.match(bytes.toString("utf8"), /The synthetic issuer shows one observed item\./u);
  const publication = await page.request.get(new URL("/connected/snapshot", endpoint).href, {
    maxRedirects: 0,
  });
  await checkChangesTrace(context, endpoint, run);
  await checkParallelRun(context, endpoint, workspace, channel);
  await checkCompactLibrary(page, endpoint, run);
  await checkLibrarySearch(context, endpoint);
  assert.ok(publicationRequests.includes("/connected/library"));
  assert.ok(publicationRequests.includes(`/connected/snapshot?run=${encodeURIComponent(run)}`));
  assert.ok(!publicationRequests.includes("/connected/snapshot"));
  assert.equal(publication.status(), 200);
  const { workspace: publishedWorkspace } = await publication.json();
  const published = Object.values(publishedWorkspace.runs).find((item) => item.folder === run);
  assert.ok(published);
  assert.equal(Object.values(published.modules).filter((module) => module.default).length, 18);
  for (const added of ["CP-1B", "CP-1C", "CP-1D"]) assert.ok(published.modules[added].default);
  assert.ok(published.modules["CP-NEWS"].default);
  assert.ok(published.modules["CP-2D"].default);
  assert.ok(published.modules["CP-3C"].default);
  const designated = publishedWorkspace.outputs[published.modules["CP-2"].default];
  assert.equal(createHash("sha256").update(bytes).digest("hex"), designated.sha256);
  assert.equal(new URL(page.url()).pathname, `/report/${run}`);
}

function browserProofRecord({ channel, brand, browserVersion, run }) {
  const layout = desktopOnly
    ? {
        viewport: "desktop",
        downside: "downside break-point ranking and watch timing",
        forecast: "Desktop Forecast section jump",
        modules: [],
      }
    : {
        viewport: "desktop and mobile",
        downside: "downside break-point ranking, watch timing, and narrow layout",
        forecast:
          "Forecast section jumps, full mobile reading width, 44px traces and separated chart period labels",
        modules: ["module disclosure and first-section focus at 390px with 1023px/1024px layouts"],
      };
  return {
    ...provenance,
    browser: brand,
    version: browserVersion,
    run,
    viewport_scope: layout.viewport,
    screenshots: [
      "run-documents",
      "run-mobile",
      "paid-confirmation",
      "run-confirmation",
      "run-activity",
      "run-parallel",
      "run-hybrid-accepted",
      "run-causal-stop",
      "run-legacy-open-audit",
      "finished-report",
      "calendar",
      "debt-maturities",
      "downside",
      "rate-shocks",
      "instrument-quotes",
      "portfolio-limits",
      "revenue",
      "forecast",
      "forecast-mobile",
      "overview-mobile",
      "modules-mobile",
      "evidence",
      "evidence-record",
      "evidence-script-checks",
    ]
      .filter((view) => !desktopOnly || !view.endsWith("-mobile"))
      .map((view) => `${channel}-${view}.png`),
    checks: [
      "upload",
      "four-step intake, document drop zone and responsive readiness panel",
      "approved submission",
      "paid confirmation without USD figures and cancel without submission",
      "synthetic confirmation without USD figures and exactly one submission",
      "run activity without spend figures, module count, elapsed time and delivery feed",
      "run with no module limit shows four modules running, two finished, the rest waiting",
      "AK-8 hybrid responses show five analytical outputs and exact CP-5 response provenance",
      "AK-9 concurrent checker stop marks CP-1 and leaves CP-1A interrupted",
      "finished publication and retired library pages unavailable",
      "compact library index, repeated issuer searches and report-scoped browser requests",
      "Run loads only connected route bundles without the report reader or offline app",
      "route-based JavaScript loads only after navigation (run, library, and report chunks)",
      "connected JavaScript and CSS received across run, report, library and Coverage match the retained build manifest",
      "overview",
      "issuer calendar date precision and originating row",
      "figure and row trace keyboard focus restoration",
      "changes",
      "financial chart, table and source trace reload",
      "readiness and monitoring records with source traces",
      "downside case comparison with signed cash flow and explicit gap",
      layout.downside,
      "rate and currency shocks with zero and unreported hedge outcomes",
      "native completeness and rate sensitivity checks agreed",
      "dated instrument quotes, decision and recovery qualification",
      "selected workbook attestation, portfolio limits and proposal qualification",
      "forecast chart and model",
      layout.forecast,
      "conditional base-case qualification immediately precedes cases, scope expands and the all-case comparison remains visible",
      ...layout.modules,
      "chart source control visible on hover without a Highlight source icons switch",
      "shared Base and Downside case selection updates cash proxy and exact model values",
      "evidence bookmark retains identity after reorder and rejects old ordinal addresses",
      "forecast run figures and original module",
      "signed liquidity bridge and unfunded refinancing row",
      "report history",
      "evidence reload and handoff",
      "all three supplied source names and original hashes listed without open/download links",
      "exact Overview passage, module chart row and Forecast inputs",
      "Evidence Audit closed by default; run record metadata, module timings, synthetic responses and hashes",
      "CP-2E script checks match retained status, recomputed values and native counts",
      "paired Changes fixture links only to its matched handoff row",
    ],
  };
}

async function checkMotionProof(page) {
  const screen = await page.evaluate(async () => {
    const probe = window.__motionProbe;
    const { atRest, settled, frames, last } = await probe.sample(document.body, undefined, {
      markedOnly: true,
    });
    return { ...probe.diagnostics, atRest, settled, frames, marked: last.length };
  });
  assert.deepEqual(screen.csp, []);
  assert.equal(screen.styleElementsAdded, 0);
  assert.ok(screen.settled, "Marked elements did not settle");
  assert.deepEqual(screen.atRest, []);
  await page.emulateMedia({ media: "print" });
  try {
    const print = await page.evaluate(() => {
      const resetRule = Array.from(document.styleSheets).some((sheet) =>
        Array.from(sheet.cssRules).some(
          (rule) =>
            rule instanceof CSSMediaRule &&
            rule.conditionText === "print" &&
            Array.from(rule.cssRules).some((style) => style.selectorText === "[data-motion]"),
        ),
      );
      return { resetRule, ...window.__motionProbe.printIssues(document.body) };
    });
    assert.equal(print.resetRule, true);
    assert.deepEqual(print.issues, []);
    if (screen.marked) assert.ok(print.printChecked, "No marked elements were present in print");
    return { screen, print };
  } finally {
    await page.emulateMedia({ media: "screen" });
  }
}

async function checkBrowserRun(context, service, workspace, channel, brand) {
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const { errors, publicationRequests, scriptRequests, standingResponses } =
    recordBrowserRequests(page);
  const startMotion = await checkStartRoute(page, service.endpoint, scriptRequests, brand);
  await checkPaidConfirmation(context, service.endpoint, channel, standingResponses);
  const run = await submit(page, channel);
  const open = await waitForFinishedRun(page, service.endpoint, workspace, channel, run);
  const report = await checkFinishedReport(page, open, scriptRequests, channel, run);
  const reportMotion = await checkMotionProof(page);
  await checkPublishedRun({
    context,
    page,
    report,
    endpoint: service.endpoint,
    run,
    publicationRequests,
    workspace,
    channel,
  });
  await page.screenshot({
    path: path.join(artifacts, `${channel}-evidence.png`),
    fullPage: true,
  });
  const beforeCoverage = publicationRequests.length;
  const coverage = await checkCoveragePage(page, service.endpoint, channel);
  const initialReads = publicationRequests
    .slice(beforeCoverage)
    .filter((url) => url === "/connected/coverage/meta" || url === "/connected/coverage/query");
  assert.deepEqual(
    initialReads,
    ["/connected/coverage/meta", "/connected/coverage/query"],
    "The cold Coverage route reads metadata once and sends one initial query",
  );
  const coverageMotion = await checkMotionProof(page);
  assert.deepEqual(errors, []);
  assert.deepEqual(
    standingResponses.filter((status) => status >= 500),
    [],
    "the standing portfolios service answered with a server error",
  );
  return {
    ...browserProofRecord({ channel, brand, browserVersion: context.browser().version(), run }),
    coverage: { ...coverage, initial_reads: initialReads },
    motion: { start: startMotion, report: reportMotion, coverage: coverageMotion },
  };
}

async function checkStartRunRepairs(page, endpoint, run, channel) {
  const shot = (name) =>
    page.screenshot({ path: path.join(artifacts, `${channel}-start-${name}.png`) });
  let reportsUnavailable = true;
  await page.route(new URL("/connected/reports", endpoint).href, (route) =>
    reportsUnavailable ? route.fulfill({ status: 503 }) : route.fallback(),
  );
  await page.goto(new URL("/runs", endpoint).href);
  const warning = page.getByRole("alert").filter({ hasText: "Completed runs could not be loaded" });
  await warning.waitFor();
  assert.equal(await page.getByText("No run in progress", { exact: true }).count(), 0);
  await shot("listing-unavailable");
  reportsUnavailable = false;
  const completed = page.getByRole("region", { name: "Completed", exact: true });
  const details = completed.getByRole("link", { name: "Run details", exact: true });
  await details.waitFor();
  assert.equal(await details.getAttribute("href"), `/run/${run}`);
  await warning.waitFor({ state: "hidden" });
  await shot("listing-recovered");
  await details.click();
  await page.getByRole("link", { name: "Use this run's inputs", exact: true }).click();
  await page.waitForURL((url) => url.pathname === "/start" && url.searchParams.get("from") === run);
  const date = page.getByLabel("As-of date", { exact: true });
  await date.waitFor();
  assert.equal(await date.inputValue(), "");
  const issuerName = page.getByLabel("Issuer name", { exact: true });
  await issuerName.waitFor();
  await shot("reused-inputs");
  const issuerBeforeReset = await issuerName.inputValue();
  assert.ok(issuerBeforeReset);
  const carriedFile = page.getByRole("button", {
    name: "Remove northbridge-filing.txt",
    exact: true,
  });
  const differentIssuer = page.getByRole("button", {
    name: "This is a different issuer",
    exact: true,
  });
  await carriedFile.waitFor();
  const editedIssuer = `${issuerBeforeReset} plc`;
  await issuerName.fill(editedIssuer);
  await answerDraftConfirmation(
    page,
    differentIssuer,
    /Start a draft for a different issuer/u,
    false,
  );
  assert.equal(await issuerName.inputValue(), editedIssuer);
  assert.equal(await carriedFile.count(), 1);
  await shot("issuer-name-reset-cancelled");

  await page.reload();
  await carriedFile.click();
  await carriedFile.waitFor({ state: "hidden" });
  await answerDraftConfirmation(
    page,
    differentIssuer,
    /Start a draft for a different issuer/u,
    false,
  );
  assert.equal(await issuerName.inputValue(), issuerBeforeReset);
  assert.equal(await carriedFile.count(), 0);
  await shot("carried-exclusion-reset-cancelled");

  await page.goto(new URL("/start", endpoint).href);
  await uploadRunDocuments(page);
  await date.fill("2025-06-30");
  const replace = page.getByRole("button", { name: "Use inputs from latest run", exact: true });
  await answerDraftConfirmation(page, replace, /Replace the current run inputs/u, false);
  assert.equal(await date.inputValue(), "2025-06-30");
  const documents = page.getByRole("list", { name: "Documents added", exact: true });
  assert.match(await documents.innerText(), /northbridge-filing.txt/u);
  await shot("replacement-cancelled");
  await answerDraftConfirmation(page, replace, /Replace the current run inputs/u, true);
  await differentIssuer.waitFor();
  assert.equal(await date.inputValue(), "");
  assert.match(await documents.innerText(), /northbridge-filing.txt/u);
  await answerDraftConfirmation(
    page,
    differentIssuer,
    /Start a draft for a different issuer/u,
    false,
  );
  assert.match(await documents.innerText(), /northbridge-filing.txt/u);
  await answerDraftConfirmation(
    page,
    differentIssuer,
    /Start a draft for a different issuer/u,
    true,
  );
  await replace.waitFor();
  assert.equal(await documents.count(), 0);
  await shot("issuer-reset");
}

async function checkAdvancedEdit(page, { captureStep, maxTurns }) {
  const review = page.getByRole("button", { name: "Review run", exact: true });
  const approval = page.getByRole("checkbox", { name: /^Approve: I have read this summary/u });
  await approval.check();
  const inputs = page.getByRole("button", { name: /^Everything Submit sends\b/u });
  await inputs.click();
  await page.getByRole("button", { name: "Edit model and modules", exact: true }).click();
  const turns = page.getByRole("spinbutton", { name: "Turns per module", exact: true });
  await turns.waitFor();
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-field") === "turns");
  await captureStep("advanced-edit");
  await turns.fill(String(maxTurns));
  const summary = response(page, /\/api\/submissions\/[^/]+\/summary$/u, "POST");
  await review.click();
  assert.equal((await summary).request().postDataJSON().max_turns, maxTurns);
  await approval.waitFor();
  assert.equal(await approval.isChecked(), false);
}

async function answerDraftConfirmation(page, button, expected, accept) {
  const answered = page.waitForEvent("dialog", { timeout: 10000 }).then(async (dialog) => {
    const message = dialog.message();
    await (accept ? dialog.accept() : dialog.dismiss());
    assert.match(message, expected);
  });
  await Promise.all([button.click(), answered]);
}

export async function checkCoverageWorkbench(page, workbench) {
  const table = workbench.getByRole("table", { name: "Monitor Summary Table", exact: true });
  await table.locator("tbody tr").first().waitFor();
  const rows = await table.locator("tbody tr").count();
  const rowheader = table.getByRole("rowheader").first();
  const opener = rowheader.getByRole("button", { name: /^Open details for / });
  const openerName = await opener.getAttribute("aria-label");
  const issuer = openerName?.replace(/^Open details for /, "");
  assert.ok(issuer?.trim(), "the first summary row names its issuer");
  // The proof's runs are published, so the issuer name links to its report.
  const href = await rowheader.getByRole("link").first().getAttribute("href");
  assert.ok(href?.startsWith("/report/"), `the first summary row links its report (href ${href})`);
  await opener.click();
  await page
    .getByRole("dialog", { name: "Issuer inspector", exact: true })
    .getByRole("heading", { name: issuer.trim(), exact: true })
    .waitFor();
  return { rows, issuer: issuer.trim() };
}

async function checkCoveragePage(page, endpoint, channel) {
  const [metaResult, queryResult] = await Promise.all([
    response(page, /\/connected\/coverage\/meta$/u, "GET"),
    response(page, /\/connected\/coverage\/query$/u, "POST"),
    page.goto(new URL("/coverage", endpoint).href),
  ]);
  await page.getByRole("heading", { name: "Coverage", exact: true }).waitFor();
  const workbench = page.getByRole("region", { name: "Coverage workbench", exact: true });
  assert.equal(metaResult.status(), 200, "Coverage metadata responds successfully");
  assert.equal(queryResult.status(), 200, "Coverage query responds successfully");
  const { data: meta, snapshotRevision } = await metaResult.json();
  const { data } = await queryResult.json();
  assert.equal(
    queryResult.request().postDataJSON().snapshotRevision,
    snapshotRevision,
    "The initial query uses the revision returned by Coverage metadata",
  );
  const manifestResponse = await page.request.get(
    new URL("/connected-assets/source-provenance.json", endpoint).href,
  );
  assert.equal(manifestResponse.status(), 200, "built app source manifest is served with the app");
  const manifest = await manifestResponse.json();
  assertManifestMatches(manifest, retainedBuildManifest);
  assert.equal(manifest.source_sha256, provenance.source_tree_sha256);
  assert.equal(manifest.git_commit, provenance.source_git_commit);
  assert.equal(manifest.git_tree, provenance.source_git_tree);
  assert.ok(Object.keys(manifest.built_bundles).some((bundle) => bundle.endsWith(".js")));
  const outcome = {
    issuers: meta.totalCount,
    source_manifest: manifest,
  };
  if (data.rows.length === 0) {
    const empty =
      meta.totalCount === 0 ? "No published runs yet" : "No issuers match current filters";
    await workbench.getByText(empty, { exact: true }).waitFor();
    outcome.state = "empty";
  } else {
    const { rows, issuer } = await checkCoverageWorkbench(page, workbench);
    outcome.monitor_rows = rows;
    outcome.inspector_heading = issuer;
    outcome.state = "workbench";
  }
  await page.screenshot({ path: path.join(artifacts, `${channel}-coverage.png`), fullPage: true });
  return outcome;
}

function launchBrowser(channel, envName, proxy) {
  const executablePath = process.env[envName];
  return chromium.launch({
    ...(executablePath === undefined ? { channel } : { executablePath }),
    proxy,
  });
}

export async function withProofResources(t, fn) {
  const resources = new AsyncDisposableStack();
  let disposal;
  const dispose = () => {
    disposal ??= resources.disposeAsync();
    return disposal;
  };
  t.after(dispose);
  try {
    return await fn(resources);
  } finally {
    await dispose();
  }
}

const browserCases = runAsScript
  ? [
      ["chrome", "Google Chrome", "CHROME_PATH"],
      ["msedge", "Microsoft Edge", "EDGE_PATH"],
    ].filter(([channel]) => selectedBrowsers.includes(channel))
  : [];
for (const [channel, brand, envName] of browserCases) {
  // The first browser start on a fresh runner can take over a minute; pay it here, on its own
  // limit, so the report test below times only the workflow.
  test(`${brand} first start`, { timeout: 120000 }, async () => {
    await using resources = new AsyncDisposableStack();
    const proxy = await createOfflineProxy();
    resources.defer(() => proxy.close());
    const launchStarted = performance.now();
    const browser = await launchBrowser(channel, envName, proxy.settings);
    resources.defer(() => browser.close());
    const launchMs = Math.round(performance.now() - launchStarted);
    const context = await browser.newContext({ serviceWorkers: "block" });
    resources.defer(() => context.close());
    const guard = await installOfflineGuard(context);
    const pageStarted = performance.now();
    const page = await context.newPage();
    await page.goto("about:blank");
    const pageMs = Math.round(performance.now() - pageStarted);
    guard.assertOffline();
    await writeFile(
      path.join(artifacts, `${channel}-first-start.json`),
      JSON.stringify({ browser: brand, version: browser.version(), launchMs, pageMs }, null, 2) +
        "\n",
    );
    console.log(`${brand} first start: launch ${launchMs} ms, first page ${pageMs} ms`);
  });
  test(
    `${brand} uploads, submits and opens a finished connected report`,
    { timeout: 120000 },
    async () => {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      let service;
      let browser;
      let record;
      let context;
      let guard;
      let proxy;
      let proofError;
      try {
        service = await startService(workspace);
        proxy = await createOfflineProxy();
        browser = await launchBrowser(channel, envName, proxy.settings);
        context = await browser.newContext({ serviceWorkers: "block" });
        await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
        guard = await installOfflineGuard(context);
        const connectedAssets = observeConnectedAssets(
          context,
          service.endpoint,
          retainedBuildManifest.built_bundles,
        );
        const blank = await context.newPage();
        await blank.goto("about:blank");
        await writeFile(
          path.join(artifacts, `${channel}-blank-offline.json`),
          JSON.stringify(
            {
              url: blank.url(),
              non_loopback_requests: guard.attempts.length,
              proxy_blocks: [...proxy.attempts],
            },
            null,
            2,
          ) + "\n",
        );
        await blank.close();
        record = await checkBrowserRun(context, service, workspace, channel, brand);
        record.connected_assets = await connectedAssets();
        for (const routeBundle of ["StartRun-", "ReportLibrary-", "Coverage-"])
          assert.ok(
            record.connected_assets.some((asset) => asset.path.includes(routeBundle)),
            `the browser loaded the ${routeBundle} route bundle`,
          );
        assert.ok(record.connected_assets.some((asset) => asset.path.endsWith(".css")));
      } catch (error) {
        if (service !== undefined) console.error(service.stderr());
        await cp(path.join(workspace, "_engine", "logs"), path.join(artifacts, `${channel}-logs`), {
          recursive: true,
        }).catch((copyError) => {
          if (copyError.code !== "ENOENT") console.error(copyError);
        });
        proofError = error;
      } finally {
        await context?.close();
        await browser?.close();
        await proxy?.close();
        if (guard) {
          await writeFile(
            path.join(artifacts, `${channel}-offline.json`),
            JSON.stringify(
              {
                non_loopback_requests: guard.attempts.length,
                attempts: guard.attempts,
                proxy_blocks: proxy.attempts,
              },
              null,
              2,
            ) + "\n",
          );
        }
        await service?.stop();
        await rm(workspace, { recursive: true, force: true });
      }
      try {
        guard?.assertOffline();
      } catch (error) {
        if (proofError)
          throw new AggregateError([proofError, error], "Proof and offline guard failed");
        throw error;
      }
      if (proofError) throw proofError;
      record.offline = {
        non_loopback_requests: guard.attempts.length,
        browser_proxy_blocks: proxy.attempts.length,
      };
      await writeFile(
        path.join(artifacts, `${channel}.json`),
        JSON.stringify(record, null, 2) + "\n",
      );
      browserProofs.push(record);
      console.log(`${brand} ${record.version} completed run ${record.run}`);
    },
  );
  test(`${brand} S1 selection marker proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    let record;
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const { endpoint } = service;
      const connectedAssets = observeConnectedAssets(
        context,
        endpoint,
        retainedBuildManifest.built_bundles,
      );
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(endpoint);
      const setupChannel = `${channel}-s1-setup`;
      const run = await submit(page, setupChannel);
      await waitForFinishedRun(page, endpoint, workspace, setupChannel, run);
      await page.close();
      const s1 = await checkMotionS1(context, { endpoint, run, artifacts, channel });
      guard.assertOffline();
      record = {
        ...provenance,
        browser: brand,
        version: browser.version(),
        run,
        connected_assets: await connectedAssets(),
        s1,
      };
    } finally {
      await resources.disposeAsync();
    }
    await writeFile(
      path.join(artifacts, `${channel}-s1.json`),
      JSON.stringify(record, null, 2) + "\n",
    );
    s1Proofs.push(record);
  });
  test(`${brand} S2 run toggle proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const { endpoint } = service;
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(endpoint);
      const setupChannel = `${channel}-s2-setup`;
      const run = await submit(page, setupChannel);
      await waitForFinishedRun(page, endpoint, workspace, setupChannel, run);
      await page.close();
      const s2 = await checkMotionS2(context, { endpoint, run, artifacts, channel });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s2.json`),
        JSON.stringify(
          { ...provenance, browser: brand, version: browser.version(), run, s2 },
          null,
          2,
        ) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  async function expandingProof(slice, check) {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(service.endpoint);
      const setupChannel = `${channel}-${slice}`;
      const run = await submit(page, setupChannel);
      await waitForFinishedRun(page, service.endpoint, workspace, setupChannel, run);
      await page.close();
      const result = await check({
        context,
        endpoint: service.endpoint,
        run,
        artifacts,
        channel,
      });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${setupChannel}.json`),
        JSON.stringify({ run, [slice]: result }, null, 2) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  }
  test(`${brand} S3a expanding proof`, { timeout: 300000 }, () =>
    expandingProof("s3a", checkS3aMotion),
  );
  test(`${brand} S5b visuals and workbench expanding proof`, { timeout: 300000 }, () =>
    expandingProof("s5b", checkMotionS5b),
  );
  test(`${brand} S4 leads and overview expanding proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const { endpoint } = service;
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(endpoint);
      const run = await submit(page, `${channel}-s4`);
      await waitForFinishedRun(page, endpoint, workspace, `${channel}-s4`, run);
      await page.close();
      const s4 = await checkMotionS4({ context, endpoint, run, artifacts, channel });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s4.json`),
        JSON.stringify(
          { ...provenance, browser: brand, version: browser.version(), run, s4 },
          null,
          2,
        ) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} S14 charts and tiles proof`, { timeout: 300000 }, (t) =>
    withProofResources(t, async (resources) => {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(service.endpoint);
      const run = await submit(page, `${channel}-s14`);
      await waitForFinishedRun(page, service.endpoint, workspace, `${channel}-s14`, run);
      await page.close();
      const s14 = await checkMotionS14(context, {
        endpoint: service.endpoint,
        run,
        artifacts,
        channel,
      });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s14.json`),
        JSON.stringify({ run, s14 }, null, 2) + "\n",
      );
    }),
  );
  test(`${brand} S7b toast and audit records exits proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      const { endpoint } = service;
      await page.goto(endpoint);
      const setupChannel = `${channel}-s7b-setup`;
      const run = await submit(page, setupChannel);
      await waitForFinishedRun(page, endpoint, workspace, setupChannel, run);
      await page.close();
      const s7b = await checkMotionS7b({ context, endpoint, run, artifacts, channel });
      guard.assertOffline();
      const record = { ...provenance, browser: brand, version: browser.version(), run, s7b };
      await writeFile(
        path.join(artifacts, `${channel}-s7b.json`),
        JSON.stringify(record, null, 2) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} S15 reading progress and edge fade proof`, { timeout: 300000 }, (t) =>
    withProofResources(t, async (resources) => {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const { endpoint } = service;
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(endpoint);
      const setupChannel = `${channel}-s15-setup`;
      const run = await submit(page, setupChannel);
      await waitForFinishedRun(page, endpoint, workspace, setupChannel, run);
      await page.close();
      const s15 = await checkMotionS15(context, { endpoint, run });
      guard.assertOffline();
      const record = { ...provenance, browser: brand, version: browser.version(), run, s15 };
      await writeFile(
        path.join(artifacts, `${channel}-s15.json`),
        JSON.stringify(record, null, 2) + "\n",
      );
    }),
  );
  test(`${brand} S12a pinned issuers persistence proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const { endpoint } = service;
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(endpoint);
      const label = `${channel}-s12a-setup`;
      const run = await submit(page, label);
      await waitForFinishedRun(page, endpoint, workspace, label, run);
      await page.close();
      const s12a = await checkMotionS12a(context, { endpoint, run });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s12a.json`),
        JSON.stringify(
          { ...provenance, browser: brand, version: browser.version(), run, s12a },
          null,
          2,
        ) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} IQ slice 0 journey proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const service = await startIqService(resources);
      const capture = (page, step) =>
        page.screenshot({
          path: path.join(artifacts, `${channel}-iq-s0-${step}.png`),
          animations: "disabled",
        });
      const iqS0 = await checkIqSlice0(browser, service, { artifacts: { capture } });
      await writeFile(
        path.join(artifacts, `${channel}-iq-s0.json`),
        JSON.stringify(
          { ...provenance, browser: brand, version: browser.version(), ...base, iqS0 },
          null,
          2,
        ) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} S7 to-review proof`, { timeout: 300000 }, async () => {
    await using resources = new AsyncDisposableStack();
    const workspace = await mkdtemp(path.join("/tmp", "coc-"));
    resources.defer(() => rm(workspace, { recursive: true, force: true }));
    const overlay = path.join(project, "proof", "handoffs-s7-review.json");
    const service = await startService(workspace, { CREDIT_OS_PROOF_HANDOFF_OVERLAY: overlay });
    resources.defer(() => service.stop());
    const proxy = await createOfflineProxy();
    resources.defer(() => proxy.close());
    const browser = await launchBrowser(channel, envName, proxy.settings);
    resources.defer(() => browser.close());
    const context = await browser.newContext({ serviceWorkers: "block" });
    const guard = await installOfflineGuard(context);
    const page = await context.newPage();
    await page.goto(service.endpoint);
    const run = await submit(page, `${channel}-s7`);
    await waitForFinishedRun(page, service.endpoint, workspace, `${channel}-s7`, run);
    const rec = await checkS7Review(context, service.endpoint, run, `${artifacts}/${channel}`);
    guard.assertOffline();
    await writeFile(path.join(artifacts, `${channel}-s7.json`), JSON.stringify({ run, rec }));
  });
  test(`${brand} QA S8a status and call proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const variant = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coh-"),
      );
      resources.defer(() => rm(variant, { recursive: true, force: true }));
      await writeS8aVariant(project, variant);
      const previous = process.env.CREDIT_OS_PROOF_HANDOFFS;
      resources.defer(() => {
        if (previous === undefined) delete process.env.CREDIT_OS_PROOF_HANDOFFS;
        else process.env.CREDIT_OS_PROOF_HANDOFFS = previous;
      });
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const result = [];
      for (const withheld of [false, true]) {
        const workspace = await mkdtemp(
          path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
        );
        resources.defer(() => rm(workspace, { recursive: true, force: true }));
        if (withheld) process.env.CREDIT_OS_PROOF_HANDOFFS = variant;
        else delete process.env.CREDIT_OS_PROOF_HANDOFFS;
        const service = await startService(workspace);
        resources.defer(() => service.stop());
        const context = await browser.newContext({ serviceWorkers: "block", deviceScaleFactor: 2 });
        resources.defer(() => context.close());
        const guard = await installOfflineGuard(context);
        const page = await context.newPage();
        page.setDefaultTimeout(15000);
        await page.goto(service.endpoint);
        const label = `${channel}-qa-s8a-${withheld ? "withheld" : "written"}`;
        const run = await submit(page, label);
        await waitForFinishedRun(page, service.endpoint, workspace, label, run);
        await page.close();
        result.push(
          await checkCall({
            context,
            endpoint: service.endpoint,
            workspace,
            run,
            artifacts,
            channel,
            variant: withheld,
          }),
        );
        guard.assertOffline();
      }
      await writeRecord({
        artifacts,
        channel,
        base: process.env.QA_PROOF_BASE ?? "",
        browser,
        result,
      });
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} QA S8b delivery proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const variant = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coh-"),
      );
      resources.defer(() => rm(variant, { recursive: true, force: true }));
      await writeS8bVariant(project, variant);
      process.env.CREDIT_OS_PROOF_HANDOFFS = variant;
      resources.defer(() => delete process.env.CREDIT_OS_PROOF_HANDOFFS);
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block", deviceScaleFactor: 2 });
      resources.defer(() => context.close());
      const guard = await installOfflineGuard(context);
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(service.endpoint);
      const run = await submit(page, `${channel}-qa-s8b`);
      await waitForFinishedRun(page, service.endpoint, workspace, `${channel}-qa-s8b`, run);
      await page.close();
      await checkQaS8b({
        context,
        browser,
        endpoint: service.endpoint,
        run,
        artifacts,
        channel,
        project,
      });
      guard.assertOffline();
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} QA S8c delivered scope proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block", deviceScaleFactor: 2 });
      resources.defer(() => context.close());
      const guard = await installOfflineGuard(context);
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(service.endpoint);
      const run = await submit(page, `${channel}-qa-s8c`);
      await waitForFinishedRun(page, service.endpoint, workspace, `${channel}-qa-s8c`, run);
      await page.close();
      await checkQaS8c({
        context,
        endpoint: service.endpoint,
        workspace,
        run,
        artifacts,
        channel,
        base: process.env.QA_PROOF_BASE ?? "",
      });
      guard.assertOffline();
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} S9a screener div-grid proof`, { timeout: 300000 }, () =>
    checkMotionWithFinishedRun(channel, envName, "s9a", checkMotionS9a),
  );
  test(`${brand} S7a drawer exits proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      const guard = await installOfflineGuard(context);
      const { endpoint } = service;
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(endpoint);
      const setupChannel = `${channel}-s7a`;
      const run = await submit(page, setupChannel);
      await waitForFinishedRun(page, endpoint, workspace, setupChannel, run);
      await page.close();
      const s7a = await checkMotionS7a({ context, endpoint, run, artifacts, channel });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s7a.json`),
        JSON.stringify(
          { ...provenance, browser: brand, version: browser.version(), run, s7a },
          null,
          2,
        ) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} S16a cross-fade proof`, { timeout: 300000 }, () =>
    checkSignalS16a(() => launchBrowser(channel, envName), artifacts, channel),
  );
  test(`${brand} S16b Signal feed arrivals proof`, { timeout: 300000 }, () =>
    checkMotionS16b(() => launchBrowser(channel, envName), artifacts, channel),
  );
  test(`${brand} S5a settings and start expanding proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const s5a = await checkMotionS5a({ context, endpoint: service.endpoint });
      await checkDesignGrillS2({ context, endpoint: service.endpoint, artifacts, channel });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s5a.json`),
        JSON.stringify(
          { ...provenance, browser: brand, version: browser.version(), s5a },
          null,
          2,
        ) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} S3b report expanding proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(service.endpoint);
      const run = await submit(page, `${channel}-s3b`);
      await waitForFinishedRun(page, service.endpoint, workspace, `${channel}-s3b`, run);
      await page.close();
      const s3b = await checkMotionS3b({
        context,
        endpoint: service.endpoint,
        run,
        artifacts,
        channel,
      });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s3b.json`),
        JSON.stringify({ run, s3b }, null, 2) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} S13 highlights proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      const guard = await installOfflineGuard(context);
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      await page.goto(service.endpoint);
      const run = await submit(page, `${channel}-s13`);
      await waitForFinishedRun(page, service.endpoint, workspace, `${channel}-s13`, run);
      await page.close();
      const s13 = await checkMotionS13({
        context,
        endpoint: service.endpoint,
        run,
        artifacts,
        channel,
      });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s13.json`),
        JSON.stringify({ run, s13 }, null, 2) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} S6 Coverage bar and chips proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
      const guard = await installOfflineGuard(context);
      const s6 = await checkMotionS6(context, { endpoint: service.endpoint, artifacts, channel });
      await checkDesignGrillS6a(context, { endpoint: service.endpoint, artifacts, channel });
      await checkDesignGrillS5(context, { endpoint: service.endpoint, artifacts, channel });
      await checkDesignGrillS3b(context, { endpoint: service.endpoint, artifacts, channel });
      await checkDesignGrillS4({ context, endpoint: service.endpoint, artifacts, channel });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-s6.json`),
        JSON.stringify({ ...provenance, browser: brand, version: browser.version(), s6 }, null, 2) +
          "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  for (const surface of ["issuers", "evidence"]) {
    test(`${brand} U12 Library ${surface} names`, { timeout: 180000 }, async () => {
      await using resources = new AsyncDisposableStack();
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "u12-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      const guard = await installOfflineGuard(context);
      await checkLibraryNames({ context, endpoint: service.endpoint, artifacts, channel, surface });
      guard.assertOffline();
    });
  }

  test(`${brand} Start Run repair walkthrough`, { timeout: 180000 }, async () => {
    await using resources = new AsyncDisposableStack();
    const workspace = await mkdtemp(
      path.join(process.platform === "win32" ? artifacts : "/tmp", "sr-"),
    );
    resources.defer(() => rm(workspace, { recursive: true, force: true }));
    const service = await startService(workspace);
    resources.defer(() => service.stop());
    const proxy = await createOfflineProxy();
    resources.defer(() => proxy.close());
    const browser = await launchBrowser(channel, envName, proxy.settings);
    resources.defer(() => browser.close());
    const context = await browser.newContext({
      serviceWorkers: "block",
      viewport: { width: 1440, height: 950 },
    });
    resources.defer(() => context.close());
    const guard = await installOfflineGuard(context);
    await context.addInitScript(() => localStorage.setItem("credit-os:theme", "light"));
    const page = await context.newPage();
    const captureStep = (name) =>
      page.screenshot({ path: path.join(artifacts, `${channel}-start-${name}.png`) });
    await page.goto(service.endpoint);
    await page.locator('html[data-theme="light"]').waitFor();
    await page
      .locator("main footer")
      .getByRole("link", { name: "Start run", exact: true })
      .waitFor();
    await captureStep("fresh-library");
    const run = await submit(page, channel, false, { captureStep, maxTurns: 23 });
    const open = await waitForFinishedRun(page, service.endpoint, workspace, channel, run);
    const reportUrl = await open.getAttribute("href");
    assert.equal(reportUrl, `/report/${run}`);
    await open.click();
    await page.waitForURL(new URL(reportUrl, service.endpoint).href);
    await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    await captureStep("finished-report");
    await checkStartRunRepairs(await context.newPage(), service.endpoint, run, channel);
    guard.assertOffline();
    await writeFile(
      path.join(artifacts, `${channel}-start-run-walkthrough.json`),
      JSON.stringify({ ...provenance, version: browser.version(), run, offline: true }, null, 2) +
        "\n",
    );
  });
  test(`${brand} design-grill S6b provenance and expand proof`, { timeout: 300000 }, () =>
    checkMotionWithFinishedRun(channel, envName, "dg-s6b", checkDesignGrillS6b),
  );
  test(`${brand} DG S3a-1a Start run no-prices proof`, { timeout: 300000 }, async () => {
    const resources = new AsyncDisposableStack();
    try {
      const workspace = await mkdtemp(
        path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
      );
      resources.defer(() => rm(workspace, { recursive: true, force: true }));
      const service = await startService(workspace);
      resources.defer(() => service.stop());
      const proxy = await createOfflineProxy();
      resources.defer(() => proxy.close());
      const browser = await launchBrowser(channel, envName, proxy.settings);
      resources.defer(() => browser.close());
      const context = await browser.newContext({ serviceWorkers: "block" });
      resources.defer(() => context.close());
      const guard = await installOfflineGuard(context);
      const dgS3a1a = await checkDesignGrillS3a1a({
        context,
        endpoint: service.endpoint,
        artifacts,
        channel,
      });
      const customPicker = await checkDesignGrillCustomPicker({
        context,
        endpoint: service.endpoint,
        artifacts,
        channel,
      });
      guard.assertOffline();
      await writeFile(
        path.join(artifacts, `${channel}-dg-s3a1a.json`),
        JSON.stringify(
          { ...provenance, browser: brand, version: browser.version(), dgS3a1a, customPicker },
          null,
          2,
        ) + "\n",
      );
    } finally {
      await resources.disposeAsync();
    }
  });
  test(`${brand} DG S3a-1b Run progress and Record no-prices proof`, { timeout: 300000 }, () =>
    checkMotionWithFinishedRun(channel, envName, "dg-s3a1b", checkDesignGrillS3a1b),
  );
  test(`${brand} DG-S1 trends proof`, { timeout: 300000 }, () =>
    checkMotionWithFinishedRun(channel, envName, "dg-s1", checkDesignGrillS1),
  );
  test(`${brand} DG S3a-2 Purpose cards and ops no-prices proof`, { timeout: 300000 }, () =>
    checkMotionWithFinishedRun(channel, envName, "dg-s3a2", checkDesignGrillS3a2),
  );
}

async function checkMotionWithFinishedRun(channel, envName, slice, check) {
  const resources = new AsyncDisposableStack();
  try {
    const workspace = await mkdtemp(
      path.join(process.platform === "win32" ? artifacts : "/tmp", "coc-"),
    );
    resources.defer(() => rm(workspace, { recursive: true, force: true }));
    const service = await startService(workspace);
    resources.defer(() => service.stop());
    const proxy = await createOfflineProxy();
    resources.defer(() => proxy.close());
    const browser = await launchBrowser(channel, envName, proxy.settings);
    resources.defer(() => browser.close());
    const context = await browser.newContext({ serviceWorkers: "block" });
    resources.defer(() => context.close());
    await context.addInitScript(`(${installProbe})(${animationCounts}, ${motionState});`);
    const guard = await installOfflineGuard(context);
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    await page.goto(service.endpoint);
    const label = `${channel}-${slice}`;
    const run = await submit(page, label);
    await waitForFinishedRun(page, service.endpoint, workspace, label, run);
    await page.close();
    const proof = await check({ context, endpoint: service.endpoint, run, artifacts, channel });
    guard.assertOffline();
    await writeFile(
      path.join(artifacts, `${label}.json`),
      JSON.stringify({ run, [slice]: proof }, null, 2) + "\n",
    );
  } finally {
    await resources.disposeAsync();
  }
}
