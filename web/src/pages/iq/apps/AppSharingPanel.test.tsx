import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AppComposerPanel } from "./AppComposerPanel";
import { AppSharingPanel } from "./AppSharingPanel";
import type { AppShare, SavedApp } from "./appsApi";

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
  await waitFor(() => {
    expect(screen.getByLabelText(/^Title/)).toHaveValue(title);
    expect(screen.getByRole("button", { name: "Run preview" })).toBeEnabled();
  });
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
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Composer" })).toBeEnabled();
  });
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

it("withholds rollback while a post-clone listing is pending and clears a missing source", async () => {
  const copy = {
    appId: "personal",
    version: 1,
    rev: 1,
    status: "private",
    title: "Private review",
  };
  let cloned = false;
  let finishListing: (response: Response) => void = vi.fn();
  const pendingListing = new Promise<Response>((resolve) => {
    finishListing = resolve;
  });
  const fetch = fixture((path) => {
    if (path === `${APP}/clone`) {
      cloned = true;
      return Response.json(copy);
    }
    if (path === APPS && cloned) return pendingListing;
    if (path === VERSIONS) return Response.json({ versions: [{ version: 1 }, { version: 2 }] });
    if (path === SHARES) return Response.json({ shares: [] });
  });
  await openApp();
  click("Sharing & Versions");
  expect(await screen.findByRole("button", { name: "Roll back pointer" })).toBeEnabled();
  fill(/^New private app ID/, copy.appId);
  click("Clone to private copy");
  expect(await screen.findByText("Cloned to personal v1")).toBeVisible();
  await waitFor(() => {
    expect(fetch.mock.calls.filter(([path]) => path === APPS)).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Clone to private copy" })).toBeEnabled();
  });
  expect(screen.queryByRole("button", { name: "Roll back pointer" })).toBeNull();

  await act(async () => {
    finishListing(Response.json({ apps: [copy] }));
    await pendingListing;
  });
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This app is no longer available under your current access.",
  );
  click("Composer");
  expect(screen.getByLabelText(/^Title/)).toHaveValue("");
  expect(screen.getByLabelText(/^Saved apps/)).toHaveValue("");
  expect(screen.queryByRole("option", { name: title })).toBeNull();
  expect(screen.getByRole("option", { name: copy.title })).toHaveValue(copy.appId);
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

it("refreshes shares and versions on focus and keeps partially filled forms", async () => {
  let focused = false;
  let finishRefresh: () => void = vi.fn();
  const refresh = new Promise<void>((resolve) => {
    finishRefresh = resolve;
  });
  const fetch = fixture((path) => {
    if (path === SHARES)
      return focused
        ? refresh.then(() => Response.json({ shares: [{ ...share, status: "revoked" }] }))
        : Response.json({ shares: [share] });
    if (path === VERSIONS) {
      const versions = [{ version: 1 }, { version: 2 }];
      return focused
        ? refresh.then(() => Response.json({ versions: [...versions, { version: 3 }] }))
        : Response.json({ versions });
    }
  });
  await openApp();
  click("Sharing & Versions");
  expect(await screen.findByRole("button", { name: "Revoke" })).toBeEnabled();
  expect(await screen.findByRole("button", { name: "Roll back pointer" })).toBeEnabled();
  const fields: [RegExp, string][] = [
    [/^Recipient ID/, "21"],
    [/^Desk ID/, "credit"],
    [/^Expected roster rev/, "8"],
    [/^New private app ID/, "draft-copy"],
  ];
  for (const [label, value] of fields) fill(label, value);
  for (const path of [SHARES, VERSIONS])
    expect(fetch.mock.calls.filter(([url]) => url === path)).toHaveLength(1);
  focused = true;
  fireEvent.focus(window);
  await screen.findByText("Loading versions…");
  expect(screen.queryByRole("button", { name: "Revoke" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Roll back pointer" })).toBeNull();
  finishRefresh();
  expect(await screen.findByText("v3", { exact: true })).toBeVisible();
  expect(await screen.findByText("revoked")).toBeVisible();
  for (const [label, value] of fields) expect(screen.getByLabelText(label)).toHaveValue(value);
  for (const path of [SHARES, VERSIONS])
    expect(fetch.mock.calls.filter(([url]) => url === path)).toHaveLength(2);
});

it("reconciles the active pointer after a failed focus refresh and preserves both forms", async () => {
  let finishListing: (response: Response) => void = vi.fn();
  const pendingListing = new Promise<Response>((resolve) => {
    finishListing = resolve;
  });
  let focused = false;
  let listReads = 0;
  const fresh = { ...app, title, version: 3, rev: 7 };
  const rollbackPath = `${APP}/rollback-pointer`;
  const fetch = fixture((path) => {
    if (path === APPS) {
      listReads += 1;
      if (listReads === 2) return pendingListing;
      if (listReads > 2) return Response.json({ apps: [fresh] });
    }
    if (path === VERSIONS) {
      const versions = [{ version: 1 }, { version: 2 }];
      if (focused) versions.push({ version: 3 });
      return Response.json({ versions });
    }
    if (path === SHARES) return Response.json({ shares: [] });
    if (path === rollbackPath) return Response.json({ error: "unavailable" }, { status: 503 });
  });
  await openApp();
  fill(/^Title/, "Unsaved issuer review");
  click("Sharing & Versions");
  expect(await screen.findByText("Active")).toBeVisible();
  expect(screen.getByRole("heading", { name: "review v2" })).toBeVisible();
  const fields: [RegExp, string][] = [
    [/^New private app ID/, "draft-copy"],
    [/^Recipient ID/, "21"],
    [/^Desk ID/, "credit"],
    [/^Expected roster rev/, "8"],
    [/^Version \(optional\)/, "2"],
  ];
  for (const [label, value] of fields) fill(label, value);
  const expectUnknownPointer = () => {
    expect(screen.getByRole("heading", { name: /^review$/ })).toBeVisible();
    expect(screen.queryByText("current")).toBeNull();
    expect(screen.queryByText("Active")).toBeNull();
    expect(screen.queryByRole("button", { name: "Roll back pointer" })).toBeNull();
  };
  focused = true;
  fireEvent.focus(window);
  await screen.findByText("v3", { exact: true });
  expectUnknownPointer();
  await act(async () => {
    finishListing(Response.json({ error: "unavailable" }, { status: 503 }));
    await pendingListing;
  });
  expect(screen.getByText("Saved apps could not be refreshed.")).toBeVisible();
  expectUnknownPointer();

  click("Retry saved apps");
  expect(await screen.findByRole("heading", { name: "review v3" })).toBeVisible();
  const versions = within(screen.getByRole("list", { name: "Versions" }));
  const v3 = versions.getByText("v3", { exact: true }).closest("li");
  expect(v3).toHaveTextContent("Active");
  expect(screen.queryByText("current")).toBeNull();
  for (const [label, value] of fields) expect(screen.getByLabelText(label)).toHaveValue(value);
  click("Composer");
  expect(screen.getByLabelText(/^Title/)).toHaveValue("Unsaved issuer review");
  click("Sharing & Versions");
  const v2 = versions.getByText("v2", { exact: true }).closest("li");
  if (!v2) throw new Error("Missing v2 version row");
  fireEvent.click(within(v2).getByRole("button", { name: "Roll back pointer" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The service is unavailable");
  const raw = fetch.mock.calls.find(([path]) => path === rollbackPath)?.[1]?.body;
  expect(JSON.parse(typeof raw === "string" ? raw : "null") as unknown).toMatchObject({
    targetVersion: 2,
    expectedRev: 7,
  });
  expect(fetch.mock.calls.filter(([path]) => path === APP)).toHaveLength(1);
});

it("keeps the app open when sharing is refused for a recipient outside the desk", async () => {
  fixture((path, method) => {
    if (path === SHARES && method === "POST")
      return Response.json({ error: "cross_desk_forbidden" }, { status: 403 });
    if (path === SHARES) return Response.json({ shares: [] });
    if (path === VERSIONS) return Response.json({ versions: [{ version: 2 }] });
  });
  await openApp();
  click("Sharing & Versions");
  fill(/^Recipient ID/, "21");
  fill(/^Desk ID/, "credit");
  fill(/^Expected roster rev/, "8");
  click("Share read-only version");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "You and the recipient must both belong to the selected desk.",
  );
  expect(screen.getByRole("heading", { name: "review v2" })).toBeVisible();
  click("Composer");
  expect(screen.getByLabelText(/^Title/)).toHaveValue(title);
});

it.each([
  [200, "404 unavailable"],
  [404, "This app is no longer available under your current access."],
  [503, "Could not confirm app access. Try again."],
] as const)("rechecks the source after a clone 404 and gets HTTP %i", async (status, message) => {
  let cloned = false;
  const fetch = fixture(
    (path) => {
      if (path === `${APP}/clone`) {
        cloned = true;
        return Response.json({ error: "unavailable" }, { status: 404 });
      }
      if (cloned && path === APP && status !== 200)
        return Response.json({ error: "unavailable" }, { status });
      if (cloned && path === APPS && status === 404) return Response.json({ apps: [] });
    },
    { ...app, accessRole: "shared" },
  );
  await openApp();
  fill(/^Title/, "Unsaved issuer review");
  click("Sharing & Versions");
  fill(/^New private app ID/, "personal");
  click("Clone to private copy");
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  if (status === 404) {
    expect(screen.getByText("Save or open an app first.")).toBeVisible();
  } else {
    expect(screen.getByRole("heading", { name: "review v2" })).toBeVisible();
    expect(screen.getByLabelText(/^New private app ID/)).toHaveValue("personal");
  }
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Composer" })).toBeEnabled();
  });
  click("Composer");
  expect(screen.getByLabelText(/^Title/)).toHaveValue(
    status === 404 ? "" : "Unsaved issuer review",
  );
  expect(screen.getByLabelText(/^Saved apps/)).toHaveValue(status === 404 ? "" : "review");
  expect(fetch.mock.calls.filter(([path]) => path === APP)).toHaveLength(2);
});

it.each(["pending", "resolved"] as const)("reloads the current desk grant (%s)", async (state) => {
  const original = { ...app, accessRole: "shared", grantedVersion: 2 };
  const replacement = {
    ...original,
    accessRole: "desk_default",
    version: 3,
    grantedVersion: 3,
    rev: 7,
    definition: { ...app.definition, title: "Desk review" },
  };
  let finishListing: (response: Response) => void = vi.fn();
  const pendingListing = new Promise<Response>((resolve) => {
    finishListing = resolve;
  });
  let attempted = false;
  const fetch = fixture((path) => {
    if (path === `${APP}/clone`) {
      attempted = true;
      return Response.json({ error: "unavailable" }, { status: 404 });
    }
    if (path === APP && attempted) return Response.json(replacement);
    if (path === APPS && attempted) return pendingListing;
  }, original);
  await openApp();
  fill(/^Title/, "Old shared draft");
  click("Sharing & Versions");
  fill(/^New private app ID/, "personal");
  click("Clone to private copy");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Your access to this app changed; reloaded the current authorized version.",
  );
  expect(screen.getByRole("heading", { name: "review" })).toBeVisible();
  expect(screen.getByText("desk_default")).toBeVisible();
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Composer" })).toBeEnabled();
  });
  click("Composer");
  expect(screen.getByLabelText(/^Title/)).toHaveValue("Desk review");
  expect(screen.getByRole("option", { name: "Desk review" })).toHaveValue("review");
  expect(fetch.mock.calls.filter(([path]) => path === APP)).toHaveLength(2);

  if (state === "pending") {
    fill(/^Saved apps/, "");
    expect(screen.getByLabelText(/^Saved apps/)).toHaveValue("");
    expect(screen.queryByRole("option", { name: title })).toBeNull();
    expect(screen.getByRole("option", { name: "Desk review" })).toHaveValue("review");
  }
  await waitFor(() => {
    expect(fetch.mock.calls.filter(([path]) => path === APPS)).toHaveLength(2);
  });
  await act(async () => {
    finishListing(
      Response.json({ apps: [{ ...replacement, title: replacement.definition.title }] }),
    );
    await pendingListing;
  });
  expect(screen.queryByRole("option", { name: title })).toBeNull();
  expect(screen.getByRole("option", { name: "Desk review" })).toHaveValue("review");
  if (state === "resolved") {
    expect(screen.getByLabelText(/^Saved apps/)).toHaveValue("review");
    click("Sharing & Versions");
    expect(await screen.findByRole("heading", { name: "review v3" })).toBeVisible();
  }
});

it.each([
  [404, "404 unavailable"],
  ["network", "Could not confirm app access. Try again."],
] as const)("reports a standalone clone recheck failure (%s)", async (failure, message) => {
  fixture((path) => {
    if (path === `${APP}/clone`) return Response.json({ error: "unavailable" }, { status: 404 });
    if (path === APP) {
      if (failure === "network") return Promise.reject(new TypeError("Failed to fetch"));
      return Response.json({ error: "unavailable" }, { status: failure });
    }
  });
  render(
    <AppSharingPanel
      app={{ ...(app as SavedApp), accessRole: "shared" }}
      onReloadApp={vi.fn()}
      onBusyChange={vi.fn()}
    />,
  );
  fill(/^New private app ID/, "personal");
  click("Clone to private copy");
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.getByLabelText(/^New private app ID/)).toHaveValue("personal");
});

it("reuses the clone operation ID across ambiguous failures for the same IDs", async () => {
  const clonePath = `${APP}/clone`;
  let attempts = 0;
  const fetch = fixture(
    (path) => {
      if (path !== clonePath) return;
      attempts += 1;
      if (attempts === 1) return Promise.reject(new TypeError("Failed to fetch"));
      if (attempts === 2) return Response.json({ error: "unavailable" }, { status: 503 });
      return Response.json({ appId: "personal", version: 1, rev: 1, status: "private" });
    },
    { ...app, accessRole: "shared" },
  );
  await openApp();
  click("Sharing & Versions");
  fill(/^New private app ID/, "personal");
  const clone = screen.getByRole("button", { name: "Clone to private copy" });
  fireEvent.click(clone);
  for (const message of ["connection to the server failed", "The service is unavailable"]) {
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    await waitFor(() => {
      expect(clone).toBeEnabled();
    });
    fireEvent.click(clone);
  }
  expect(await screen.findByText("Cloned to personal v1")).toBeVisible();
  const writes = fetch.mock.calls
    .filter(([path]) => path === clonePath)
    .map(([, init]) => init?.body);
  expect(writes).toHaveLength(3);
  const first = writes[0];
  expect(JSON.parse(typeof first === "string" ? first : "null") as unknown).toEqual({
    newAppId: "personal",
    operationId: expect.any(String) as unknown,
  });
  expect(writes.slice(1)).toEqual([first, first]);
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
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Roll back pointer" })).toBeEnabled();
  });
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
