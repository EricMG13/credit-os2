import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AppComposerPanel } from "./AppComposerPanel";
import { AppSharingPanel } from "./AppSharingPanel";
import type { AppBlock, AppDefinition, AppShare, SavedApp } from "./appsApi";

const APPS = "/connected/iq/apps";
const APP = `${APPS}/review`;
const SHARES = `${APP}/shares`;
const VERSIONS = `${APP}/versions`;
const definition: AppDefinition = {
  schemaVersion: 1,
  title: "Issuer review",
  purpose: "Review issuers.",
  suggestedText: "",
  subjectType: "issuer",
  audienceRequest: "private",
  defaultCutoffPolicy: "as_of_date",
  outputType: "metric_summary",
  updatePolicy: "manual",
  inputs: [],
  blocks: [],
  essentialDisclosures: {
    preserveWarnings: true,
    preserveExclusions: true,
    preserveLimitations: true,
  },
};
const app: SavedApp = {
  appId: "review",
  version: 2,
  rev: 6,
  status: "private",
  accessRole: "owner",
  definition,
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

function fixture(reply: (path: string, method: string) => Response) {
  const fetch = vi.fn((path: string, init?: RequestInit) =>
    Promise.resolve(reply(path, init?.method ?? "GET")),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("keeps the D04a hold explicit, revokes a share, and reloads the rolled-back app", async () => {
  const { title } = definition;
  let current = app;
  let currentShare = share;
  const fetch = fixture((path, method) => {
    if (path === SHARES && method === "POST")
      return Response.json({ error: "sharing_held_pending_d04a" }, { status: 409 });
    if (path === `${SHARES}/share-1/revoke`) {
      currentShare = { ...share, status: "revoked", revokedReason: "owner_revoked" };
      return Response.json(currentShare);
    }
    if (path === `${APP}/rollback-pointer`) {
      current = { ...app, version: 1, rev: 7, liveStatus: "obsolete_capability_schema" };
      return Response.json({
        appId: "review",
        version: 1,
        rev: 7,
        status: "private",
        replayed: false,
      });
    }
    const replies: Record<string, unknown> = {
      "/connected/iq/app-catalogue": { capabilities: [], methods: [], blockKinds: [] },
      [APPS]: { apps: [{ ...app, title }] },
      [APP]: current,
      [SHARES]: { shares: [currentShare] },
      [VERSIONS]: { versions: [1, 2].map((version) => ({ version, definition, createdAt: "" })) },
    };
    return Response.json(replies[path] ?? {}, { status: path in replies ? 200 : 404 });
  });

  render(<AppComposerPanel />);
  await screen.findByRole("option", { name: title });
  fill(/^Saved apps/, app.appId);
  await waitFor(() => expect(screen.getByRole("textbox", { name: /^Title/ })).toHaveValue(title));
  click("Sharing & Versions");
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
  expect(await screen.findByText("obsolete_capability_schema")).toBeVisible();
  expect(screen.getByRole("heading", { name: "review v1" })).toBeVisible();
  expect(fetch.mock.calls.filter(([path]) => path === APP)).toHaveLength(2);
  const raw = fetch.mock.calls.find(([path]) => path === `${APP}/rollback-pointer`)?.[1]?.body;
  expect(JSON.parse(typeof raw === "string" ? raw : "null") as unknown).toEqual({
    targetVersion: 1,
    expectedRev: 6,
    operationId: expect.any(String) as unknown,
  });
});

it.each(["shared", "desk_default"] as const)("lets %s clone privately", async (accessRole) => {
  const fetch = fixture(() =>
    Response.json({ appId: "personal", version: 1, rev: 1, status: "private", replayed: false }),
  );
  const block: AppBlock = {
    blockId: "restricted",
    kind: "metric",
    order: 0,
    capabilityPin: { unavailable: true },
    optional: false,
    inputBindings: [],
    display: { density: "compact", showWarnings: true },
    methodRef: null,
    pauseRule: null,
  };
  render(
    <AppSharingPanel
      app={{
        ...app,
        accessRole,
        liveStatus: "capability_unavailable",
        definition: { ...definition, blocks: [block] },
      }}
    />,
  );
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
  render(<AppSharingPanel app={null} />);
  expect(screen.getByText("Save or open an app first.")).toBeVisible();
  expect(fetch).not.toHaveBeenCalled();
});
