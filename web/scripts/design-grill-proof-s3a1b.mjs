import assert from "node:assert/strict";
import path from "node:path";

const CASES = ["light", "dim", "dark"].flatMap((t) => [1024, 1280, 1440].map((w) => [t, w]));
const NO_PRICE = /\b(?:spend\w*|spent|cap|USD|single-call hold|estimated remaining)\b|\$\s*\d/iu;
const WIRE_AMOUNTS = /\b(?:30\.42|8\.38|7\.31|1\.07|20\.91|2\.53|6\.25)\b/u;
const BASE = { issuer_name: "Northbridge", as_of: "2025-03-31", pathway: "credit_snapshot" };
const RUN_COSTS = { cap: "30.42", spent: "8.38", settled_spent: "7.31", held: "1.07" };
const RESUME_COSTS = { cap: "20.91", hold: "2.53", estimated_remaining: "6.25" };
const STOPPED_ID = "20261216-000001-01";
const ACCOUNTS = {
  admin: { id: 1, display_name: "Ana L", profile_type: "admin" },
  analyst: { id: 2, display_name: "Sam R", profile_type: "analyst" },
};
const fits = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
const section = (page, name) =>
  page.locator("main section").filter({ has: page.getByRole("heading", { name, exact: true }) });

async function expand(button) {
  await button.waitFor();
  if ((await button.getAttribute("aria-expanded")) !== "true") await button.click();
}

async function assertNoPrices(scope) {
  const copy = await scope.innerText();
  assert.doesNotMatch(copy, NO_PRICE);
  assert.doesNotMatch(copy, WIRE_AMOUNTS);
  assert.equal(await scope.locator('.cs-cost-meter, meter, [role="meter"]').count(), 0);
}

async function checkAccount(page, role) {
  const profile = role === "admin" ? "Admin" : "Analyst";
  const { display_name: name } = ACCOUNTS[role];
  const trigger = page.getByRole("button", { name: "Account menu", exact: true });
  await trigger.click();
  const dialog = page.getByRole("dialog", { name: "Account menu", exact: true });
  await dialog.getByRole("button", { name: `${name} · ${profile}`, exact: true }).waitFor();
  await assertNoPrices(dialog);
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  // Escape restores focus to the trigger inside the rail.
  await trigger.and(page.locator(":focus")).waitFor();
  await trigger.blur();
  await page.mouse.move(720, 40);
  await page.locator('nav[aria-label="Areas"][data-expanded="false"]').waitFor();
}

async function mockSignedIn(page, endpoint, run, role) {
  const account = ACCOUNTS[role];
  const runId = encodeURIComponent(run);
  const { origin } = new URL(endpoint);
  const shellPaths = [`/report/${runId}`, `/run/${STOPPED_ID}`, `/run/${runId}`];
  // The no-cost service serves a synthetic shell. ConnectedApp takes live mode and sign-in
  // from the document metadata, and reads the actual profile shape from /auth/me.
  await page.route(
    (url) => url.origin === origin && shellPaths.includes(url.pathname),
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0 });
      assert.ok(response.ok());
      const html = await response.text();
      assert.match(html, /<meta name="credit-os-mode" content="synthetic">/u);
      const body = html.replace(
        '<meta name="credit-os-mode" content="synthetic">',
        '<meta name="credit-os-mode" content="live"><meta name="credit-os-sign-in" content="on">',
      );
      const headers = response.headers();
      delete headers["content-length"];
      delete headers["content-encoding"];
      await route.fulfill({ response, headers, body });
    },
  );
  await page.route(new URL("/auth/me", endpoint).href, (route) =>
    route.fulfill({ json: { account } }),
  );
  await page.route(new URL("/connected/context", endpoint).href, async (route) => {
    const response = await route.fetch({ maxRedirects: 0 });
    assert.ok(response.ok());
    await route.fulfill({
      json: {
        ...(await response.json()),
        sign_in: true,
        account: { ...account, role },
        run_access: { can_prepare: true, analyst_name: account.display_name },
      },
    });
  });
  await page.route(`${origin}/connected/activity/${runId}`, async (route) => {
    const response = await route.fetch({ maxRedirects: 0 });
    assert.ok(response.ok());
    await route.fulfill({
      json: { ...(await response.json()), ...RUN_COSTS, execution: "live-provider" },
    });
  });
  await page.route(`${origin}/connected/snapshot?run=${runId}`, async (route) => {
    const response = await route.fetch({ maxRedirects: 0 });
    assert.ok(response.ok());
    const snapshot = await response.json();
    const publication = Object.values(snapshot.workspace.runs).find(({ folder }) => folder === run);
    assert.ok(publication, "The scoped snapshot contains the finished run");
    const record = publication.evidence.record;
    const call = record.calls.find(({ module }) => module === "CP-1");
    assert.ok(call, "Financial foundation has a recorded call");
    call.settled_usd = RUN_COSTS.settled_spent;
    record.cap = RUN_COSTS.cap;
    await route.fulfill({ json: snapshot });
  });
}

async function mockStoppedRun(page, endpoint, run, account) {
  const modules = [
    ["CP-0", "done"],
    ["CP-1", "stopped"],
  ];
  const stopped = { ...BASE, status: "failed", reason: "Draft rejected." };
  await page.route(new URL(`/connected/activity/${STOPPED_ID}`, endpoint).href, (route) =>
    route.fulfill({
      json: {
        ...stopped,
        ...RUN_COSTS,
        id: STOPPED_ID,
        modules,
        observed_at: "2026-12-16T00:09:00Z",
        started_at: "2026-12-16T00:00:00Z",
        ended_at: "2026-12-16T00:09:00Z",
        stopped_by: "checker",
        events: [],
        resumable: true,
      },
    }),
  );

  const resumeUrl = new URL(`/api/runs/${STOPPED_ID}/resume`, endpoint).href;
  // The connected API serves the preview on GET and accepts approval on POST at the same URL.
  await page.route(resumeUrl, (route) => {
    const method = route.request().method();
    if (method === "POST")
      return route.fulfill({
        json: { run, status: "queued", resumed_from: STOPPED_ID, retained_modules: ["CP-0"] },
      });
    assert.equal(method, "GET");
    return route.fulfill({
      json: {
        ...stopped,
        ...RESUME_COSTS,
        run_id: STOPPED_ID,
        issuer_id: "northbridge",
        model: "gpt-5.4",
        effort: "medium",
        accepted_modules: ["CP-0"],
        remaining_modules: ["CP-1"],
        ordered_modules: ["CP-0", "CP-1"],
        previous_spent: RUN_COSTS.spent,
        prior: null,
        prior_choice: "auto",
        web_lookup: true,
        web_search: true,
        actor_locked: Boolean(account),
        submitted_by: account?.display_name ?? "Ana L",
        digest: "sha256:s3a1b",
      },
    });
  });
  return resumeUrl;
}

async function checkProgress(page, finished) {
  const main = page.locator("main");
  const pipeline = main.getByRole("region", { name: "Pipeline", exact: true });
  const meter = pipeline.getByRole("progressbar", { name: "Modules finished", exact: true });
  await meter.waitFor();
  assert.equal(await meter.getAttribute("aria-valuetext"), finished);
  assert.equal(await main.getByRole("progressbar").count(), 1);
  assert.equal(await pipeline.getByRole("region", { name: "Spend", exact: true }).count(), 0);
  await assertNoPrices(main);
  assert.equal(await fits(page), true);
}

async function screenshot(page, artifacts, stem, screen) {
  await page.screenshot({
    path: path.join(artifacts, `${stem}-${screen}.png`),
    animations: "disabled",
  });
}

async function checkResume(page, { endpoint, run, artifacts, stem, role, theme }) {
  const account = ACCOUNTS[role];
  const resumeUrl = await mockStoppedRun(page, endpoint, run, account);
  await page.goto(new URL(`/run/${STOPPED_ID}`, endpoint).href);
  await page.locator(`html[data-theme=${theme}]`).waitFor();
  const trigger = page.getByRole("button", { name: "Resume stopped run", exact: true });
  await trigger.waitFor();
  if (role) await checkAccount(page, role);
  await checkProgress(page, "1 of 2 modules");
  if (role) await screenshot(page, artifacts, stem, "run");

  await trigger.click();
  const dialog = page.getByRole("dialog", { name: "Resume stopped run" });
  await dialog.getByText("Skipped (already accepted)", { exact: true }).waitFor();
  if (account)
    await dialog.getByText(`Approving as ${account.display_name}`, { exact: true }).waitFor();
  await assertNoPrices(dialog);
  assert.equal(await dialog.getByRole("progressbar").count(), 0);
  assert.equal(await fits(page), true);
  await screenshot(page, artifacts, stem, "resume");

  await dialog.getByRole("checkbox").check();
  const [approval] = await Promise.all([
    page.waitForRequest((request) => request.url() === resumeUrl && request.method() === "POST"),
    dialog.getByRole("button", { name: "Approve and resume run", exact: true }).click(),
  ]);
  assert.equal(await approval.headerValue("X-Shown-Cap"), null);
  await page.waitForURL((url) => url.pathname === `/run/${encodeURIComponent(run)}`);
}

async function checkRecord(page, { endpoint, run, artifacts, stem, role, theme }) {
  const runId = encodeURIComponent(run);
  await page.goto(new URL(`/report/${runId}#evidence/audit`, endpoint).href);
  await page.locator(`html[data-theme=${theme}]`).waitFor();
  if (role) await checkAccount(page, role);
  const report = page.locator("main");
  const [recordResponse] = await Promise.all([
    page.waitForResponse(
      (res) =>
        new URL(res.url()).pathname === `/connected/activity/${runId}` &&
        res.request().method() === "GET",
    ),
    expand(report.getByRole("button", { name: /^Audit records$/u })),
  ]);
  assert.equal(recordResponse.status(), 200);
  assert.equal((await recordResponse.json()).execution, role ? "live-provider" : "synthetic");
  await expand(report.getByRole("button", { name: /^Show the run record/u }));
  const summary = section(page, "Run record");
  await summary
    .getByRole("definition")
    .filter({ hasText: role ? /^Live provider$/u : /^Synthetic test$/u })
    .waitFor();
  await summary.getByText(/^(?:\d+ min )?\d+ s$/u).waitFor();
  await summary.getByText(/^Report delivered /u).waitFor();
  const modules = section(page, "Module records");
  await expand(modules.getByRole("button", { name: /^Financial foundation\b/u }));
  await modules
    .getByRole("columnheader", { name: role ? "HTTP status" : "Adapter status", exact: true })
    .waitFor();
  assert.equal(await report.getByRole("progressbar").count(), 0);
  assert.equal(await modules.getByRole("columnheader", { name: "Settled USD" }).count(), 0);
  await assertNoPrices(report.locator("#evidence-record-run"));
  assert.equal(await fits(page), true);
  await summary.scrollIntoViewIfNeeded();
  await screenshot(page, artifacts, stem, "record");
}

/** Visual and DOM proof for Run progress, Resume modal, and Evidence › Record (`AK-DG10`). */
export async function checkDesignGrillS3a1b({ context, endpoint, run, artifacts, channel }) {
  const readings = [];
  const cases = [...CASES, ["light", 1440, "admin"], ["light", 1440, "analyst"]];
  for (const [theme, width, role] of cases) {
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    const stem = `${channel}-dg-s3a1b-${theme}-${width}${role ? `-${role}` : ""}`;
    const proof = { endpoint, run, artifacts, stem, role, theme };
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
      if (role) {
        await mockSignedIn(page, endpoint, run, role);
      } else {
        await page.goto(new URL(`/run/${encodeURIComponent(run)}`, endpoint).href);
        await page.locator(`html[data-theme=${theme}]`).waitFor();
        await checkProgress(page, "18 of 18 modules");
        await screenshot(page, artifacts, stem, "run");
      }
      await checkRecord(page, proof);
      await checkResume(page, proof);
      readings.push({ theme, width, ...(role ? { role } : {}), ok: true });
    } finally {
      await page.close();
    }
  }
  return readings;
}
