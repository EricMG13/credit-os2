import { afterEach, expect, it, vi } from "vitest";
import { adminApi } from "./adminApi";
import { deliverablesApi } from "./deliverablesApi";
import { iqEvidenceApi } from "./iqEvidenceApi";
import { notesApi } from "./notesApi";

const fetchMock = vi.fn<typeof fetch>();

function serve(body: object, status = 200) {
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockImplementation(() => Promise.resolve(Response.json(body, { status })));
}

function expectRequest(path: string, method = "GET", body?: object, csrf?: string) {
  const [url, init] = fetchMock.mock.lastCall ?? [];
  expect(url).toBe(path);
  expect(init?.method ?? "GET").toBe(method);
  expect(init?.cache).toBe("no-store");
  const headers = new Headers(init?.headers);
  expect(headers.get("Content-Type")).toBe(body ? "application/json" : null);
  expect(headers.get("X-CSRF-Token")).toBe(csrf ?? null);
  expect(init?.body).toBe(body ? JSON.stringify(body) : undefined);
}

afterEach(() => {
  fetchMock.mockReset();
  vi.unstubAllGlobals();
});

it("uses the market, IQ settings and Admin overview wire methods", async () => {
  const options = {
    path: "RV books/Desk & rates.xlsx",
    interval_minutes: 60,
    enabled: true,
    bands: {
      leverage: [5.5, 7],
      cover: [2.5, 2],
      fcf_debt: [5, 0],
      liquidity: [1.5, 1],
      covenant_headroom: [15, 5],
    },
  } satisfies Parameters<typeof adminApi.saveMarket>[0];
  const market = { options, stale: false, last_read: null, last_error: null, row_count: null };
  serve(market);
  expect(await adminApi.getMarket()).toEqual(market);
  expectRequest("/connected/admin/market");
  await adminApi.saveMarket(options);
  expectRequest("/connected/admin/market", "POST", options);
  const settings = { cap: 3, allowance: 5 };
  serve(settings);
  expect(await adminApi.saveIqSettings(settings)).toEqual(settings);
  expectRequest("/connected/iq/admin/settings", "PUT", settings);
  await adminApi.getOverview();
  expectRequest("/admin/api/overview");
});

it("encodes deliverable folders and sends revision versions and CSRF", async () => {
  const folder = "Issuer #1/2026?";
  const prefix = "/connected/deliverables/Issuer%20%231%2F2026%3F";
  expect(deliverablesApi.snapshotHref(folder)).toBe(`${prefix}/credit-snapshot.html`);
  expect(deliverablesApi.snapshotHref(folder, true)).toBe(
    `${prefix}/credit-snapshot.html?download=1`,
  );
  expect(() => deliverablesApi.snapshotHref("..")).toThrow("Invalid run folder");
  const review = { label: "Review", contradictions: [] };
  serve(review);
  const { signal } = new AbortController();
  expect(await deliverablesApi.getRecommendationReview(folder, signal)).toEqual(review);
  expectRequest(`${prefix}/recommendation-review.json`);
  expect(fetchMock.mock.lastCall?.[1]?.signal).toBe(signal);

  const snapshots = "/connected/deliverables/snapshot";
  const draft = { run_folder: "Issuer 1", run_digest: "pinned-digest" };
  serve({ id: 12, version: 1, state: "draft" });
  await deliverablesApi.createDraft(draft, "token");
  expectRequest(snapshots, "POST", draft, "token");
  await deliverablesApi.getRevision(12);
  expectRequest(`${snapshots}/12`);
  const changes: Parameters<typeof deliverablesApi.saveDraft>[1] = {
    base_version: 1,
    analyst_state: {
      schema: "credit-snapshot-analyst/1",
      initialMode: "edit",
      thesis: "Debt service is covered.",
      analystName: "Ada",
      reviewDate: "",
      portfolios: {},
      inputs: {},
      evMultiple: null,
      equityValue: null,
      assumptions: {
        base: { deltas: {}, cashSweep: false },
        downside: { deltas: {}, cashSweep: false },
      },
      manualOverrides: {},
    },
  };
  await deliverablesApi.saveDraft(12, changes, "token");
  expectRequest(`${snapshots}/12`, "POST", changes, "token");
  await deliverablesApi.publish(12, 2, "token");
  expectRequest(`${snapshots}/12/publish`, "POST", { base_version: 2 }, "token");
});

it("encodes the Notes filter and sends the draft and publication methods", async () => {
  serve({ notes: [] });
  const notes = "/connected/iq/notes";
  expect(await notesApi.list()).toEqual({ notes: [] });
  expectRequest(notes);
  await notesApi.list("Issuer & Co/#1?");
  expectRequest(`${notes}?issuer_id=Issuer%20%26%20Co%2F%231%3F`);
  const content = {
    title: "Liquidity",
    text: "Cash covers maturities.",
    mnpi_label: "private",
  } as const;
  const draft = { ...content, issuer_id: "issuer-a" };
  serve({ ...content, id: 7, rev: 1, status: "draft" });
  await notesApi.createDraft(draft);
  expectRequest(notes, "POST", draft);
  await notesApi.get(7);
  expectRequest(`${notes}/7`);
  await notesApi.saveDraft(7, { ...content, rev: 1 });
  expectRequest(`${notes}/7`, "PATCH", { ...content, rev: 1 });
  await notesApi.publish(7, 2);
  expectRequest(`${notes}/7/publish`, "POST", { rev: 2 });
  await notesApi.withdraw(7, 3);
  expectRequest(`${notes}/7/withdraw`, "POST", { rev: 3 });
});

it("preserves structured evidence, session evidence and tool event requests", async () => {
  const query = { issuerKey: "Issuer & Co", period: "FY 2026", terms_version: "1" };
  const evidence = { outcome: "use_run", dimensions: { period: "verified" } };
  serve(evidence);
  expect(await iqEvidenceApi.check(query)).toEqual(evidence);
  expectRequest("/connected/iq/evidence", "POST", query);
  const session = "/connected/iq/sessions/session%2F%23%3F";
  await iqEvidenceApi.checkSession("session/#?", { issuerKey: query.issuerKey });
  expectRequest(`${session}/evidence-check`, "POST", { issuerKey: query.issuerKey });
  await iqEvidenceApi.listToolEvents("session/#?", 4, 10);
  expectRequest(`${session}/tool-events?after=4&limit=10`);
  const { signal } = new AbortController();
  const page = { toolEvents: [], lastId: 0, more: false };
  serve(page);
  expect(await iqEvidenceApi.listToolEvents("session/#?", undefined, undefined, signal)).toEqual(
    page,
  );
  expectRequest(`${session}/tool-events?after=0&limit=200`);
  expect(fetchMock.mock.lastCall?.[1]?.signal).toBe(signal);
});

it("propagates refusals through the connected transport", async () => {
  serve({ error: "forbidden" }, 403);
  await expect(adminApi.getOverview()).rejects.toMatchObject({ status: 403, message: "forbidden" });
  await expect(adminApi.saveIqSettings({ cap: 3, allowance: 5 })).rejects.toMatchObject({
    status: 403,
    message: "forbidden",
  });
  await expect(notesApi.publish(7, 2)).rejects.toMatchObject({ status: 403, message: "forbidden" });
  await expect(iqEvidenceApi.check({ issuerKey: "issuer" })).rejects.toMatchObject({
    status: 403,
    message: "forbidden",
  });
  serve({ error: "version_conflict" }, 409);
  await expect(deliverablesApi.publish(12, 1, "token")).rejects.toMatchObject({
    status: 409,
    message: "version_conflict",
  });
});
