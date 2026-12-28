import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";
import { chromium } from "playwright";
import { proofRevision } from "./iq-proof-harness.mjs";
import { park } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";
import { assertManifestMatches, builtBundleHashes } from "./source-provenance.mjs";

const project = path.resolve(import.meta.dirname, "../..");
const python = path.join(project, ".venv/bin/python");
const dimensions = ["1440x900", "1360x768", "1280x800", "1024x768"];
const roles = ["author", "reader", "outside", "admin"];
const notes = "/connected/iq/notes";
const title = "Acme refinancing outlook";
const prose = "The refinancing spread is 340 bps. Maturities remain staggered.";
const manual = "No external live market feeds configured — use What changed for manual comparison.";
const hold =
  "Publication is on hold until an owner-signed publication policy and activation record apply.";
const recall = "Offline copies cannot be recalled after withdrawal or access revocation.";
const replacement = "Executed TRANCHE-A terms replace the preliminary basis.";
const reason = "The wider observation does not change the core view.";
const claim = "tranche-a-basis";
const files = ["tranche-a-preliminary.pdf", "tranche-a-executed.pdf"];
const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const text = (scope, value) => scope.getByText(value, { exact: true });
const heading = (page, name) => page.getByRole("heading", { name, exact: true });
const basis = (page) => page.getByRole("region", { name: "Document basis", exact: true });
const reviews = (page) => page.getByRole("region", { name: "Edition reviews", exact: true });
const row = (panel, label) => panel.getByRole("listitem").filter({ has: text(panel, label) });
const digest = (bytes) => createHash("sha256").update(bytes).digest("hex");
const safeId = (id) => Number.isSafeInteger(id) && id > 0;

async function startSeed(resources, revision, held = false) {
  const workspace = await mkdtemp(path.join(tmpdir(), "iq-40e-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const args = [path.join(import.meta.dirname, "iq-proof-p4-w3-40e-seed.py"), workspace, revision];
  if (held) args.push("--held");
  const env = { PATH: process.env.PATH, PYTHONPATH: `${project}:${project}/src` };
  const child = spawn(python, args, { cwd: project, env, stdio: ["ignore", "pipe", "inherit"] });
  const exited = once(child, "close");
  resources.defer(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill();
    const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
    await exited.finally(() => clearTimeout(timer));
  });
  const lines = createInterface({ input: child.stdout });
  try {
    const [line] = await Promise.race([
      once(lines, "line", { signal: AbortSignal.timeout(90_000) }),
      exited.then(([code]) => {
        throw new Error(`40E seed exited during startup (${code})`);
      }),
    ]);
    let seed;
    try {
      seed = JSON.parse(line);
    } catch {
      throw new Error("Invalid 40E seed announcement");
    }
    assert.ok(
      /^http:\/\/127\.0\.0\.1:\d+\/$/u.test(seed?.endpoint) &&
        roles.every((role) => /^[\w-]{43}$/u.test(seed.tokens?.[role])) &&
        safeId(seed.note) &&
        safeId(seed.snapshotRevision) &&
        /^[a-f0-9]{64}$/u.test(seed.snapshotDigest) &&
        seed.docIds?.length === 2,
      "Invalid 40E seed metadata",
    );
    return { ...seed, workspace };
  } finally {
    lines.close();
    child.stdout.resume();
  }
}

async function actor(resources, browser, seed, viewport, role) {
  const context = await browser.newContext({ viewport, serviceWorkers: "block", offline: !role });
  resources.defer(() => context.close());
  const guard = await installOfflineGuard(context);
  if (role)
    await context.addCookies([
      { name: "credit_os_session", value: seed.tokens[role], url: seed.endpoint, httpOnly: true },
    ]);
  const page = await context.newPage();
  const errors = [];
  const expected = new Map();
  page.on("pageerror", () => errors.push("Unhandled page error"));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const status = expected.get(message.location().url);
    const networkError = /^Failed to load resource: .*status of (\d{3})\b/u.exec(message.text());
    if (!status || networkError?.[1] !== String(status)) errors.push("Unexpected console error");
  });
  return { context, page, errors, expected, guard };
}

const ihdr = [
  "import pathlib, struct, sys",
  "with pathlib.Path(sys.argv[1]).open('rb') as png:",
  "    header = png.read(24)",
  "assert header[:16] == b'\\x89PNG\\r\\n\\x1a\\n\\x00\\x00\\x00\\rIHDR'",
  "assert struct.unpack('>II', header[16:24]) == tuple(map(int, sys.argv[2:]))",
].join("\n");

function captures(directory, viewport, screenshots) {
  return async (page, name, anchor) => {
    await park(page);
    if (anchor) await anchor.scrollIntoViewIfNeeded();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name);
    const dimensions = [viewport.width, viewport.height].map(String);
    const filename = `${dimensions.join("x")}-${name}.png`;
    const destination = path.join(directory, filename);
    await page.screenshot({ path: destination, animations: "disabled", scale: "css" });
    execFileSync(python, ["-c", ihdr, destination, ...dimensions]);
    screenshots.push(filename);
  };
}

async function open(page, seed, noteId) {
  const query = noteId === null ? "mode=published" : `mode=note&noteId=${noteId}`;
  assert.equal((await page.goto(new URL(`/iq?${query}`, seed.endpoint)))?.status(), 200);
  await park(page);
}

async function post(context, seed, route, data) {
  const url = new URL(route, seed.endpoint);
  const response = await context.request.post(url.href, { data, headers: { Origin: url.origin } });
  assert.equal(response.status(), 200, route);
}

async function action(page, route, label, status = 200, scope = page) {
  const [reply] = await Promise.all([
    page.waitForResponse((res) => res.request().method() === "POST" && matches(res, route)),
    button(scope, label).click(),
  ]);
  assert.equal(reply.status(), status, label);
  return reply;
}

function matches(response, route) {
  const pathname = new URL(response.url()).pathname;
  return typeof route === "string" ? pathname === route : route.test(pathname);
}

async function pin(page, id, docId, stage) {
  await basis(page).getByLabel("Document to pin", { exact: true }).selectOption(docId);
  const reply = await action(page, `${notes}/${id}/doc-pins`, "Pin current basis");
  await text(basis(page), `TRANCHE-A ${stage} terms`).waitFor();
  return reply;
}

async function publish(page, id, status = 200) {
  const reply = await action(page, `${notes}/${id}/publish`, "Publish", status);
  if (status === 200) await heading(page, "Published edition").waitFor();
  return reply;
}

async function chooseReader(page) {
  const reader = page.getByRole("checkbox", { name: "Proof Reader", exact: true });
  if (!(await reader.isChecked())) await reader.check();
}

async function activeReviews(page) {
  await button(page, "Assess impact in note").click();
  await reviews(page).waitFor();
  return reviews(page);
}

async function evidenceLinks(page, seed, panel, shot) {
  for (const [index, name] of ["Preliminary document", "Executed document"].entries()) {
    const link = panel.getByRole("link", { name, exact: true });
    const route = `/report/P40E#evidence/sources/-/file-${index}`;
    assert.equal(await link.getAttribute("href"), route);
    await link.click();
    await page.waitForURL(new URL(route, seed.endpoint).href);
    const selected = page.locator(`#evidence-source-${index}[aria-current="true"]`);
    await text(selected, files[index]).waitFor();
    await shot(page, `evidence-${index}`, selected);
    await open(page, seed, seed.note);
    await activeReviews(page);
  }
}

async function openFromList(page, seed, count) {
  await open(page, seed, null);
  const edition = page.getByRole("listitem").filter({ has: text(page, count) });
  await heading(edition, title).waitFor();
  await button(edition, "Open edition").click();
  await heading(page, "Published edition").waitFor();
}

const disposition = (page, id, label, scope) =>
  action(page, new RegExp(`^${notes}/${id}/reviews/.+/disposition$`, "u"), label, 200, scope);

async function verifyOfflineEdition(author, offline, seed, shot) {
  const ack = author.getByRole("checkbox", { name: /offline HTML copies cannot be recalled/u });
  const downloadButton = button(author, "Download offline HTML");
  assert.equal(await ack.isChecked(), false);
  assert.equal(await ack.isEnabled(), true);
  assert.equal(await downloadButton.isDisabled(), true);
  await shot(author, "edition-acknowledgement", ack);
  await ack.check();
  assert.equal(await downloadButton.isEnabled(), true);
  const [download] = await Promise.all([author.waitForEvent("download"), downloadButton.click()]);
  const file = path.join(seed.workspace, "edition.html");
  await download.saveAs(file);
  const bytes = await readFile(file);
  assert.ok(roles.every((role) => !bytes.includes(seed.tokens[role])));
  await offline.goto(pathToFileURL(file).href);
  await text(offline, recall).waitFor();
  await text(offline, `Linked Snapshot revision: ${seed.snapshotRevision}`).waitFor();
  assert.equal(
    JSON.parse(await offline.locator("#edition-payload").textContent()).snapshotHtmlSha256,
    seed.snapshotDigest,
  );
  await offline.emulateMedia({ media: "print" });
  await offline.locator(".edition-verify").waitFor({ state: "hidden" });
  const warning = offline.locator(".advisory-badge:has(+ article.prose)");
  await warning.filter({ hasText: /^Analyst prose — unchecked$/u }).waitFor();
  const article = offline.locator(".advisory-badge + article.prose");
  assert.equal(await article.innerText(), prose);
  assert.equal(await article.evaluate((el) => getComputedStyle(el).breakBefore), "avoid");
  await shot(offline, "edition-print-unchecked-prose", warning);
  await offline.emulateMedia({ media: "screen" });
}

async function verifySnapshot(page, seed, shot) {
  const file = path.join(seed.workspace, "credit-snapshot.html");
  const bytes = await readFile(file);
  assert.equal(digest(bytes), seed.snapshotDigest);
  assert.ok(roles.every((role) => !bytes.includes(seed.tokens[role])));
  await page.goto(pathToFileURL(file).href);
  const chrome = page.getByRole("region", { name: "Snapshot verification", exact: true });
  const banner = page.locator("#snapshot-modified-copy");
  const verification = page.locator(".snapshot-verify");
  const modified = text(chrome, "Modified copy");
  await button(chrome, "Verify").click();
  assert.equal(await verification.count(), 1);
  assert.equal(await banner.count(), 1);
  await page.emulateMedia({ media: "print" });
  await banner.waitFor({ state: "hidden" });
  await verification.waitFor({ state: "hidden" });
  await shot(page, "snapshot-clean-print");
  await page.emulateMedia({ media: "screen" });
  await button(page, "Edit").click();
  const company = page.getByRole("textbox", { name: "Company", exact: true });
  const original = await company.inputValue();
  await company.fill("Offline issuer profile edit");
  await modified.waitFor();
  assert.equal(await text(page, "Modified copy").filter({ visible: true }).count(), 1);
  assert.equal(await banner.isVisible(), false);
  await shot(page, "snapshot-edited-screen", chrome);
  await page.emulateMedia({ media: "print" });
  await banner.waitFor();
  await verification.waitFor({ state: "hidden" });
  assert.equal(await chrome.isVisible(), false);
  await shot(page, "snapshot-modified-print", banner);
  await page.emulateMedia({ media: "screen" });
  await button(page, "Reset text edits (1)").click();
  await button(page, "Confirm reset?").click();
  await modified.waitFor({ state: "hidden" });
  assert.equal(await company.inputValue(), original);
  await shot(page, "snapshot-reset", chrome);
}

async function unavailable(outsider, seed, e2, shot) {
  const snapshots = [];
  for (const id of [e2, 999999]) {
    const { page, expected } = outsider;
    const url = new URL(`${notes}/${id}`, seed.endpoint).href;
    expected.set(url, 404);
    const [denied] = await Promise.all([page.waitForResponse(url), open(page, seed, id)]);
    assert.equal(denied.status(), 404);
    const alert = text(page.getByRole("alert"), "This note is unavailable.");
    await alert.waitFor();
    assert.ok(await alert.evaluate((el) => el === document.activeElement));
    snapshots.push(await alert.locator("xpath=ancestor::*[@role='tabpanel'][1]").ariaSnapshot());
    await shot(page, id === e2 ? "restricted-edition" : "unknown-edition", alert);
  }
  assert.equal(snapshots[0], snapshots[1], "D17 accessibility tree");
}

async function journey(resources, browser, seed, viewport, shot) {
  const [author, reader, outside, admin, offline] = await Promise.all(
    [...roles, null].map((role) => actor(resources, browser, seed, viewport, role)),
  );
  const page = author.page;
  const e1 = seed.note;
  await open(page, seed, e1);
  await text(page, "Controlled proof (D04a)").waitFor();
  const first = await pin(page, e1, seed.docIds[0], "preliminary");
  // The initial picker has no claim input. Bind the proof claim through the real pin route.
  await post(author.context, seed, `${notes}/${e1}/doc-pins`, {
    doc_id: seed.docIds[0],
    role: "current_basis",
    expected_rev: (await first.json()).rev,
    claim_id: claim,
    operation_id: "bind-fixture-claim",
  });
  await open(page, seed, e1);
  await basis(page)
    .getByText(/Claim tranche-a-basis/u)
    .waitFor();
  await chooseReader(page);
  await shot(page, "e1-preliminary-basis", basis(page));
  await publish(page, e1);

  await open(reader.page, seed, e1);
  await text(reader.page, prose).waitFor();
  await text(reader.page, `Snapshot revision ${seed.snapshotRevision}`).waitFor();
  const recallAck = reader.page.getByRole("checkbox", {
    name: /offline HTML copies cannot be recalled/u,
  });
  assert.equal(await recallAck.isChecked(), false);
  assert.equal(await button(reader.page, "Download offline HTML").isDisabled(), true);
  await shot(reader.page, "reader-e1", recallAck);
  await verifyOfflineEdition(page, offline.page, seed, shot);

  await post(admin.context, seed, "/connected/iq/doc-replacements", {
    preliminary_doc_id: seed.docIds[0],
    executed_doc_id: seed.docIds[1],
    summary: replacement,
  });
  await post(admin.context, seed, "/connected/iq/admin/monitoring/status", {
    action: "run",
    job_name: "signal_spread",
  });
  await openFromList(page, seed, "3 reviews open");
  const panel = await activeReviews(page);
  await text(panel, manual).waitFor();
  await text(panel, "+45 bps").waitFor();
  await text(panel, "+60 bps").waitFor();
  assert.equal(await panel.getByRole("listitem").count(), 3);
  await shot(page, "three-reviews", panel);
  await evidenceLinks(page, seed, panel, shot);

  const spread = row(panel, "+60 bps");
  await button(spread, "Record No change").click();
  await text(spread, "Enter a reason for recording No change.").waitFor();
  await spread.getByRole("textbox", { name: "Reason for No change" }).fill(reason);
  await disposition(page, e1, "Record No change", spread);
  await text(panel, "Review history").click();
  await text(panel, reason).waitFor();
  const created = await action(page, notes, "Start linked revision", 201, row(panel, replacement));
  const { id: e2, supersedes_id: prior } = await created.json();
  assert.ok(safeId(e2) && prior === e1);
  await open(page, seed, e2);
  await basis(page)
    .getByText(/Claim tranche-a-basis/u)
    .waitFor();
  await text(basis(page), "TRANCHE-A preliminary terms").waitFor();
  await button(page, "Choose addressed reviews").click();
  const addressed = page.getByRole("checkbox", { name: replacement, exact: true });
  await addressed.waitFor();
  assert.equal(await addressed.isChecked(), false);
  await chooseReader(page);
  await addressed.check();
  author.expected.set(new URL(`${notes}/${e2}/publish`, seed.endpoint).href, 422);
  assert.equal((await (await publish(page, e2, 422)).json()).error, "executed_basis_required");
  await text(page, /Pin the executed document as the current basis/u)
    .first()
    .waitFor();
  await addressed.uncheck();
  const switched = await pin(page, e2, seed.docIds[1], "executed");
  assert.equal(switched.request().postDataJSON().claim_id, claim);
  await basis(page)
    .getByText(/Claim tranche-a-basis/u)
    .waitFor();
  await shot(page, "e2-executed-basis", basis(page));
  await publish(page, e2);
  await open(page, seed, e2);
  await activeReviews(page);
  await disposition(page, e2, "Mark Revised", row(panel, replacement));
  await openFromList(page, seed, "1 review open");
  await activeReviews(page);
  assert.equal(await text(panel, "+45 bps").count(), 1);

  await open(page, seed, e1);
  await heading(page, "Superseded edition").waitFor();
  await activeReviews(page);
  await text(panel, "Review history").click();
  await text(panel, reason).waitFor();
  await text(panel, "Revised").waitFor();
  await shot(page, "e1-history", text(panel, "Review history"));
  await open(reader.page, seed, e2);
  const readPanel = await activeReviews(reader.page);
  await text(readPanel, "+45 bps").waitFor();
  for (const label of ["Record No change", "Mark Revised", "Start linked revision"])
    assert.equal(await button(readPanel, label).count(), 0);
  await shot(reader.page, "reader-e2", readPanel);
  await unavailable(outside, seed, e2, shot);
  await verifySnapshot(offline.page, seed, shot);
  for (const role of [author, reader, outside, admin, offline]) {
    assert.deepEqual(role.errors, []);
    role.guard.assertOffline();
  }
}

await using resources = new AsyncDisposableStack();
const revision = proofRevision(project);
assert.equal(revision, process.env.CREDIT_OS_PROOF_SHA, "Hosted candidate SHA");
const gitStatus = () =>
  execFileSync("git", ["status", "--porcelain=v1", "-uall"], { cwd: project, encoding: "utf8" });
assert.equal(gitStatus(), "", "Proof requires a clean candidate checkout");
const assets = path.join(project, "web/dist/connected-assets");
const manifest = JSON.parse(await readFile(path.join(assets, "source-provenance.json"), "utf8"));
assert.equal(manifest.git_commit, revision);
assert.equal(manifest.git_clean, true);
assertManifestMatches(await builtBundleHashes(assets), manifest.built_bundles);
const base = path.resolve(
  project,
  process.env.CREDIT_OS_IQ_PROOF_OUT || "proof-artifacts/iq-proof",
);
assert.ok(base.startsWith(path.join(project, "proof-artifacts") + path.sep));
await mkdir(base, { recursive: true });
const directory = await mkdtemp(path.join(base, "p4-40e-"));
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const channel = process.env.CREDIT_OS_PROOF_BROWSER ?? "chrome";
const browser = await chromium.launch({ channel, proxy: proxy.settings });
resources.defer(() => browser.close());
const screenshots = [];
for (const size of dimensions) {
  const [width, height] = size.split("x").map(Number);
  const viewport = { width, height };
  await using cell = new AsyncDisposableStack();
  const shot = captures(directory, viewport, screenshots);
  const held = await startSeed(cell, revision, true);
  const production = await actor(cell, browser, held, viewport, "author");
  await open(production.page, held, held.note);
  await text(production.page, hold).waitFor();
  assert.equal(await button(production.page, "Publish").isDisabled(), true);
  await shot(production.page, "production-held", text(production.page, hold));
  assert.deepEqual(production.errors, []);
  production.guard.assertOffline();
  await journey(cell, browser, await startSeed(cell, revision), viewport, shot);
}
assert.equal(gitStatus(), "", "Candidate checkout changed during proof");
assert.equal(proofRevision(project), revision, "Candidate HEAD changed during proof");
const evidence = {
  revision,
  git_clean: true,
  production: "Held",
  isolated: "D04a",
  browser: { channel, version: browser.version() },
  viewports: dimensions,
  screenshots,
  scope: ["EX-40E-01 steps 1–6", "40C-G2"],
  horizontalOverflow: 0,
  unexpectedConsoleErrors: 0,
  pageErrors: 0,
};
await writeFile(path.join(directory, "proof.json"), JSON.stringify(evidence, null, 2) + "\n");
