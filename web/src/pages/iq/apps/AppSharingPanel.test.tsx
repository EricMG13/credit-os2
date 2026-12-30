import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AppComposerPanel } from "./AppComposerPanel";
import { AppSharingPanel } from "./AppSharingPanel";
import type { AppShare } from "./appsApi";

const APPS = "/connected/iq/apps";
const APP = `${APPS}/review`;
const SHARES = `${APP}/shares`;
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
    [`${APP}/versions`]: { versions: [{ version: 1 }, { version: 2 }] },
  };
  const fetch = vi.fn((path: string, init?: RequestInit) => {
    const response = reply(path, init?.method ?? "GET");
    return Promise.resolve(
      response ?? Response.json(defaults[path] ?? {}, { status: path in defaults ? 200 : 404 }),
    );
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
  });

  await openApp();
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
  const fresh = { ...app, version: 1, rev: 7, liveStatus: "obsolete_capability_schema" };
  finishReload(Response.json(fresh, { status }));
  if (status === 200) {
    expect(await screen.findByText("obsolete_capability_schema")).toBeVisible();
    expect(screen.getByRole("heading", { name: "review v1" })).toBeVisible();
  } else {
    const alert = await screen.findByText("Rolled back to v1, but failed to reload live status.");
    expect(alert).toHaveAttribute("role", "alert");
    await waitFor(() => expect(screen.getByRole("button", { name: "Composer" })).toBeEnabled());
    click("Composer");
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
  const fetch = fixture(
    (path) => (path === `${APP}/clone` ? Response.json(clone) : undefined),
    saved,
  );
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
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledWith(`${APP}/clone`, expect.objectContaining({ method: "POST" }));
  const raw = fetch.mock.calls[0]?.[1]?.body;
  expect(JSON.parse(typeof raw === "string" ? raw : "null") as unknown).toEqual({
    newAppId: "personal",
    operationId: expect.any(String) as unknown,
  });
});

it("makes no requests without a saved app", () => {
  const fetch = fixture(() => Response.json({}));
  const props = { app: null, onReloadApp: vi.fn(), onBusyChange: vi.fn() };
  render(<AppSharingPanel {...props} transition={[false, vi.fn()]} />);
  expect(screen.getByText("Save or open an app first.")).toBeVisible();
  expect(fetch).not.toHaveBeenCalled();
});
