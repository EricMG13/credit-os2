// Browser proof for IQ slice 0 Task 8: the Admin page's unmatched-input list (S0-13, S0-15, S0-17,
// S0-19, S0-23, S0-24, S0-31, S0-32) on the signed-in IQ proof service, as the stated accounts.
// Each step asserts text, role and accessible name, and writes a capture. Notes are written
// through the real IQ routes from a signed-in page; the Overview checks need the Overview's
// "Analyst view" block (Task 6). Run it on a cloud candidate, never on a laptop.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createIqArtifacts, startIqService } from "./iq-proof-harness.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";
import {
  EMPTY,
  NOTHING_WAITS,
  capture,
  captureBlock,
  park,
  runGuarded,
} from "./iq-proof-steps.mjs";

const STALE = "This changed elsewhere and has been reloaded";
const MATCHED = "This topic already belongs to a current issuer. Nothing was moved";
const NOT_THIS_BUILD =
  "The analyst inputs store was not made by this build. Analyst inputs are off";

const alertWith = (scope, text) => scope.getByRole("alert").filter({ hasText: text });

async function post(context, endpoint, path, body) {
  const page = await context.newPage();
  try {
    await page.goto(new URL("/", endpoint).href);
    return await page.evaluate(
      async ([route, payload]) => {
        const reply = await fetch(route, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        return { status: reply.status, body: await reply.json() };
      },
      [`/connected/iq${path}`, body],
    );
  } finally {
    await page.close();
  }
}

async function addNote(context, endpoint, run, text) {
  const reply = await post(context, endpoint, "/inputs", {
    kind: "note",
    run,
    text,
    publicConfirmed: true,
  });
  assert.equal(reply.status, 201, `A note on ${run} is accepted`);
  return reply.body;
}

async function overview(context, endpoint, folder) {
  const page = await context.newPage();
  await page.goto(new URL(`/report/${folder}`, endpoint).href);
  await park(page);
  await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
  const block = page.getByRole("region", { name: "Analyst view", exact: true });
  await block.waitFor();
  return { page, block };
}

async function expectNotes(context, endpoint, folder, shown, hidden, artifacts, step) {
  const { page, block } = await overview(context, endpoint, folder);
  try {
    for (const text of shown) {
      await block.getByText(text, { exact: true }).waitFor();
    }
    // With nothing shown to wait for, wait for the loaded empty block: while it still reads
    // "Loading analyst views", every absence check below would pass.
    if (shown.length === 0) await block.getByText(EMPTY, { exact: true }).waitFor();
    for (const text of hidden) {
      assert.equal(await block.getByText(text, { exact: true }).count(), 0, `${folder}: ${text}`);
    }
    if (artifacts) await captureBlock(artifacts, page, block, step);
  } finally {
    await page.close();
  }
}

async function openAdmin(context, endpoint) {
  const page = await context.newPage();
  await page.goto(new URL("/admin", endpoint).href);
  await park(page);
  const region = page.getByRole("region", { name: "Unmatched analyst inputs", exact: true });
  await region.waitFor();
  return { page, region };
}

// `has` is queried inside each row, so its locator starts from the page, not from the region.
const rowOf = (region, key) =>
  region.getByRole("row").filter({
    has: region.page().getByRole("rowheader", { name: key, exact: true }),
  });

async function pickIssuer(region, topic, issuerKey) {
  const picker = region.getByRole("combobox", { name: `Issuer for ${topic}`, exact: true });
  const value = await picker
    .locator("option")
    .filter({ hasText: `(${issuerKey})` })
    .getAttribute("value");
  assert.ok(value, `The picker offers the issuer ${issuerKey}`);
  await picker.selectOption(value);
  return picker;
}

async function move(region, topic, reason) {
  const button = region.getByRole("button", { name: `Move ${topic}`, exact: true });
  assert.equal(await button.isDisabled(), true, "Move waits for a reason");
  await region.getByRole("textbox", { name: `Reason for ${topic}`, exact: true }).fill(reason);
  assert.equal(await button.isDisabled(), false);
  await park(button.page());
  await button.click();
}

async function withService(resources, browser, options, run) {
  const service = await startIqService(resources, options);
  const contexts = {};
  const guards = [];
  for (const role of ["a", "b", "admin"]) {
    contexts[role] = await service.context(browser, role);
    guards.push(await installOfflineGuard(contexts[role]));
  }
  await runGuarded(() => run(service, contexts), guards);
}

async function s0_13(resources, browser, artifacts) {
  await withService(resources, browser, { scenario: "named" }, async (service, ctx) => {
    const { endpoint } = service;
    await addNote(ctx.a, endpoint, "P0", "Note n1");
    await service.republish("renamed");
    const { page, region } = await openAdmin(ctx.admin, endpoint);
    const row = rowOf(region, "name:Example P");
    await row.getByText("Note n1", { exact: true }).waitFor();
    await pickIssuer(region, "name:Example P", "id:x1");
    await region.getByText("no analyst view yet", { exact: true }).waitFor();
    await capture(artifacts, page, "s0-13-listed");
    await expectNotes(ctx.a, endpoint, "P1", [], ["Note n1"], artifacts, "s0-13-p1-before");
    await move(region, "name:Example P", "Issuer id confirmed");
    await region.getByText(NOTHING_WAITS, { exact: true }).waitFor();
    await capture(artifacts, page, "s0-13-moved");
    await page.close();
    for (const folder of ["P0", "P1"]) {
      await expectNotes(ctx.a, endpoint, folder, ["Note n1"], [], artifacts, `s0-13-${folder}`);
    }
  });
}

async function s0_15(resources, browser, artifacts) {
  await withService(resources, browser, { scenario: "renamed" }, async (service, ctx) => {
    const { endpoint } = service;
    await addNote(ctx.a, endpoint, "P1", "Note n1");
    await service.republish("replaced");
    await addNote(ctx.b, endpoint, "R1", "Note n2");
    const { page, region } = await openAdmin(ctx.admin, endpoint);
    await rowOf(region, "id:x1").getByText("Note n1", { exact: true }).waitFor();
    await capture(artifacts, page, "s0-15-listed");
    await page.close();
    await expectNotes(ctx.a, endpoint, "R1", ["Note n2"], ["Note n1"], artifacts, "s0-15-r1");
    await service.republish("renamed");
    await expectNotes(ctx.a, endpoint, "P1", ["Note n1"], [], artifacts, "s0-15-back");
  });
}

async function s0_17(resources, browser, artifacts) {
  await withService(resources, browser, { scenario: "three-names-a" }, async (service, ctx) => {
    const { endpoint } = service;
    const topics = [
      ["A1", "name:Example P", "Note n1"],
      ["B1", "name:Example P Holdings", "Note n2"],
      ["C1", "name:Curated P", "Note n3"],
    ];
    for (const [run, , text] of topics) await addNote(ctx.a, endpoint, run, text);
    await service.republish("three-names-b");
    await addNote(ctx.b, endpoint, "D1", "Note n4");
    const { page, region } = await openAdmin(ctx.admin, endpoint);
    for (const [, key, text] of topics) {
      await rowOf(region, key).getByText(text, { exact: true }).waitFor();
    }
    await capture(artifacts, page, "s0-17-listed");
    for (const [index, [, key]] of topics.entries()) {
      await pickIssuer(region, key, "id:x1");
      await region.getByText(`has analyst views (${String(index + 1)})`, { exact: true }).waitFor();
      await move(region, key, `Same issuer ${String(index + 1)}`);
      await rowOf(region, key).waitFor({ state: "detached" });
      if (index < topics.length - 1) {
        await rowOf(region, topics[index + 1][1]).waitFor();
        // The reloaded list is drawn now, not the loading skeleton: the moved topic is not in it.
        assert.equal(await rowOf(region, key).count(), 0, `${key} is no longer listed`);
        await capture(artifacts, page, `s0-17-moved-${String(index + 1)}`);
      }
    }
    await region.getByText(NOTHING_WAITS, { exact: true }).waitFor();
    await capture(artifacts, page, "s0-17-done");
    await page.close();
    await expectNotes(
      ctx.a,
      endpoint,
      "D1",
      ["Note n1", "Note n2", "Note n3", "Note n4"],
      [],
      artifacts,
      "s0-17-d1",
    );
  });
}

async function s0_19(resources, browser, artifacts) {
  await withService(resources, browser, { scenario: "named" }, async (service, ctx) => {
    const { endpoint } = service;
    const note = await addNote(ctx.b, endpoint, "P0", "Words that must not appear");
    const withdrawn = await post(ctx.b, endpoint, `/inputs/${String(note.id)}/withdraw`, {
      rev: note.rev,
      reason: "wrong issuer",
    });
    assert.equal(withdrawn.status, 200, "The note is withdrawn");
    await service.republish("replaced");
    const { page, region } = await openAdmin(ctx.admin, endpoint);
    const row = rowOf(region, "name:Example P");
    await row.getByText("Withdrawn", { exact: true }).waitFor();
    await row.getByText("Analyst B", { exact: true }).waitFor();
    await row.getByText("Reason: wrong issuer", { exact: true }).waitFor();
    assert.equal(await region.getByText("Words that must not appear").count(), 0);
    await capture(artifacts, page, "s0-19-withdrawn");
    await page.close();
  });
}

async function s0_23(resources, browser, artifacts) {
  await withService(resources, browser, { scenario: "mixed" }, async (service, ctx) => {
    const { endpoint } = service;
    await addNote(ctx.a, endpoint, "M1", "Note n1");
    await service.republish("base");
    const { page, region } = await openAdmin(ctx.admin, endpoint);
    await rowOf(region, "id:xm").getByText("Note n1", { exact: true }).waitFor();
    await pickIssuer(region, "id:xm", "id:xp");
    // The topic's key is a current issuer's again, and the picked run is still admitted, before
    // Move is pressed.
    await service.republish("mixed");
    await move(region, "id:xm", "Issuer id confirmed");
    await alertWith(region, MATCHED).waitFor();
    assert.equal(await alertWith(page, STALE).count(), 0);
    // The list was not reloaded: the topic is still listed with its note, where a reload would
    // drop it, its key being a current issuer's again.
    await rowOf(region, "id:xm").getByText("Note n1", { exact: true }).waitFor();
    await capture(artifacts, page, "s0-23-source-matched");
    await page.close();
    // Nothing moved on the server: the note is still its own issuer's, and the picked one has none.
    await expectNotes(ctx.a, endpoint, "M1", ["Note n1"], [], artifacts, "s0-23-m1-after");
    await expectNotes(ctx.a, endpoint, "P2", [], ["Note n1"], artifacts, "s0-23-p2-after");
  });
}

async function s0_24(resources, browser, artifacts) {
  await withService(resources, browser, { scenario: "named" }, async (service, ctx) => {
    const { endpoint } = service;
    await addNote(ctx.a, endpoint, "P0", "Note n1");
    await service.republish("base");
    await addNote(ctx.b, endpoint, "P2", "Note n2");
    await expectNotes(ctx.a, endpoint, "P2", ["Note n2"], ["Note n1"], artifacts, "s0-24-before");
    const { page, region } = await openAdmin(ctx.admin, endpoint);
    await rowOf(region, "name:Example P").getByText("Note n1", { exact: true }).waitFor();
    await pickIssuer(region, "name:Example P", "id:xp");
    await region.getByText("has analyst views (1)", { exact: true }).waitFor();
    await capture(artifacts, page, "s0-24-picked");
    await move(region, "name:Example P", "Issuer id confirmed");
    await region.getByText(NOTHING_WAITS, { exact: true }).waitFor();
    await page.close();
    await expectNotes(ctx.a, endpoint, "P2", ["Note n1", "Note n2"], [], artifacts, "s0-24-after");
  });
}

async function s0_31(resources, browser, artifacts) {
  await withService(resources, browser, { scenario: "g-named" }, async (service, ctx) => {
    const { endpoint } = service;
    await addNote(ctx.a, endpoint, "G0", "Note n1");
    await service.republish("stale-x1");
    const { page, region } = await openAdmin(ctx.admin, endpoint);
    await rowOf(region, "name:Example G").waitFor();
    await pickIssuer(region, "name:Example G", "id:x1");
    await capture(artifacts, page, "s0-31-picked");
    await service.republish("stale-x2");
    await move(region, "name:Example G", "Issuer id confirmed");
    await alertWith(page, STALE).waitFor();
    await rowOf(region, "name:Example G").waitFor();
    await capture(artifacts, page, "s0-31-reloaded");
    await expectNotes(ctx.a, endpoint, "P0", [], ["Note n1"], artifacts, "s0-31-p0-before");
    await pickIssuer(region, "name:Example G", "id:x2");
    await move(region, "name:Example G", "Issuer id confirmed");
    await region.getByText(NOTHING_WAITS, { exact: true }).waitFor();
    await page.close();
    await expectNotes(ctx.a, endpoint, "P0", ["Note n1"], [], artifacts, "s0-31-p0-after");
  });
}

async function s0_32(resources, browser, artifacts) {
  await withService(resources, browser, { refusedStore: true }, async (service, ctx) => {
    const { endpoint } = service;
    const admin = await ctx.admin.newPage();
    await admin.goto(new URL("/admin", endpoint).href);
    await park(admin);
    const region = admin.getByRole("region", { name: "Unmatched analyst inputs", exact: true });
    await region.getByText(NOT_THIS_BUILD, { exact: true }).waitFor();
    assert.equal(await region.getByRole("table").count(), 0);
    await capture(artifacts, admin, "s0-32-admin");
    await admin.close();

    const overviewPage = await ctx.a.newPage();
    // The Analyst view block waits for the service's context, which says whether analyst inputs
    // are on: its absence proves nothing until that reply has come and been drawn.
    const context = overviewPage.waitForResponse(
      (reply) => new URL(reply.url()).pathname === "/connected/context",
    );
    await overviewPage.goto(new URL("/report/P2", endpoint).href);
    await park(overviewPage);
    assert.equal(
      (await (await context).json()).iq_inputs,
      false,
      "The service says inputs are off",
    );
    await overviewPage.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    // Let the page draw from that reply: a frame, then the tasks queued behind it.
    await overviewPage.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0))),
    );
    assert.equal(
      await overviewPage.getByRole("region", { name: "Analyst view", exact: true }).count(),
      0,
    );
    await capture(artifacts, overviewPage, "s0-32-overview");
    await overviewPage.close();

    const library = await ctx.a.newPage();
    const libraryContext = library.waitForResponse(
      (reply) => new URL(reply.url()).pathname === "/connected/context",
    );
    await library.goto(new URL("/", endpoint).href);
    await park(library);
    assert.equal(
      (await (await libraryContext).json()).iq_inputs,
      false,
      "The service says inputs are off",
    );
    await library.getByRole("heading", { level: 1 }).first().waitFor();
    // The Library is drawn: a row exists, so the absences below are not true of a loading page.
    await library.getByRole("rowheader").first().waitFor();
    assert.equal(await library.locator("[data-outline]").count(), 0, "no analyst mark is drawn");
    assert.equal(await library.getByText("Analyst view", { exact: false }).count(), 0);
    assert.equal(await library.getByLabel(/analyst view/iu).count(), 0);
    await capture(artifacts, library, "s0-32-library");
    await library.close();
  });
}

await using resources = new AsyncDisposableStack();
const artifacts = await createIqArtifacts();
console.log(`IQ proof artifacts: ${artifacts.directory}`);
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const browser = await chromium.launch({ proxy: proxy.settings });
resources.defer(() => browser.close());

const steps = { s0_13, s0_15, s0_17, s0_19, s0_23, s0_24, s0_31, s0_32 };
const failures = [];
for (const [name, step] of Object.entries(steps)) {
  try {
    await step(resources, browser, artifacts);
    console.log(`PASS ${name}`);
  } catch (error) {
    failures.push(name);
    console.error(`FAIL ${name}: ${error instanceof Error ? error.message : String(error)}`);
  }
}
if (failures.length > 0) {
  console.error(`Failed steps: ${failures.join(", ")}`);
  process.exitCode = 1;
}
