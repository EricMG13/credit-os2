import assert from "node:assert/strict";
import { chromium } from "playwright";
import { createIqArtifacts, startIqService } from "./iq-proof-harness.mjs";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const title = "Analyst inputs waiting for an issuer";
const empty = "No analyst input is waiting to be matched";
const stale = "This changed elsewhere and has been reloaded";
const guards = [];

async function start(resources, browser, scenario, options = {}) {
  const service = await startIqService(resources, { scenario, ...options });
  const guarded = new Set();
  const context = async (role) => {
    const found = await service.context(browser, role);
    if (!guarded.has(role)) {
      guarded.add(role);
      guards.push(await installOfflineGuard(found));
    }
    return found;
  };
  return { ...service, as: context };
}

// Writes the proof needs on another task's page are made through the API as the stated account.
async function call(service, role, method, route, data) {
  const context = await service.as(role);
  const response = await context.request.fetch(new URL(route, service.endpoint).href, {
    method,
    headers: { Origin: new URL(service.endpoint).origin },
    ...(data === undefined ? {} : { data }),
  });
  return { status: response.status(), body: await response.json() };
}

async function addNote(service, role, run, text) {
  const reply = await call(service, role, "POST", "/connected/iq/inputs", {
    kind: "note",
    run,
    text,
    publicConfirmed: true,
  });
  assert.equal(reply.status, 201, `The note on ${run} was accepted`);
  return reply.body;
}

async function openAdmin(service, artifacts, step) {
  const page = await (await service.as("admin")).newPage();
  await page.goto(new URL("/admin", service.endpoint).href);
  await page.getByRole("heading", { name: title, exact: true }).waitFor();
  await artifacts.capture(page, `${step}-admin`);
  return page;
}

const rowFor = (page, key) => page.getByRole("rowheader", { name: key, exact: true });
const named = (role, label) => (page, key) =>
  page.getByRole(role, { name: `${label} ${key}`, exact: true });
const picker = named("combobox", "Issuer for");
const reasonBox = named("textbox", "Reason for");
const moveButton = named("button", "Move");

async function pickAndExplain(page, key, issuerKey, state) {
  await picker(page, key).selectOption({ value: issuerKey });
  await page.getByText(state, { exact: true }).waitFor();
  await reasonBox(page, key).fill("Issuer confirmed by the desk");
}

async function overview(service, role, run, { present = [], absent = [] }, artifacts, step) {
  const page = await (await service.as(role)).newPage();
  try {
    await page.goto(new URL(`/report/${run}`, service.endpoint).href);
    await page.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    for (const text of present) await page.getByText(text, { exact: true }).waitFor();
    if (present.length === 0) await page.getByText("No analyst has commented yet").waitFor();
    for (const text of absent) assert.equal(await page.getByText(text, { exact: true }).count(), 0);
    await artifacts.capture(page, step);
  } finally {
    await page.close();
  }
}

async function checkS0Thirteen(resources, browser, artifacts) {
  const service = await start(resources, browser, "named");
  const note = "Cash generation is steady for P";
  await addNote(service, "a", "P0", note);
  await service.republish("renamed");
  const page = await openAdmin(service, artifacts, "s0-13-listed");
  try {
    await rowFor(page, "name:Example P").waitFor();
    await page.getByText(note, { exact: true }).waitFor();
    await picker(page, "name:Example P").locator("option", { hasText: "(id:x1)" }).waitFor();
    await overview(service, "a", "P1", { absent: [note] }, artifacts, "s0-13-p1-before");
    await pickAndExplain(page, "name:Example P", "id:x1", "no analyst view yet");
    await artifacts.capture(page, "s0-13-picked");
    await moveButton(page, "name:Example P").click();
    await page.getByText(empty, { exact: true }).waitFor();
    await artifacts.capture(page, "s0-13-moved");
    for (const run of ["P0", "P1"]) {
      await overview(service, "a", run, { present: [note] }, artifacts, `s0-13-${run}-after`);
    }
  } finally {
    await page.close();
  }
}

async function checkS0Fifteen(resources, browser, artifacts) {
  const service = await start(resources, browser, "renamed");
  const first = "First view of P on the renamed run";
  const second = "Second view of P on the replacing run";
  await addNote(service, "a", "P1", first);
  await service.republish("replaced");
  await addNote(service, "b", "R1", second);
  const page = await openAdmin(service, artifacts, "s0-15-replaced");
  try {
    await rowFor(page, "id:x1").waitFor();
    await page.getByText(first, { exact: true }).waitFor();
  } finally {
    await page.close();
  }
  await overview(service, "a", "R1", { present: [second], absent: [first] }, artifacts, "s0-15-r1");
  await service.republish("renamed");
  await overview(service, "a", "P1", { present: [first] }, artifacts, "s0-15-p1-back");
}

async function checkS0Seventeen(resources, browser, artifacts) {
  const service = await start(resources, browser, "three-names-a");
  const notes = {
    A1: "View on the first name",
    B1: "View on the second name",
    C1: "View on the third name",
  };
  for (const [run, text] of Object.entries(notes)) await addNote(service, "a", run, text);
  await service.republish("three-names-b");
  const fourth = "View on the shared issuer";
  await addNote(service, "b", "D1", fourth);
  const page = await openAdmin(service, artifacts, "s0-17-listed");
  try {
    const keys = ["name:Example P", "name:Example P Holdings", "name:Curated P"];
    for (const key of keys) await rowFor(page, key).waitFor();
    await artifacts.capture(page, "s0-17-three-rows");
    for (const [held, key] of keys.entries()) {
      await pickAndExplain(page, key, "id:x1", `has analyst views (${held + 1})`);
      await moveButton(page, key).click();
      await rowFor(page, key).waitFor({ state: "detached" });
    }
    await page.getByText(empty, { exact: true }).waitFor();
    await artifacts.capture(page, "s0-17-moved");
  } finally {
    await page.close();
  }
  await overview(
    service,
    "a",
    "D1",
    { present: [...Object.values(notes), fourth] },
    artifacts,
    "s0-17-d1",
  );
}

async function checkS0Nineteen(resources, browser, artifacts) {
  const service = await start(resources, browser, "named");
  const kept = "A view that stays on P";
  const gone = "A view that was withdrawn on P";
  await addNote(service, "b", "P0", kept);
  const written = await addNote(service, "a", "P0", gone);
  const route = `/connected/iq/inputs/${written.id}/withdraw`;
  const withdrawn = await call(service, "a", "POST", route, {
    rev: written.rev,
    reason: "Wrong issuer",
  });
  assert.equal(withdrawn.status, 200);
  await service.republish("renamed");
  const page = await openAdmin(service, artifacts, "s0-19");
  try {
    await rowFor(page, "name:Example P").waitFor();
    await page.getByText(kept, { exact: true }).waitFor();
    await page.getByText(/withdrawn by Analyst A/u).waitFor();
    await page.getByText(/Wrong issuer/u).waitFor();
    assert.equal(await page.getByText(gone).count(), 0);
  } finally {
    await page.close();
  }
}

async function checkS0TwentyThree(resources, browser, artifacts) {
  const service = await start(resources, browser, "named");
  await addNote(service, "a", "P0", "A view that will match");
  await service.republish("renamed");
  const page = await openAdmin(service, artifacts, "s0-23-before");
  try {
    await rowFor(page, "name:Example P").waitFor();
    await pickAndExplain(page, "name:Example P", "id:x1", "no analyst view yet");
    await service.republish("renamed-ambiguous");
    await moveButton(page, "name:Example P").click();
    const sentence = "This topic already belongs to a current issuer. Nothing was moved";
    await page.getByText(sentence, { exact: true }).waitFor();
    assert.equal(await page.getByText(stale, { exact: true }).count(), 0);
    await artifacts.capture(page, "s0-23-source-matched");
  } finally {
    await page.close();
  }
}

async function checkS0TwentyFour(resources, browser, artifacts) {
  const service = await start(resources, browser, "named");
  const older = "An older view of P";
  const newer = "A newer view of P";
  await addNote(service, "a", "P0", older);
  await service.republish("base");
  await addNote(service, "b", "P2", newer);
  const page = await openAdmin(service, artifacts, "s0-24");
  try {
    await rowFor(page, "name:Example P").waitFor();
    await pickAndExplain(page, "name:Example P", "id:xp", "has analyst views (1)");
    await artifacts.capture(page, "s0-24-picked");
    await moveButton(page, "name:Example P").click();
    await page.getByText(empty, { exact: true }).waitFor();
  } finally {
    await page.close();
  }
  await overview(service, "a", "P2", { present: [older, newer] }, artifacts, "s0-24-p2");
}

async function checkS0ThirtyOne(resources, browser, artifacts) {
  const service = await start(resources, browser, "g-named");
  const note = "A view of G written before the key changed";
  await addNote(service, "a", "G0", note);
  await service.republish("stale-x1");
  const page = await openAdmin(service, artifacts, "s0-31-listed");
  try {
    const key = "name:Example G";
    await rowFor(page, key).waitFor();
    await pickAndExplain(page, key, "id:x1", "no analyst view yet");
    await service.republish("stale-x2");
    await moveButton(page, key).click();
    await page.getByText(stale, { exact: true }).waitFor();
    await artifacts.capture(page, "s0-31-reloaded");
    await overview(service, "a", "P0", { absent: [note] }, artifacts, "s0-31-p0-before");
    await pickAndExplain(page, key, "id:x2", "no analyst view yet");
    await moveButton(page, key).click();
    await page.getByText(empty, { exact: true }).waitFor();
  } finally {
    await page.close();
  }
  await overview(service, "a", "P0", { present: [note] }, artifacts, "s0-31-p0-after");
}

async function checkS0ThirtyTwo(resources, browser, artifacts) {
  const service = await start(resources, browser, "base", { refusedStore: true });
  const page = await (await service.as("admin")).newPage();
  try {
    await page.goto(new URL("/admin", service.endpoint).href);
    const sentence = "The analyst inputs store was not made by this build. Analyst inputs are off";
    await page.getByText(sentence, { exact: true }).waitFor();
    await artifacts.capture(page, "s0-32-admin");
  } finally {
    await page.close();
  }
  const marks = await call(service, "a", "GET", "/connected/iq/marks");
  assert.equal(marks.status, 409);
  assert.equal(marks.body.error, "iq_unavailable");
  assert.equal(Object.hasOwn(marks.body, "reason"), false);
  const analyst = await (await service.as("a")).newPage();
  try {
    const context = analyst.waitForResponse(
      (reply) => new URL(reply.url()).pathname === "/connected/context",
    );
    await analyst.goto(new URL("/report/P2", service.endpoint).href);
    assert.equal((await (await context).json()).iq_inputs, false);
    await analyst.getByRole("heading", { name: "Overview", exact: true }).waitFor();
    await analyst.waitForLoadState("networkidle");
    assert.equal(await analyst.getByText("Analyst view", { exact: true }).count(), 0);
    await artifacts.capture(analyst, "s0-32-overview");
    await analyst.goto(new URL("/", service.endpoint).href);
    await analyst.waitForLoadState("networkidle");
    assert.equal(await analyst.getByText("Analyst view").count(), 0);
    assert.equal(await analyst.getByLabel("Analyst view").count(), 0);
    await artifacts.capture(analyst, "s0-32-library");
  } finally {
    await analyst.close();
  }
}

await using resources = new AsyncDisposableStack();
const artifacts = await createIqArtifacts();
console.log(`IQ proof artifacts: ${artifacts.directory}`);
const proxy = await createOfflineProxy();
resources.defer(() => proxy.close());
const browser = await chromium.launch({ proxy: proxy.settings });
resources.defer(() => browser.close());

await checkS0Thirteen(resources, browser, artifacts);
await checkS0Fifteen(resources, browser, artifacts);
await checkS0Seventeen(resources, browser, artifacts);
await checkS0Nineteen(resources, browser, artifacts);
await checkS0TwentyThree(resources, browser, artifacts);
await checkS0TwentyFour(resources, browser, artifacts);
await checkS0ThirtyOne(resources, browser, artifacts);
await checkS0ThirtyTwo(resources, browser, artifacts);
for (const guard of guards) guard.assertOffline();
