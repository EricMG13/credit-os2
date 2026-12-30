import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AppComposerPanel } from "./AppComposerPanel";
import { AppSharingPanel } from "./AppSharingPanel";
import type { AppShare } from "./appsApi";

const APPS = "/connected/iq/apps";
const APP = `${APPS}/review`;
const SHARES = `${APP}/shares`;
const VERSIONS = `${APP}/versions`;
const title = "Issuer review";
const block = { blockId: "metric", kind: "metric", order: 0, capabilityPin: { unavailable: true } };
const app = {
  appId: "review",
  version: 2,
  rev: 6,
  status: "private",
  accessRole: "owner",
  definition: { title, blocks: [block] },
  liveStatus: "current",
};
const share: AppShare = {
  shareId: "share-1",
  appId: app.appId,
  recipientId: 17,
  deskId: "credit",
  grantedVersion: 2,
  grantedRosterRev: 8,
  status: "active",
  revokedReason: null,
};
const fill = (label: RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
type Reply = (path: string, method: string) => Response | Promise<Response> | undefined;
function fixture(reply: Reply, saved: typeof app = app) {
  const defaults: Record<string, unknown> = {
    "/connected/iq/app-catalogue": { capabilities: [], methods: [], blockKinds: [] },
    [APPS]: { apps: [{ ...saved, title }] },
    [APP]: saved,
    [`${APPS}/preview`]: { modelCalls: 0, completionLabel: "Complete", blocks: [] },
  };
  const fetch = vi.fn((path: string, init?: RequestInit) => {
    const response = reply(path, init?.method ?? "GET");
    const status = path in defaults ? 200 : 404;
    return Promise.resolve(response ?? Response.json(defaults[path] ?? {}, { status }));
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
async function openApp() {
  render(<AppComposerPanel />);
  await screen.findByRole("option", { name: title });
  fill(/^Saved apps/, app.appId);
  expect(screen.getByRole("button", { name: "Sharing & Versions" })).toBeEnabled();
  await waitFor(() => expect(screen.getByLabelText(/^Title/)).toHaveValue(title));
  await waitFor(() => expect(screen.getByRole("button", { name: "Run preview" })).toBeEnabled());
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it.each([200, 503])("enforces the hold, revokes, and reloads (%i)", async (status) => {
  let finishReload: (response: Response) => void = vi.fn();
  const reload = new Promise<Response>((resolve) => {
    finishReload = resolve;
  });
  let rolledBack = false;
  let currentShare = share;
  const versions = [{ version: 1 }, { version: 2 }];
  const receipt = { appId: "review", status: "private", version: 1, rev: 7, replayed: false };
  const fetch = fixture((path, method) => {
    if (path === SHARES && method === "POST")
      return Response.json({ error: "sharing_held_pending_d04a" }, { status: 409 });
    if (path === `${SHARES}/share-1/revoke`) {
      currentShare = { ...share, status: "revoked", revokedReason: "owner_revoked" };
      return Response.json(currentShare);
    }
    if (path === `${APP}/rollback-pointer`) {
      rolledBack = true;
      return Response.json(receipt);
    }
    if (path === APP && rolledBack) return reload;
    if (path === SHARES) return Response.json({ shares: [currentShare] });
    if (path === VERSIONS && method === "POST") {
      versions.push({ version: 3 });
      return Response.json({ ...receipt, version: 3, rev: 8 });
    }
    if (path === VERSIONS) return Response.json({ versions });
  });
  await openApp();
  click("Run preview");
  await screen.findByText("Model calls: 0");
  click("Sharing & Versions");
  expect(screen.getByRole("button", { name: "Composer" })).toBeEnabled();
  expect(screen.getByText("current")).toBeVisible();
  expect(await screen.findByText("Recipient 17 · Desk credit · v2")).toBeVisible();
  fill(/^Recipient ID/, "21");
  fill(/^Desk ID/, "credit");
  fill(/^Expected roster rev/, "8");
  click("Share read-only version");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Template sharing is currently held pending D04a approval. Existing shares can still be inspected or revoked, and templates can be cloned privately.",
  );
  expect(screen.queryByText("Read-only version shared.")).toBeNull();
  click("Revoke");
  expect(await screen.findByText("revoked")).toBeVisible();
  expect(fetch).toHaveBeenCalledWith(
    `${SHARES}/share-1/revoke`,
    expect.objectContaining({ method: "POST", body: "{}" }),
  );
  click("Roll back pointer");
  await waitFor(() => {
    expect(fetch.mock.calls.filter(([path]) => path === APP)).toHaveLength(2);
  });
  expect(screen.getByRole("button", { name: "Composer" })).toBeDisabled();
  expect(screen.queryByRole("heading", { name: "review v1" })).toBeNull();
  const fresh = { ...app, ...receipt, liveStatus: "obsolete_capability_schema" };
  finishReload(Response.json(fresh, { status }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Composer" })).toBeEnabled());
  if (status === 200) {
    expect(await screen.findByText("obsolete_capability_schema")).toBeVisible();
    expect(screen.getByRole("heading", { name: "review v1" })).toBeVisible();
    click("Composer");
    click("Save version");
    click("Sharing & Versions");
    expect(await screen.findByText("v3", { exact: true })).toBeVisible();
  } else {
    const alert = await screen.findByText(/Rolled back app, but failed to reload its live state/);
    expect(alert).toHaveAttribute("role", "alert");
    click("Composer");
    expect(alert).toBeVisible();
    expect(screen.getByLabelText(/^Title/)).toHaveValue("");
    expect(screen.getByRole("list", { name: "Block order" })).toBeEmptyDOMElement();
    expect(screen.queryByText("Model calls: 0")).toBeNull();
    expect(screen.getByRole("button", { name: "Run preview" })).toBeDisabled();
    click("Sharing & Versions");
    expect(alert).toBeVisible();
    expect(screen.queryByText("current")).toBeNull();
    expect(screen.queryByRole("heading", { name: "review v1" })).toBeNull();
  }
  const raw = fetch.mock.calls.find(([path]) => path === `${APP}/rollback-pointer`)?.[1]?.body;
  expect(JSON.parse(typeof raw === "string" ? raw : "null") as unknown).toEqual({
    targetVersion: 1,
    expectedRev: 6,
    operationId: expect.any(String) as unknown,
  });
});

it.each(["shared", "desk_default"] as const)("lets %s clone privately", async (accessRole) => {
  const clone = { appId: "personal", version: 1, rev: 1, status: "private", replayed: false };
  const saved = { ...app, accessRole, liveStatus: "capability_unavailable" };
  const clonePath = `${APP}/clone`;
  let cloned = false;
  const fetch = fixture((path) => {
    if (path === clonePath) {
      cloned = true;
      return Response.json(clone);
    }
    if (path === APPS && cloned)
      return Response.json({
        apps: [
          { ...saved, title },
          { ...clone, title: "Private review" },
        ],
      });
  }, saved);
  await openApp();
  fetch.mockClear();
  for (const name of ["Save version", "Attach to screen"]) {
    expect(screen.getByRole("button", { name })).toBeDisabled();
    click(name);
  }
  expect(fetch).not.toHaveBeenCalled();
  click("Sharing & Versions");
  expect(screen.getByText("capability_unavailable")).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Version history" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Share read-only version" })).toBeNull();
  fill(/^New private app ID/, "personal");
  click("Clone to private copy");
  expect(await screen.findByText("Cloned to personal v1")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch).toHaveBeenCalledWith(clonePath, expect.objectContaining({ method: "POST" }));
  expect(fetch.mock.calls[1]?.[0]).toBe(APPS);
  const raw = fetch.mock.calls[0]?.[1]?.body;
  expect(JSON.parse(typeof raw === "string" ? raw : "null") as unknown).toEqual({
    newAppId: "personal",
    operationId: expect.any(String) as unknown,
  });
  click("Composer");
  expect(await screen.findByRole("option", { name: "Private review" })).toHaveValue(clone.appId);
});

it("withholds stale revoke actions if the share refresh fails", async () => {
  let revoked = false;
  fixture((path) => {
    if (path === `${SHARES}/share-1/revoke`) {
      revoked = true;
      return Response.json({ ...share, status: "revoked" });
    }
    if (path === SHARES)
      return revoked
        ? Response.json({ error: "unavailable" }, { status: 503 })
        : Response.json({ shares: [share] });
    if (path === VERSIONS) return Response.json({ versions: [{ version: 2 }] });
  });
  await openApp();
  click("Sharing & Versions");
  fireEvent.click(await screen.findByRole("button", { name: "Revoke" }));
  expect(await screen.findByText("Share revoked.")).toBeVisible();
  expect(await screen.findByRole("alert")).toHaveTextContent("Shares could not be loaded.");
  expect(screen.queryByRole("button", { name: "Revoke" })).toBeNull();
  expect(screen.getByRole("button", { name: "Retry shares" })).toBeEnabled();
});

it("replays an ambiguous rollback with the same operation ID and original revision", async () => {
  const rollbackPath = `${APP}/rollback-pointer`;
  const receipt = { version: 1, rev: 7 };
  let attempts = 0;
  const fetch = fixture((path) => {
    if (path === rollbackPath)
      return ++attempts === 1
        ? Response.json({ error: "unavailable" }, { status: 503 })
        : Response.json(receipt);
    if (path === APP && attempts > 0) return Response.json({ ...app, ...receipt });
    if (path === VERSIONS) return Response.json({ versions: [{ version: 1 }, { version: 2 }] });
    if (path === SHARES) return Response.json({ shares: [] });
  });
  await openApp();
  click("Sharing & Versions");
  fireEvent.click(await screen.findByRole("button", { name: "Roll back pointer" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The service is unavailable");
  click("Roll back pointer");
  expect(await screen.findByText("Rolled back to v1.")).toBeVisible();
  const writes = fetch.mock.calls.filter(([path]) => path === rollbackPath);
  expect(writes).toHaveLength(2);
  const raw = writes[0]?.[1]?.body;
  expect(JSON.parse(typeof raw === "string" ? raw : "null") as unknown).toEqual({
    targetVersion: 1,
    expectedRev: 6,
    operationId: expect.any(String) as unknown,
  });
  expect(writes[1]?.[1]?.body).toBe(raw);
});

it("makes no requests without a saved app", () => {
  const fetch = fixture(() => Response.json({}));
  render(<AppSharingPanel app={null} onReloadApp={vi.fn()} onBusyChange={vi.fn()} />);
  expect(screen.getByText("Save or open an app first.")).toBeVisible();
  expect(fetch).not.toHaveBeenCalled();
});
