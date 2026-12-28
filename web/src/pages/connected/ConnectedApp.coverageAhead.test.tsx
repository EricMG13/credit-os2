import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { sessionEndedStore } from "./api";
import { preloadPage } from "./connectedRoutes";
import { Coverage } from "./Coverage";
import { envelope, workbenchMeta } from "./workbench/invariantFixture";
import {
  fetchCoverageMeta,
  monitorQuerySpec,
  queryWithRevisionRecovery,
} from "./workbench/workbenchApi";

const META = "/connected/coverage/meta";
const QUERY = "/connected/coverage/query";
const ROWS = {
  rows: [{ key: "northbridge", name: "Northbridge" }],
  totalCount: 1,
  excludedCounts: { unverified: 0, preview: 0, missing: 0 },
};
const defaultBody = (snapshotRevision: string) =>
  JSON.stringify({
    snapshotRevision,
    scope: { kind: "all" },
    recommendationReference: { kind: "none" },
    periodKey: null,
    filter: null,
    page: { limit: 200 },
  });

function heldResponse() {
  let deliver!: (response: Response) => void;
  const promise = new Promise<Response>((resolve) => {
    deliver = resolve;
  });
  return { promise, deliver };
}

function serve(
  meta: () => Response | Promise<Response>,
  query: () => Response | Promise<Response> = () => envelope(ROWS),
) {
  const fetch = vi.fn<typeof globalThis.fetch>(async (url) => {
    if (typeof url !== "string") throw new Error("Expected a fixture URL");
    if (url === META) return meta();
    if (url === QUERY) return query();
    if (url === "/connected/session-check") return Response.json({}, { status: 401 });
    throw new Error(`Unexpected request: ${url}`);
  });
  vi.stubGlobal("fetch", fetch);
  return {
    reads: () => fetch.mock.calls.filter(([url]) => url === META).length,
    bodies: () => fetch.mock.calls.filter(([url]) => url === QUERY).map(([, init]) => init?.body),
    querySignal: () => fetch.mock.calls.find(([url]) => url === QUERY)?.[1]?.signal,
  };
}

async function waitForInitialQuery(request: ReturnType<typeof serve>) {
  await waitFor(() => {
    expect(request.bodies()).toEqual([defaultBody("fixture")]);
  });
}

afterEach(() => {
  window.history.replaceState(null, "", "/");
  sessionEndedStore.reset();
});

it("sends the exact Monitor query before Coverage mounts and uses its response once", async () => {
  const request = serve(() => envelope({ ...workbenchMeta, totalCount: 1 }));
  await preloadPage("/coverage/", true);
  await waitForInitialQuery(request);

  render(<Coverage readOnly />);
  expect(await screen.findByRole("heading", { name: "1 issuer in scope" })).toBeVisible();
  expect(request.reads()).toBe(1);
  expect(request.bodies()).toEqual([defaultBody("fixture")]);
});

it("issues one query when Coverage mounts before its metadata arrives", async () => {
  const pending = heldResponse();
  const request = serve(() => pending.promise);
  await preloadPage("/coverage", true);
  render(<Coverage readOnly />);
  expect(request.bodies()).toEqual([]);

  pending.deliver(envelope({ ...workbenchMeta, totalCount: 1 }));
  expect(await screen.findByRole("heading", { name: "1 issuer in scope" })).toBeVisible();
  expect(request.reads()).toBe(1);
  expect(request.bodies()).toEqual([defaultBody("fixture")]);
});

it("does not send the default query ahead for a saved view address", async () => {
  window.history.replaceState(null, "", "/coverage?view=desk");
  const request = serve(() => envelope(workbenchMeta));
  await preloadPage("/coverage", true);
  expect(request.bodies()).toEqual([]);
  render(<Coverage readOnly />);
  await waitForInitialQuery(request);
  expect(request.reads()).toBe(1);
});

it("fetches fresh metadata when an adopted query expires without a current revision", async () => {
  const meta = vi
    .fn(() =>
      Response.json({
        schemaVersion: 2,
        snapshotRevision: "current",
        warnings: [],
        data: { ...workbenchMeta, totalCount: 1 },
      }),
    )
    .mockImplementationOnce(() => envelope({ ...workbenchMeta, totalCount: 1 }));
  const query = vi
    .fn(() =>
      Response.json({ schemaVersion: 2, snapshotRevision: "current", warnings: [], data: ROWS }),
    )
    .mockImplementationOnce(() => Response.json({ error: "snapshot_expired" }, { status: 410 }));
  const request = serve(meta, query);
  await preloadPage("/coverage", true);
  await waitForInitialQuery(request);

  render(<Coverage readOnly />);
  expect(await screen.findByRole("heading", { name: "1 issuer in scope" })).toBeVisible();
  expect(request.reads()).toBe(2);
  expect(request.bodies()).toEqual([defaultBody("fixture"), defaultBody("current")]);
});

it("retries failed metadata with a fresh GET and then loads the Monitor", async () => {
  const meta = vi
    .fn(() => envelope({ ...workbenchMeta, totalCount: 1 }))
    .mockImplementationOnce(() => Response.json({ error: "service_busy" }, { status: 503 }));
  const request = serve(meta);
  await preloadPage("/coverage", true);
  render(<Coverage readOnly />);
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));

  expect(await screen.findByRole("heading", { name: "1 issuer in scope" })).toBeVisible();
  expect(request.reads()).toBe(2);
  expect(request.bodies()).toEqual([defaultBody("fixture")]);
});

it("keeps the adopted query alive when an earlier metadata consumer aborts", async () => {
  const pending = heldResponse();
  const meta = vi
    .fn<() => Response | Promise<Response>>(() => envelope(workbenchMeta))
    .mockImplementationOnce(() => pending.promise);
  const request = serve(meta);
  await preloadPage("/coverage", true);
  const first = new AbortController();
  const canceledRead = fetchCoverageMeta(first.signal).catch((error: unknown) => error);
  first.abort();
  expect((await fetchCoverageMeta()).snapshotRevision).toBe("fixture");
  const adopted = queryWithRevisionRecovery(monitorQuerySpec("fixture"), null, () => false);
  pending.deliver(envelope(workbenchMeta));

  expect(await canceledRead).toHaveProperty("name", "AbortError");
  expect((await adopted).data.rows).toEqual(ROWS.rows);
  expect(request.reads()).toBe(2);
  expect(request.bodies()).toEqual([defaultBody("fixture")]);
});

it("discards prefetched Coverage data on session end", async () => {
  const pending = heldResponse();
  const query = vi
    .fn<() => Response | Promise<Response>>(() => envelope(ROWS))
    .mockImplementationOnce(() => pending.promise);
  const request = serve(() => envelope(workbenchMeta), query);
  await preloadPage("/coverage", true);
  await waitForInitialQuery(request);

  await fetch("/connected/session-check");
  expect(sessionEndedStore.snapshot()).toBe(true);
  expect(request.querySignal()?.aborted).toBe(true);
  pending.deliver(envelope({ ...ROWS, rows: [{ key: "old", name: "Old" }] }));
  sessionEndedStore.reset();

  await fetchCoverageMeta();
  const reply = await queryWithRevisionRecovery(monitorQuerySpec("fixture"), null, () => false);
  expect(reply.data.rows).toEqual(ROWS.rows);
  expect(request.reads()).toBe(2);
  expect(request.bodies()).toEqual([defaultBody("fixture"), defaultBody("fixture")]);
});

it("aborts an adopted speculative request with its query consumer", async () => {
  const pending = heldResponse();
  const request = serve(
    () => envelope(workbenchMeta),
    () => pending.promise,
  );
  await preloadPage("/coverage", true);
  await fetchCoverageMeta();
  const controller = new AbortController();
  const canceledQuery = queryWithRevisionRecovery(
    monitorQuerySpec("fixture"),
    null,
    () => false,
    controller.signal,
  ).catch((error: unknown) => error);
  await waitForInitialQuery(request);
  controller.abort();
  expect(request.querySignal()?.aborted).toBe(true);
  pending.deliver(envelope(ROWS));
  expect(await canceledQuery).toHaveProperty("name", "AbortError");
});
