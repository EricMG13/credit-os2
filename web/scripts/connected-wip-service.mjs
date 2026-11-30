import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";

import { assertManifestMatches, verifyServedBundle } from "./source-provenance.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const python = path.join(
  project,
  ".venv",
  process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
);
const issuer = "Northbridge Synthetic Group";
const valuationRun = "synthetic-method-proof";

async function withFixture(mode, workspace, check) {
  const env = Object.fromEntries(
    ["PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "LANG"]
      .filter((k) => process.env[k])
      .map((k) => [k, process.env[k]]),
  );
  const child = spawn(python, ["-B", "-m", "proof.wip_service", mode, workspace], {
    cwd: project,
    env: { ...env, PYTHONPATH: path.join(project, "src") },
    stdio: ["pipe", "pipe", "inherit"],
  });
  const closed = new Promise((resolve, reject) => {
    child.once("close", resolve);
    child.once("error", reject);
  });
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  const timeout = setTimeout(() => child.kill(), 120000);
  try {
    const { value: endpoint } = await Promise.race([lines.next(), closed.then(() => ({}))]);
    assert.match(endpoint ?? "", /^http:\/\/127\.0\.0\.1:\d+$/u, "offline service did not start");
    const disable = async () => {
      child.stdin.write("disable\n");
      assert.equal((await lines.next()).value, "disabled");
    };
    const provenance = mode === "valuation" ? JSON.parse((await lines.next()).value) : null;
    return await check(endpoint, disable, provenance);
  } finally {
    child.stdin.end();
    try {
      assert.equal(await closed, 0, "offline service exited unsuccessfully");
    } finally {
      clearTimeout(timeout);
    }
  }
}

async function checkSignal(page, endpoint, disable, capture) {
  await page.goto(endpoint);
  const retainedReport = await page
    .getByRole("link", { name: /^Open .* — Northbridge Synthetic Group/u })
    .first()
    .getAttribute("href");
  assert.match(retainedReport, /^\/report\//u);
  const account = page.getByRole("button", { name: "Synthetic Analyst · Admin", exact: true });
  await account.click();
  const panel = page.getByRole("region", { name: "Account controls" });
  await panel.getByText("Admin profile · Local work-PC mode", { exact: true }).waitFor();
  assert.equal(await panel.getByRole("button", { name: "Sign out" }).count(), 0);
  await capture("local-account");
  await account.click();
  await page
    .getByRole("button", { name: /Show runs and detail for Northbridge Synthetic Group/u })
    .click();
  const discuss = page.getByRole("link", { name: `Discuss in Signal for ${issuer}` });
  assert.equal(
    await discuss.getAttribute("href"),
    "/signal?issuer=Northbridge%20Synthetic%20Group",
  );
  await discuss.click();
  await page.waitForURL(
    (url) => url.pathname === "/signal" && url.searchParams.get("issuer") === issuer,
  );
  const banner = page.getByRole("status").filter({ hasText: "Filtered from Credit OS Library" });
  await banner.getByText(issuer, { exact: true }).waitFor();
  assert.equal(await page.getByRole("textbox", { name: "Search stories" }).inputValue(), issuer);
  await capture("signal-inbound");
  await banner.getByRole("link", { name: "Open issuer room" }).click();
  await page.getByRole("heading", { level: 1, name: issuer, exact: true }).waitFor();
  assert.equal(new URL(page.url()).searchParams.has("issuer"), false);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: /^Channels: Northbridge Synthetic Group/u }).click();
  const card = page
    .getByRole("dialog", { name: "Channels" })
    .getByLabel(`Credit OS Library report: ${issuer}`);
  const open = card.getByRole("link", { name: "Open Credit Report" });
  assert.equal(await open.getAttribute("href"), retainedReport);
  await capture("signal-issuer-report");
  await open.click();
  await page.waitForURL((url) => url.pathname === retainedReport);
  await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
  await disable();
  const denied = await page.evaluate(async () => {
    const results = [];
    for (const route of ["/connected/library", "/signal/api/snapshot", "/auth/me"]) {
      const reply = await fetch(route, { cache: "no-store" });
      results.push({ route, status: reply.status, body: await reply.json() });
    }
    return results;
  });
  for (const result of denied) {
    assert.equal(result.status, 401);
    assert.deepEqual(result.body, { error: "sign in first" });
  }
  const refused = await page.goto(endpoint + retainedReport);
  assert.equal(refused.status(), 401);
  await page
    .getByText(/sign in first/u)
    .first()
    .waitFor();
  await capture("disabled-account");
  return {
    issuer,
    report: retainedReport,
    local_account: "Synthetic Analyst",
    disabled_account: denied,
  };
}

async function checkCard(page, heading, stated, recomputed) {
  const card = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: heading, exact: true }) })
    .last();
  await card.getByText("agreed", { exact: true }).waitFor();
  for (const [label, value] of [
    ["Stated", stated],
    ["Recomputed", recomputed],
  ]) {
    assert.equal(
      await card
        .locator("dt")
        .filter({ hasText: new RegExp(`^${label}$`, "u") })
        .locator("+ dd")
        .innerText(),
      value,
    );
  }
  return { heading, stated, recomputed };
}

async function checkValuation(page, endpoint, capture) {
  await page.setViewportSize({ width: 1440, height: 900 });
  const report = endpoint + "/report/" + valuationRun;
  await page.goto(report + "#modules/CP-3");
  const recovery =
    "At the alternative USD 450m enterprise value, USD 20m goes to administrative claims, USD 300m to the TLB, USD 130m to Senior Notes and USD 0m to equity. Senior Notes recover 65% of their USD 200m claim and remain the fulcrum.";
  await page.getByText(recovery, { exact: true }).first().waitFor();
  await capture("alternative-recovery");
  await page.goto(report + "#evidence/checks/CP-3");
  const agreed = page.locator("summary").filter({ hasText: /^agreed ·/u });
  await agreed.waitFor();
  if ((await agreed.locator("..").getAttribute("open")) === null) await agreed.click();
  const checks = [
    await checkCard(page, "Recovery waterfall · Alternative EV amount", "USD 450m", "450 USD m"),
    await checkCard(
      page,
      "Recovery waterfall · Alternative EV sensitivity",
      "Precedent EV USD 450m leaves fulcrum unchanged (Senior Notes).",
      "Senior Notes",
    ),
  ];
  await page.getByRole("combobox", { name: "Module", exact: true }).selectOption("CP-3D");
  checks.push(
    await checkCard(page, "T3E.2 · YTM", "6.00", "6 %"),
    await checkCard(page, "T3E.2 · Spread", "200", "200 bps"),
  );
  await page.getByRole("heading", { name: "T3E.2 · Spread", exact: true }).scrollIntoViewIfNeeded();
  await capture("par-bond-checks");
  return { run: valuationRun, recovery, checks };
}

async function checkServedBuild(page, endpoint, retained, routes, check) {
  const manifest = await page.request.get(endpoint + "/connected-assets/source-provenance.json", {
    maxRedirects: 0,
  });
  assert.equal(manifest.status(), 200);
  assertManifestMatches(await manifest.json(), retained);
  const pending = [];
  function observe(response) {
    const { origin, pathname } = new URL(response.url());
    if (origin !== endpoint || !/^\/connected-assets\/[^/]+\.(?:js|css)$/u.test(pathname)) return;
    const verify = async () => {
      assert.equal(response.status(), 200);
      return {
        path: pathname,
        sha256: verifyServedBundle(pathname, await response.body(), retained.built_bundles),
      };
    };
    // Attach a rejection handler immediately while the page continues to navigate.
    pending.push(Promise.allSettled([verify()]));
  }
  page.on("response", observe);
  try {
    const outcome = await check();
    const assets = (await Promise.all(pending)).flat().map((result) => {
      if (result.status === "rejected") throw result.reason;
      return result.value;
    });
    for (const expression of [...routes, /\.css$/u]) {
      assert.ok(
        assets.some((asset) => expression.test(asset.path)),
        `Missing loaded candidate bundle ${expression}`,
      );
    }
    return {
      ...outcome,
      served_build: {
        git_commit: retained.git_commit,
        git_tree: retained.git_tree,
        source_sha256: retained.source_sha256,
        assets,
      },
    };
  } finally {
    page.off("response", observe);
  }
}

/** Real browser, actual checked synthetic publication, no background pass or provider. */
export async function checkWipService({ workspace, context, artifacts, channel }) {
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  const capture = (name) =>
    page.screenshot({ path: path.join(artifacts, `${channel}-${name}.png`) });
  try {
    await page.setViewportSize({ width: 1440, height: 900 });
    const retained = JSON.parse(
      await readFile(path.join(project, "proof-artifacts/connected-build-manifest.json"), "utf8"),
    );
    const signal = await withFixture("signal", workspace, (endpoint, disable) =>
      checkServedBuild(page, endpoint, retained, [/ReportLibrary-/u, /SignalLive-/u], () =>
        checkSignal(page, endpoint, disable, capture),
      ),
    );
    const valuation = await withFixture(
      "valuation",
      workspace,
      async (endpoint, _disable, provenance) => {
        assert.equal(provenance.case_kind, "synthetic");
        assert.equal(provenance.execution, "synthetic");
        assert.deepEqual(provenance.modules, {
          "CP-1C": "Synthetic",
          "CP-3": "Synthetic",
          "CP-3D": "Synthetic",
        });
        return {
          ...(await checkServedBuild(page, endpoint, retained, [/ReportLibrary-/u], () =>
            checkValuation(page, endpoint, capture),
          )),
          provenance,
        };
      },
    );
    const evidence = {
      scope: "Synthetic browser proof with deterministic checks",
      signal,
      valuation,
    };
    await writeFile(
      path.join(artifacts, `${channel}-wip-services.json`),
      JSON.stringify(evidence, null, 2) + "\n",
    );
    return evidence;
  } finally {
    await page.close();
  }
}
