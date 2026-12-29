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
import { button, park } from "./iq-proof-steps.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";
import { assertManifestMatches, builtBundleHashes } from "./source-provenance.mjs";

const project = path.resolve(import.meta.dirname, "../..");
const python = path.join(project, ".venv/bin/python");
const seedScript = path.join(import.meta.dirname, "iq-proof-p4-w3-40e-seed.py");
const seedEnv = { PATH: process.env.PATH, PYTHONPATH: `${project}:${project}/src` };
const dimensions = ["1440x900", "1360x768", "1280x800", "1024x768"];
const roles = ["author", "reader", "outside", "admin"];
const notes = "/connected/iq/notes";
const title = "Acme refinancing outlook";
const prose = "The refinancing spread is 340 bps. Maturities remain staggered.";
const k15 = "No external live market feeds configured — use What changed for manual comparison.";
const hold =
  "Publication is on hold until an owner-signed publication policy and activation record apply.";
const recall = "Offline copies cannot be recalled after withdrawal or access revocation.";
const unchecked = "Analyst prose — unchecked";
const replacement = "Executed TRANCHE-A terms replace the preliminary basis.";
const reason = "The wider observation does not change the core view.";
const claim = "tranche-a-basis";
const files = ["tranche-a-preliminary.pdf", "tranche-a-executed.pdf"];
const text = (scope, value) => scope.getByText(value, { exact: true });
const heading = (page, name) => page.getByRole("heading", { name, exact: true });
const basis = (page) => page.getByRole("region", { name: "Document basis", exact: true });
const reviews = (page) => page.getByRole("region", { name: "Edition reviews", exact: true });
const row = (page, label) =>
  reviews(page)
    .getByRole("listitem")
    .filter({ has: text(page, label) });
const digest = (bytes) => createHash("sha256").update(bytes).digest("hex");
const safeId = (id) => Number.isSafeInteger(id) && id > 0;
async function startSeed(resources, revision, held = false) {
  const workspace = await mkdtemp(path.join(tmpdir(), "iq-40e-"));
  resources.defer(() => rm(workspace, { recursive: true, force: true }));
  const args = [seedScript, workspace, revision, ...(held ? ["--held"] : [])];
  const child = spawn(python, args, { env: seedEnv, stdio: ["ignore", "pipe", "inherit"] });
  const exited = once(child, "close");
  resources.defer(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL");
    await exited;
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
        roles.every((role) => safeId(seed.actorIds?.[role])) &&
        new Set(roles.map((role) => seed.actorIds[role])).size === roles.length &&
        safeId(seed.snapshotRevision) &&
        /^[a-f0-9]{64}$/u.test(seed.snapshotDigest) &&
        seed.docIds?.length === 2,
      "Invalid 40E seed metadata",
    );
    return { ...seed, workspace, held };
  } finally {
    lines.close();
    child.stdout.resume();
  }
}
async function attachAdminShell(page, admin, seed) {
  // IQ navigation and workspace flags are Admin-only on this revision. Use the
  // non-author Admin's real responses only for bootstrap. All note and review
  // requests go directly to the server with the viewer's own analyst cookie.
  for (const path of ["/auth/me", "/connected/iq/workspace-flags"]) {
    const url = new URL(path, seed.endpoint).href;
    await page.route(url, async (route) => {
      assert.equal(route.request().method(), "GET");
      const response = await admin.request.get(url, { maxRedirects: 0 });
      assert.equal(response.status(), 200, path);
      assert.ok(!("set-cookie" in response.headers()), "Shell response must not set cookies");
      await route.fulfill({ response });
    });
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
  if (role) {
    const me = await context.request.get(new URL("/auth/me", seed.endpoint).href);
    assert.equal(me.status(), 200);
    const { account } = await me.json();
    assert.equal(account.id, seed.actorIds[role]);
    const analyst = role === "reader" || role === "outside";
    assert.equal(account.profile_type, analyst ? "analyst" : "admin");
  }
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
async function open(page, seed, noteId = null) {
  const url = new URL(noteId === null ? "/iq?mode=published" : "/iq?mode=note", seed.endpoint);
  if (safeId(noteId)) url.searchParams.set("noteId", noteId);
  assert.equal((await page.goto(url.href))?.status(), 200);
  assert.equal(page.url(), url.href);
  await park(page);
}
async function post(context, seed, route, data) {
  const url = new URL(route, seed.endpoint);
  const reply = await context.request.post(url.href, { data, headers: { Origin: url.origin } });
  assert.equal(reply.status(), 200, route);
}
async function action(page, route, label, status = 200, scope = page, method = "POST") {
  const [reply] = await Promise.all([
    page.waitForResponse(
      (res) => res.request().method() === method && new URL(res.url()).pathname === route,
    ),
    button(scope, label).click(),
  ]);
  assert.equal(reply.status(), status, label);
  return reply;
}
async function createDraft(page, seed) {
  await open(page, seed);
  const modes = page.getByRole("tablist", { name: "Research Notes modes", exact: true });
  await modes.getByRole("tab", { name: "Note", exact: true }).click();
  await page.getByRole("textbox", { name: "Note title", exact: true }).fill(title);
  if (!seed.held) {
    // The form has no classification picker. Request a public synthetic draft at
    // creation so the real export policy applies. Never relabel an existing note.
    await page.route(
      new URL(`${notes}/bound`, seed.endpoint).href,
      async (route) => {
        const body = route.request().postDataJSON();
        assert.equal(body.title, title);
        assert.equal(body.session_id, undefined);
        assert.equal(body.mnpi_label, undefined);
        await route.continue({ postData: JSON.stringify({ ...body, mnpi_label: "public" }) });
      },
      { times: 1 },
    );
  }
  const created = await action(page, `${notes}/bound`, "Start a bound note", 201);
  const { id, title: savedTitle, mnpi_label: label } = (await created.json()).note;
  assert.ok(safeId(id) && savedTitle === title);
  assert.equal(label, seed.held ? "private" : "public");
  const preview = text(page, seed.held ? hold : "Controlled proof (D04a)");
  await preview.waitFor();
  await page.getByRole("textbox", { name: "Note text", exact: true }).fill(prose);
  const saved = await action(page, `${notes}/${id}`, "Save draft", 200, page, "PATCH");
  assert.equal((await saved.json()).text, prose);
  await preview.waitFor();
  return id;
}
async function pin(page, id, docId, stage) {
  await basis(page).getByLabel("Document to pin", { exact: true }).selectOption(docId);
  const reply = await action(page, `${notes}/${id}/doc-pins`, "Pin current basis");
  await text(basis(page), `TRANCHE-A ${stage} terms`).waitFor();
  await text(page, "Controlled proof (D04a)").waitFor();
  return reply;
}
async function publish(page, seed, id, status = 200) {
  const reply = await action(page, `${notes}/${id}/publish`, "Publish", status);
  const audience = [seed.actorIds.author, seed.actorIds.reader];
  assert.deepEqual(reply.request().postDataJSON().intended_audience, audience);
  if (status === 200) {
    const edition = await reply.json();
    assert.equal(edition.publicationStatus, "published");
    assert.deepEqual(edition.publicationReceipt.intendedAudience, audience);
    await heading(page, "Published edition").waitFor();
  }
  return reply;
}
const chooseReader = (page) =>
  page.getByRole("checkbox", { name: "Proof Reader", exact: true }).check();
const boundClaim = (page) =>
  basis(page)
    .getByText(/Claim tranche-a-basis/u)
    .waitFor();
const recallAck = (page) =>
  page.getByRole("checkbox", { name: /offline HTML copies cannot be recalled/u });
const activeReviews = (page) => button(page, "Assess impact in note").click();
async function openReviews(page, seed, id) {
  const [reply] = await Promise.all([
    page.waitForResponse(new URL(`${notes}/${id}/reviews`, seed.endpoint).href),
    activeReviews(page),
  ]);
  assert.equal(reply.status(), 200);
  const summary = await reply.json();
  assert.equal(summary.noteId, id);
  return summary.openItems;
}
async function evidenceLinks(page, seed, e1, shot) {
  for (const [index, name] of ["Preliminary document", "Executed document"].entries()) {
    const link = reviews(page).getByRole("link", { name, exact: true });
    const route = `/report/P40E#evidence/sources/-/file-${index}`;
    assert.equal(await link.getAttribute("href"), route);
    await link.click();
    await page.waitForURL(new URL(route, seed.endpoint).href);
    const selected = page.locator(`#evidence-source-${index}[aria-current="true"]`);
    await text(selected, files[index]).waitFor();
    await shot(page, `evidence-${index}`, selected);
    await open(page, seed, e1);
    await activeReviews(page);
  }
}
async function openFromList(page, seed, count) {
  await open(page, seed);
  const edition = page.getByRole("listitem").filter({ has: text(page, count) });
  await button(edition, "Open edition").click();
}
async function verifyOfflineEdition(author, offline, seed, shot) {
  const ack = recallAck(author);
  const downloadButton = button(author, "Download offline HTML");
  assert.ok(await ack.isEnabled(), "Export requires a public edition and public sources");
  assert.equal(await ack.isChecked(), false);
  assert.equal(await downloadButton.isDisabled(), true);
  await shot(author, "edition-acknowledgement", ack);
  await ack.check();
  const [download] = await Promise.all([author.waitForEvent("download"), downloadButton.click()]);
  const file = path.join(seed.workspace, "edition.html");
  await download.saveAs(file);
  const bytes = await readFile(file);
  assert.ok(roles.every((role) => !bytes.includes(seed.tokens[role])));
  await offline.goto(pathToFileURL(file).href);
  await text(offline, recall).waitFor();
  await text(offline, `Linked Snapshot revision: ${seed.snapshotRevision}`).waitFor();
  const payload = JSON.parse(await offline.locator("#edition-payload").textContent());
  assert.equal(payload.snapshotRevisionId, String(seed.snapshotRevision));
  assert.equal(payload.snapshotHtmlSha256, seed.snapshotDigest);
  await offline.emulateMedia({ media: "print" });
  await offline.evaluate(() => document.fonts.ready);
  await offline.locator(".edition-verify").waitFor({ state: "hidden" });
  const article = offline.locator(".advisory-badge + article.prose");
  assert.equal(await article.innerText(), prose);
  await shot(offline, "edition-print-unchecked-prose", text(offline, unchecked));
  const { width, height } = offline.viewportSize();
  const options = {
    width: `${width}px`,
    height: "768px",
    margin: { top: "0px", right: "0px", bottom: "0px", left: "0px" },
  };
  // Find the actual PDF page break without the keep rule. Screen coordinates can differ.
  const disabled = await article.evaluate((el) => {
    el.style.breakBefore = "auto";
    el.style.pageBreakBefore = "auto";
    return getComputedStyle(el).breakBefore;
  });
  assert.equal(disabled, "auto");
  const basePages = printPages(await offline.pdf(options));
  const baseFirst = basePages[0] ?? "";
  assert.ok(
    baseFirst.includes(unchecked) && baseFirst.includes(prose),
    `Expected badge and prose on page 1 before spacing at ${width}px: ${JSON.stringify(basePages)}`,
  );
  const spacer = await article.evaluateHandle((el) => {
    const spacer = document.createElement("div");
    spacer.style.display = "block";
    spacer.style.fontSize = "0";
    spacer.style.lineHeight = "0";
    el.previousElementSibling.before(spacer);
    return spacer;
  });
  let lo = 0;
  let hi = 2400;
  let split = false;
  let lastMid = 0;
  let lastPages = basePages;
  while (lo <= hi) {
    lastMid = Math.floor((lo + hi) / 2);
    await spacer.evaluate((el, px) => (el.style.height = `${px}px`), lastMid);
    lastPages = printPages(await offline.pdf(options));
    const [before = "", after = ""] = lastPages;
    if (before.includes(prose)) {
      lo = lastMid + 1;
    } else if (!before.includes(unchecked)) {
      hi = lastMid - 1;
    } else {
      split = after.includes(prose);
      break;
    }
  }
  const diagnostic = JSON.stringify({ lastMid, lastPages });
  assert.ok(
    split,
    `Expected badge on page 1 and prose on page 2 at ${width}px without keep: ${diagnostic}`,
  );
  // Change only the keep rule at the same spacer height.
  const restored = await article.evaluate((el) => {
    el.style.removeProperty("break-before");
    el.style.removeProperty("page-break-before");
    return getComputedStyle(el).breakBefore;
  });
  assert.equal(restored, "avoid");
  const pdf = await offline.pdf(options);
  const [first = "", second = ""] = printPages(pdf);
  assert.ok(!first.includes(unchecked) && second.includes(unchecked) && second.includes(prose));
  // The accepted claim has its own advisory after the prose.
  assert.ok(second.indexOf(unchecked) < second.indexOf(prose));
  await writeFile(path.join(directory, `${width}x${height}-edition-pagination.pdf`), pdf);
  await spacer.evaluate((el) => el.remove());
  await offline.emulateMedia({ media: "screen" });
}
const pdfText = `import io, json, sys, unicodedata
from pypdf import PdfReader
pdf = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
pages = (unicodedata.normalize("NFKC", page.extract_text() or "") for page in pdf.pages)
print(json.dumps([" ".join(text.split()) for text in pages]))
`;
const printPages = (input) => JSON.parse(execFileSync(python, ["-c", pdfText], { input }));
async function verifySnapshot(page, seed, shot) {
  const file = path.join(seed.workspace, "credit-snapshot.html");
  const bytes = await readFile(file);
  assert.equal(digest(bytes), seed.snapshotDigest);
  assert.ok(roles.every((role) => !bytes.includes(seed.tokens[role])));
  await page.goto(pathToFileURL(file).href);
  await page.getByRole("region", { name: "Snapshot verification", exact: true }).waitFor();
  const chrome = page.locator('section[aria-label="Snapshot verification"]');
  const banner = page.locator("#snapshot-modified-copy");
  const verification = page.locator(".snapshot-verify");
  const modified = text(chrome, "Modified copy");
  const verify = button(chrome, "Verify");
  await verify.click();
  assert.equal(await verify.getAttribute("aria-pressed"), "true");
  assert.equal(await verification.count(), 1);
  assert.equal(await banner.count(), 1);
  await page.emulateMedia({ media: "print" });
  await chrome.waitFor({ state: "hidden" });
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
  await page.locator("#snapshot-modified-copy[hidden]").waitFor({ state: "attached" });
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
    const alert = page.getByRole("alert").and(text(page, "This note is unavailable."));
    await alert.waitFor();
    assert.ok(await alert.evaluate((el) => el === document.activeElement));
    snapshots.push(await alert.locator("xpath=ancestor::*[@role='tabpanel'][1]").ariaSnapshot());
    await shot(page, id === e2 ? "restricted-edition" : "unknown-edition", alert);
  }
  assert.equal(snapshots[0], snapshots[1], "D17 accessibility tree");
}
async function journey(resources, browser, seed, viewport, shot) {
  const connect = (role) => actor(resources, browser, seed, viewport, role);
  const actors = await Promise.all([...roles, null].map(connect));
  const [author, reader, outside, admin, offline] = actors;
  await attachAdminShell(reader.page, admin.context, seed);
  await attachAdminShell(outside.page, admin.context, seed);
  const page = author.page;
  const e1 = await createDraft(page, seed);
  const prepare = [seedScript, "--prepare-draft", seed.workspace, String(e1)];
  execFileSync(python, prepare, { env: seedEnv });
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
  await boundClaim(page);
  await chooseReader(page);
  await shot(page, "e1-preliminary-basis", basis(page));
  await publish(page, seed, e1);
  await open(reader.page, seed, e1);
  await text(reader.page, prose).waitFor();
  await text(reader.page, `Snapshot revision ${seed.snapshotRevision}`).waitFor();
  assert.equal(await recallAck(reader.page).isChecked(), false);
  assert.equal(await button(reader.page, "Download offline HTML").isDisabled(), true);
  await shot(reader.page, "reader-e1", recallAck(reader.page));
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
  const openItems = await openReviews(page, seed, e1);
  const panel = reviews(page);
  const executed = openItems.find((event) => event.triggerKind === "executed_terms");
  const executedId = executed.eventId;
  assert.equal(executed.evidence.boundClaimId, claim);
  await text(panel, k15).waitFor();
  for (const delta of ["+45 bps", "+60 bps"]) await text(panel, delta).waitFor();
  assert.equal(await panel.getByRole("listitem").count(), 3);
  await shot(page, "three-reviews", panel);
  await evidenceLinks(page, seed, e1, shot);
  const spread = row(page, "+60 bps");
  await button(spread, "Record No change").click();
  await text(spread, "Enter a reason for recording No change.").waitFor();
  await spread.getByRole("textbox", { name: "Reason for No change" }).fill(reason);
  const spreadId = openItems.find((event) => event.evidence.deltaBps === "60").eventId;
  const disposition = `${notes}/${e1}/reviews/${spreadId}/disposition`;
  await action(page, disposition, "Record No change", 200, spread);
  await text(panel, "Review history").click();
  await text(panel, reason).waitFor();
  const created = await action(page, notes, "Start linked revision", 201, row(page, replacement));
  const { id: e2, supersedes_id: prior } = await created.json();
  assert.ok(safeId(e2) && prior === e1);
  await open(page, seed, e2);
  await boundClaim(page);
  await text(basis(page), "TRANCHE-A preliminary terms").waitFor();
  await button(page, "Choose addressed reviews").click();
  const addressed = page.getByRole("checkbox", { name: replacement, exact: true });
  assert.equal(await addressed.isChecked(), false);
  await chooseReader(page);
  await addressed.check();
  author.expected.set(new URL(`${notes}/${e2}/publish`, seed.endpoint).href, 422);
  const rejected = await publish(page, seed, e2, 422);
  assert.equal((await rejected.json()).error, "executed_basis_required");
  const basisRequired = text(page, /Pin the executed document as the current basis/u);
  await basisRequired.first().waitFor();
  await addressed.uncheck();
  const switched = await pin(page, e2, seed.docIds[1], "executed");
  assert.equal(switched.request().postDataJSON().claim_id, claim);
  await boundClaim(page);
  await addressed.check();
  await shot(page, "e2-executed-basis", basis(page));
  const published = await publish(page, seed, e2);
  assert.deepEqual(published.request().postDataJSON().addressed_event_ids, [executedId]);
  await openFromList(page, seed, "1 review open");
  await activeReviews(page);
  await text(panel, "+45 bps").waitFor();
  await text(panel, "Review history").click();
  await text(row(page, replacement), "Revised").waitFor();
  await open(page, seed, e1);
  await heading(page, "Superseded edition").waitFor();
  await activeReviews(page);
  await text(panel, "Review history").click();
  await text(panel, reason).waitFor();
  await text(row(page, replacement), "Revised").waitFor();
  await shot(page, "e1-history", text(panel, "Review history"));
  const successor = page.getByRole("link", { name: `Superseded by edition #${e2}`, exact: true });
  const e2Route = `/iq?mode=note&noteId=${e2}`;
  assert.equal(await successor.getAttribute("href"), e2Route);
  await successor.click();
  await page.waitForURL(new URL(e2Route, seed.endpoint).href);
  await heading(page, "Published edition").waitFor();
  await open(reader.page, seed, e2);
  const remaining = await openReviews(reader.page, seed, e2);
  assert.equal(remaining.length, 1);
  assert.equal(remaining[0].canNoChange, false);
  assert.equal(remaining[0].canMarkRevised, false);
  assert.equal(remaining[0].canRevise, false);
  const readPanel = reviews(reader.page);
  await text(readPanel, "+45 bps").waitFor();
  for (const label of ["Record No change", "Mark Revised", "Start linked revision"])
    assert.equal(await button(readPanel, label).count(), 0);
  await shot(reader.page, "reader-e2", readPanel);
  await unavailable(outside, seed, e2, shot);
  await verifySnapshot(offline.page, seed, shot);
  for (const role of actors) {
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
const output = process.env.CREDIT_OS_IQ_PROOF_OUT || "proof-artifacts/iq-proof";
const base = path.resolve(project, output);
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
  await createDraft(production.page, held);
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
  scope: [
    "EX-40E-01 Admin author UI journey. Proof adds public classification to D04a bound POST",
    "Reader and outsider use Admin shell bootstrap and their own analyst sessions for notes",
    "Seeded Snapshot link and accepted claim. API claim binding after the UI pin",
    "40C-G1 UI link creation excluded",
    "40C-G2 offline edition pagination and Snapshot print states",
  ],
  horizontalOverflow: 0,
  unexpectedConsoleErrors: 0,
  pageErrors: 0,
};
await writeFile(path.join(directory, "proof.json"), JSON.stringify(evidence, null, 2) + "\n");
