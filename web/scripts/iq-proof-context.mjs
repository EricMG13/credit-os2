import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createIqArtifacts, startIqService, startSyntheticService } from "./iq-proof-harness.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const submitPath = /^\/api\/submissions\/[^/]+\/submit$/u;
const matchesSubmit = (url) => submitPath.test(url.pathname);
const summaryPath = /\/api\/submissions\/[^/]+\/summary$/u;
const source = new URL("../../proof/northbridge-filing.txt", import.meta.url);

async function checkOverview(context, endpoint, artifacts) {
  const page = await context.newPage();
  try {
    await page.goto(new URL("/report/P2", endpoint).href);
    await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    await artifacts.capture(page, "signed-in-overview");
  } catch (error) {
    const visible = await page.locator("body").innerText();
    throw new Error(`BLOCKED: the seeded P2 report did not show Overview.\n${visible}`, {
      cause: error,
    });
  } finally {
    await page.close();
  }
}

async function prepare(page, endpoint, signedIn) {
  const nextContext = page.waitForResponse((reply) => {
    return new URL(reply.url()).pathname === "/connected/context";
  });
  const [context] = await Promise.all([nextContext, page.goto(new URL("/start", endpoint).href)]);
  assert.ok(context.ok(), "Start run context loaded");
  assert.equal((await context.json()).iq_inputs, signedIn);
  await page.getByLabel("Issuer name", { exact: true }).fill("Example G");
  await page.getByLabel("As-of date", { exact: true }).fill("2026-11-09");
  if (!signedIn) await page.getByLabel("Your name", { exact: true }).fill("Analyst A");
  await page.getByLabel("Documents", { exact: true }).setInputFiles(fileURLToPath(source));
  await page.getByRole("button", { name: "Inspect documents", exact: true }).click();
  await page.getByText("1 document inspected, 0 ignored.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Continue to purpose", exact: true }).click();
  await page.getByRole("button", { name: "Continue to context", exact: true }).click();
}

async function checkSummary(context, endpoint, signedIn, artifacts) {
  let submits = 0;
  const preventSubmit = async (route) => {
    submits += 1;
    await route.abort("blockedbyclient");
  };
  await context.route(matchesSubmit, preventSubmit);
  const page = await context.newPage();
  try {
    await prepare(page, endpoint, signedIn);
    const nextSummary = page.waitForResponse(
      (reply) =>
        reply.request().method() === "POST" && summaryPath.test(new URL(reply.url()).pathname),
    );
    const [summary] = await Promise.all([
      nextSummary,
      page.getByRole("button", { name: "Review run", exact: true }).click(),
    ]);
    assert.ok(summary.ok(), "The server accepted the summary request");
    const reply = await summary.json();
    assert.equal(reply.error, "");
    assert.ok(reply.digest, "The server issued a summary digest");
    assert.equal(Object.hasOwn(summary.request().postDataJSON().context, "iq_inputs"), false);
    await page.getByRole("region", { name: "Review and start", exact: true }).waitFor();
    await page.getByRole("button", { name: "Submit run", exact: true }).waitFor();
    assert.equal(await page.getByRole("alert").count(), 0);
    assert.equal(submits, 0);
    await artifacts.capture(page, signedIn ? "summary-iq-on" : "summary-iq-off");
  } catch (error) {
    const service = signedIn ? "signed-in" : "synthetic";
    const visible = await page.locator("body").innerText();
    throw new Error(
      `BLOCKED: the ${service} service did not show an accepted summary.\n${visible}`,
      { cause: error },
    );
  } finally {
    await page.close();
    await context.unroute(matchesSubmit, preventSubmit);
  }
}

await using resources = new AsyncDisposableStack();
const artifacts = await createIqArtifacts();
console.log(`IQ proof artifacts: ${artifacts.directory}`);
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const browser = await chromium.launch({ proxy: proxy.settings });
resources.defer(() => browser.close());

const signedIn = await startIqService(resources);
const analyst = await signedIn.context(browser, "a");
const analystGuard = await installOfflineGuard(analyst);
await checkOverview(analyst, signedIn.endpoint, artifacts);
await checkSummary(analyst, signedIn.endpoint, true, artifacts);
analystGuard.assertOffline();

const synthetic = await startSyntheticService(resources);
const anonymous = await browser.newContext({ serviceWorkers: "block" });
resources.defer(() => anonymous.close());
const anonymousGuard = await installOfflineGuard(anonymous);
await checkSummary(anonymous, synthetic.endpoint, false, artifacts);
anonymousGuard.assertOffline();
