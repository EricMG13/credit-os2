import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AppComposerPanel } from "./AppComposerPanel";
import { validateApp } from "./appsApi";
import type { AppDefinition } from "./appsApi";

const APPS = "/connected/iq/apps";
const CATALOGUE = "/connected/iq/app-catalogue";
const APP = `${APPS}/review`;
const field = { fieldId: "oas_bps", schemaSha256: "a".repeat(64), label: "Dogwood spread" };
const srcBlock = { blockId: "src", kind: "metric", order: 0 };
const cmpBlock = { blockId: "cmp", kind: "comparison", order: 1 };
const definition = { title: "Relative value", blocks: [srcBlock, cmpBlock] };
const saved = { appId: "review", version: 1, rev: 1, status: "private", title: definition.title };
const catalogue = {
  capabilities: [{ connectorId: "conn_dogwood", activeVersion: 1, fields: [field] }],
  methods: [{ methodId: "ll-2-loan-grid", verificationStatus: "held", available: false }],
};
const label = "Unavailable under current access.";
const unavailable = { status: "unavailable", message: label, rows: [], warnings: [] };
const rows = [
  { issuerId: "a", valueText: "385", unit: "bp", period: "2026" },
  { issuerId: "b", valueText: null, status: "missing" },
  { issuerId: "c", valueText: "125", currency: "USD", scale: "millions", unit: "USD" },
  { issuerId: "d", valueText: "" },
  { issuerId: "e", valueText: "42", displayText: "" },
].map((row) => ({ displayText: null, status: "fresh", ...row }));
const src = { status: "available", blockId: "src", warnings: [], rows };
const sparse = { issuerId: "issuer_sparse", status: "not_recorded", displayText: "Not recorded" };
const cmp = {
  status: "sparse",
  blockId: "cmp",
  rows: [sparse],
  cohortMedian: "220",
  warnings: [],
  calculationBasis: {
    includedIssuerCount: 3,
    totalIssuerCount: 5,
    period: "2026",
    unit: "bp",
    scale: "1",
    currency: "USD",
    excludedCount: 3,
    exclusions: [
      { issuerId: "issuer_prior", period: "2025", reason: "period_mismatch" },
      { issuerId: "issuer_conflict", period: "2026", reason: "conflicting_values" },
      { issuerId: "issuer_conflict", period: "2026", reason: "conflicting_values" },
    ],
  },
};
const restrictedBlocks = [{ ...unavailable, blockId: "Dogwood conn_dogwood oas_bps" }, unavailable];
const previewReply = (restricted: boolean) => ({
  modelCalls: 0,
  ...(restricted
    ? { completionStatus: "incomplete", completionLabel: "Not complete", blocks: restrictedBlocks }
    : { completionStatus: "complete", completionLabel: "Complete", blocks: [src, cmp] }),
});

type Reply = (path: string, body: unknown) => Response | Promise<Response> | undefined;
function setup(redacted = false, reply?: Reply) {
  const requests: { path: string; body: unknown }[] = [];
  const opened = redacted
    ? { ...definition, blocks: [{ ...srcBlock, capabilityPin: { unavailable: true } }, cmpBlock] }
    : definition;
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    const body = typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined;
    requests.push({ path, body });
    const override = reply?.(path, body);
    if (override) return Promise.resolve(override);
    const restricted =
      body && typeof body === "object" && "simulateRestricted" in body && body.simulateRestricted;
    const replies: Record<string, unknown> = {
      [CATALOGUE]: catalogue,
      [APPS]: body ? { ...saved, appId: "new-review" } : { apps: [saved] },
      [APP]: {
        ...saved,
        definition: opened,
        liveStatus: redacted ? "capability_unavailable" : "current",
      },
      [`${APP}/versions`]: body ? { ...saved, version: 2, rev: 2 } : { versions: [] },
      [`${APP}/shares`]: { shares: [] },
      [`${APP}/screen-ref`]: { ...saved, version: 2, rev: 3 },
      [`${APPS}/preview`]: previewReply(restricted === true),
    };
    const status = path in replies ? 200 : 404;
    return Promise.resolve(Response.json(replies[path] ?? {}, { status }));
  });
  return { requests, ...render(<AppComposerPanel viewerId={1} />) };
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const click = (name: string, root: HTMLElement = document.body) =>
  fireEvent.click(within(root).getByRole("button", { name }));
const input = (label: string) => screen.getByLabelText(label, { exact: false });
const fill = (label: string, value: string) =>
  fireEvent.change(input(label), { target: { value } });
const order = () =>
  within(screen.getByRole("list", { name: "Block order" })).queryAllByRole("listitem");
const appUnavailable = "This app is no longer available under your current access.";
const notFound = () => Response.json({ error: "unavailable" }, { status: 404 });
function deferredResponse() {
  let finish: (response: Response) => void = vi.fn();
  const response = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  return {
    response,
    async resolve(value: Response) {
      await act(async () => {
        finish(value);
        await response;
      });
    },
  };
}
async function openSaved() {
  await screen.findByRole("option", { name: "Relative value" });
  fill("Saved apps", "review");
  await waitFor(() => {
    expect(input("Title")).toHaveValue("Relative value");
    expect(screen.getByRole("button", { name: "Run preview" })).toBeEnabled();
  });
}
async function retryAction(name: string) {
  const button = screen.getByRole("button", { name });
  await waitFor(() => {
    expect(button).toBeEnabled();
  });
  fireEvent.click(button);
}
it("previews reordered blocks, redacts restricted results, and reloads for a new viewer", async () => {
  const consoleError = vi.spyOn(console, "error");
  const { requests, rerender } = setup();
  await openSaved();
  expect(screen.getByRole("option", { name: /Dogwood spread/ })).toBeInTheDocument();
  expect(screen.getByText("ll-2-loan-grid").closest("li")).toHaveTextContent("Held");
  click("Move Up", order()[1]);
  fill("Issuers", "a, b, c, d, e, issuer_sparse");
  click("Run preview");
  await screen.findByText("Model calls: 0");
  const reordered = [cmpBlock, srcBlock].map((block, order) => ({ ...block, order }));
  expect(requests.at(-1)?.body).toMatchObject({ definition: { blocks: reordered } });
  const source = within(screen.getByRole("region", { name: "Source Preview" }));
  const headings = source.getAllByRole("heading", { level: 4 });
  expect(headings.map(({ textContent }) => textContent)).toEqual(["cmp", "src"]);
  const values = source.getAllByRole("listitem").map((row) => row.children.item(1)?.textContent);
  expect(values).toEqual(["Not recorded", "385 bp", "—", "USD 125 millions", "", ""]);
  for (const text of ["Complete", "Cohort median: 220", "Not recorded"])
    expect(screen.getByText(text)).toBeVisible();
  expect(source.getByText("2026")).toBeVisible();
  expect(source.getByText("Basis: 3 of 5 issuers · 2026, bp, 1, USD · Excluded: 3")).toBeVisible();
  expect(source.getByText("issuer_prior (2025): period mismatch")).toBeVisible();
  expect(source.getAllByText("issuer_conflict (2026): conflicting values")).toHaveLength(2);
  expect(consoleError).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("checkbox", { name: "Simulate restricted viewer" }));
  expect(screen.queryByText("Cohort median: 220")).toBeNull();
  click("Run preview");
  expect(await screen.findByText("Not complete")).toBeVisible();
  expect(screen.getByText(label)).toBeVisible();
  expect(screen.queryByText(/Basis:|period mismatch|2026|2025/)).toBeNull();
  expect(screen.getByRole("form", { name: "App composer" })).not.toHaveTextContent(
    /dogwood|oas_bps/i,
  );
  rerender(<AppComposerPanel viewerId={2} />);
  expect(screen.queryByText("Model calls: 0")).toBeNull();
  expect(screen.queryByDisplayValue("Relative value")).toBeNull();
  await screen.findByRole("option", { name: "Relative value" });
  fireEvent(window, new Event("focus"));
  await screen.findByRole("option", { name: "Relative value" });
  for (const path of [CATALOGUE, APPS])
    expect(requests.filter((request) => request.path === path)).toHaveLength(3);
});

it("drops edits without writes, then saves a version and attaches using its revision", async () => {
  const { requests } = setup();
  await openSaved();
  click("Move Down", order()[0]);
  fill("Title", "Unsaved");
  fill("Issuers", "issuer_a");
  click("Drop draft");
  expect(order()[0]).toHaveTextContent("metric");
  expect(input("Title")).toHaveValue("Relative value");
  expect(input("Issuers")).toHaveValue("");
  expect(requests.every(({ body }) => body === undefined)).toBe(true);
  fill("Title", "Updated");
  click("Save version");
  expect(await screen.findByText("Saved version 2.")).toBeVisible();
  const version = requests.find(({ path }) => path === `${APP}/versions`);
  expect(version?.body).toMatchObject({ expectedRev: 1, definition: { title: "Updated" } });
  fill("Screen ID", "screen-1");
  click("Attach to screen");
  expect(await screen.findByText("App attached to screen.")).toBeVisible();
  expect(requests.at(-1)?.body).toMatchObject({ screenId: "screen-1", expectedRev: 2 });
});

it.each(["conflict", "version", "revision"])(
  "reloads a pinned app and discards the preview on %s mismatch",
  async (mismatch) => {
    let updated = false;
    const { requests } = setup(false, (path) => {
      if (path === APP && updated)
        return Response.json({
          ...saved,
          version: 2,
          rev: 3,
          definition: { title: "Latest definition", blocks: [cmpBlock] },
          liveStatus: "current",
        });
      if (path === `${APPS}/preview`) {
        updated = true;
        if (mismatch === "conflict")
          return Response.json({ error: "stale_revision" }, { status: 409 });
        return Response.json({
          ...previewReply(false),
          appVersion: mismatch === "version" ? 2 : 1,
          appRev: mismatch === "revision" ? 3 : 1,
        });
      }
    });
    await openSaved();
    fill("Issuers", "issuer_a");
    click("Run preview");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This app was updated in another session; reloaded the latest version before previewing.",
    );
    expect(requests.find(({ path }) => path === `${APPS}/preview`)?.body).toMatchObject({
      appId: "review",
      expectedVersion: 1,
      expectedRev: 1,
      bindings: { issuers: ["issuer_a"], period: null, cutoffDate: null },
    });
    expect(requests.filter(({ path }) => path === APP)).toHaveLength(2);
    expect(input("Title")).toHaveValue("Latest definition");
    expect(input("Issuers")).toHaveValue("issuer_a");
    expect(order()).toHaveLength(1);
    expect(screen.queryByRole("region", { name: "Source Preview" })).toBeNull();
  },
);

it("preserves the same viewer's draft on focus and clears it if access is revoked", async () => {
  let revoked = false;
  const { requests } = setup(false, (path) => {
    if (revoked && path === CATALOGUE)
      return Response.json({ error: "forbidden" }, { status: 403 });
  });
  await openSaved();
  fill("Title", "Unsaved issuer review");
  fill("Add a field", "0");
  click("Move Up", order()[2]);
  fill("Issuers", "issuer_a, issuer_b");
  fill("Period", "2026");
  fill("Cutoff date", "2026-12-29T12:00:00Z");
  const form = screen.getByRole("form", { name: "App composer" });
  fireEvent.focus(window);
  await waitFor(() => {
    for (const path of [CATALOGUE, APPS])
      expect(requests.filter((request) => request.path === path)).toHaveLength(2);
  });
  expect(screen.getByRole("form", { name: "App composer" })).toBe(form);
  expect(input("Title")).toHaveValue("Unsaved issuer review");
  expect(order()).toHaveLength(3);
  expect(order()[1]).toHaveTextContent("Dogwood spread");
  expect(input("Issuers")).toHaveValue("issuer_a, issuer_b");
  expect(input("Period")).toHaveValue("2026");
  expect(input("Cutoff date")).toHaveValue("2026-12-29T12:00:00Z");
  click("Run preview");
  expect(await screen.findByRole("region", { name: "Source Preview" })).toBeVisible();
  revoked = true;
  fireEvent.focus(window);
  expect(await screen.findByRole("alert")).toHaveTextContent("You no longer have access");
  expect(screen.queryByRole("region", { name: "Source Preview" })).toBeNull();
  expect(screen.queryByRole("form", { name: "App composer" })).toBeNull();
  revoked = false;
  click("Retry app access");
  expect(await screen.findByLabelText("Saved apps")).toHaveValue("");
  expect(input("Title")).toHaveValue("");
  expect(input("Issuers")).toHaveValue("");
});

it.each([false, true])(
  "scopes a preview 404 to the selected saved app (edited: %s)",
  async (edited) => {
    let revoked = false;
    const { requests } = setup(false, (path) => {
      if (path === `${APPS}/preview`) {
        revoked = true;
        return notFound();
      }
      if (path === APP && revoked) return notFound();
      if (path === APPS && revoked) return Response.json({ apps: [] });
    });
    await openSaved();
    if (edited) fill("Title", "Local draft");
    click("Run preview");
    const alert = await screen.findByRole("alert");
    if (edited) {
      expect(alert).toHaveTextContent("This app or source is unavailable.");
      expect(input("Title")).toHaveValue("Local draft");
      expect(requests.filter(({ path }) => path === APPS)).toHaveLength(1);
    } else {
      expect(alert).toHaveTextContent(appUnavailable);
      expect(input("Title")).toHaveValue("");
      expect(order()).toHaveLength(0);
      await waitFor(() => {
        expect(screen.queryByRole("option", { name: "Relative value" })).toBeNull();
      });
      expect(requests.filter(({ path }) => path === APPS)).toHaveLength(2);
    }
    expect(requests.filter(({ path }) => path === APP)).toHaveLength(edited ? 1 : 2);
  },
);

it.each([
  ["Attach to screen", `${APP}/screen-ref`, "This screen is unavailable."],
  ["Run preview", `${APPS}/preview`, "This app or source is unavailable."],
])(
  "keeps the selected app and bindings after a %s 404 if the app still exists",
  async (action, endpoint, message) => {
    const { requests } = setup(false, (path) => {
      if (path === endpoint) return notFound();
    });
    await openSaved();
    fill("Screen ID", "missing-screen");
    fill("Issuers", "issuer_a");
    click(action);
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(input("Saved apps")).toHaveValue("review");
    expect(input("Title")).toHaveValue("Relative value");
    expect(input("Screen ID")).toHaveValue("missing-screen");
    expect(input("Issuers")).toHaveValue("issuer_a");
    expect(order()).toHaveLength(2);
    expect(requests.filter(({ path }) => path === APP)).toHaveLength(2);
    expect(requests.filter(({ path }) => path === APPS)).toHaveLength(1);
  },
);

it.each([
  ["Attach to screen", `${APP}/screen-ref`, "owner", 1],
  ["Run preview", `${APPS}/preview`, "shared", 1],
  ["Run preview", `${APPS}/preview`, "desk_default", 2],
] as const)(
  "reloads a changed grant after %s at %s for a %s source (rev %i)",
  async (action, endpoint, accessRole, rev) => {
    const refresh = deferredResponse();
    let attempted = false;
    const original = { ...saved, accessRole, grantedVersion: 1, rev, definition };
    const replacement = {
      ...original,
      accessRole: "desk_default",
      grantedVersion: 2,
      version: 2,
      rev: 2,
      definition: { title: "Desk review", blocks: [cmpBlock] },
    };
    const { requests } = setup(false, (path) => {
      if (path === APPS) return attempted ? refresh.response : Response.json({ apps: [original] });
      if (path === APP) return Response.json(attempted ? replacement : original);
      if (path === endpoint) {
        attempted = true;
        return notFound();
      }
    });
    await openSaved();
    fill("Screen ID", "screen-1");
    click(action);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your access to this app changed; reloaded the current authorized version.",
    );
    expect(input("Title")).toHaveValue("Desk review");
    expect(input("Saved apps")).toHaveValue("review");
    expect(screen.getByRole("option", { name: "Desk review" })).toHaveValue("review");
    expect(order()).toHaveLength(1);

    await waitFor(() => {
      expect(input("Saved apps")).toBeEnabled();
    });
    fill("Saved apps", "");
    expect(input("Saved apps")).toHaveValue("");
    expect(screen.queryByRole("option", { name: definition.title })).toBeNull();
    expect(screen.getByRole("option", { name: "Desk review" })).toHaveValue("review");
    await waitFor(() => {
      expect(requests.filter(({ path }) => path === APPS)).toHaveLength(2);
    });

    const latest = { ...replacement, title: "Latest desk review", grantedVersion: 3, rev: 3 };
    await refresh.resolve(Response.json({ apps: [latest] }));
    expect(screen.queryByRole("option", { name: "Desk review" })).toBeNull();
    expect(screen.getByRole("option", { name: "Latest desk review" })).toHaveValue("review");
  },
);

it("keeps the app and bindings when an attach 404 cannot be confirmed", async () => {
  let attempted = false;
  setup(false, (path) => {
    if (path === `${APP}/screen-ref`) {
      attempted = true;
      return notFound();
    }
    if (path === APP && attempted) return Response.json({ error: "unavailable" }, { status: 503 });
  });
  await openSaved();
  fill("Screen ID", "screen-1");
  fill("Issuers", "issuer_a");
  click("Attach to screen");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not confirm app access. Try again.",
  );
  expect(input("Saved apps")).toHaveValue("review");
  expect(input("Title")).toHaveValue("Relative value");
  expect(input("Screen ID")).toHaveValue("screen-1");
  expect(input("Issuers")).toHaveValue("issuer_a");
});

it("hides a missing saved app after a detail 404 and keeps the new draft", async () => {
  const listing = deferredResponse();
  let requested = false;
  const { requests } = setup(false, (path) => {
    if (path === APP) {
      requested = true;
      return notFound();
    }
    if (path === APPS && requested) return listing.response;
  });
  await screen.findByRole("option", { name: "Relative value" });
  fill("Title", "New draft");
  fill("Add a field", "0");
  fill("Saved apps", "review");
  expect(await screen.findByRole("alert")).toHaveTextContent(appUnavailable);
  expect(screen.queryByRole("option", { name: "Relative value" })).toBeNull();
  expect(input("Saved apps")).toHaveValue("");
  expect(input("Title")).toHaveValue("New draft");
  expect(order()).toHaveLength(1);
  await waitFor(() => {
    expect(requests.filter(({ path }) => path === APPS)).toHaveLength(2);
  });
  await listing.resolve(Response.json({ apps: [] }));
});

it.each([false, true])(
  "reconciles the selected app after opening another app returns 404 (still listed: %s)",
  async (stillListed) => {
    const other = { ...saved, appId: "other", title: "Other review" };
    const refresh = deferredResponse();
    let attempted = false;
    const { requests } = setup(false, (path) => {
      if (path === `${APPS}/${other.appId}`) {
        attempted = true;
        return notFound();
      }
      if (path === APPS)
        return attempted ? refresh.response : Response.json({ apps: [saved, other] });
    });

    await openSaved();
    fill("Title", "Unsaved issuer review");
    fill("Issuers", "issuer_a");
    expect(screen.getByRole("option", { name: other.title })).toHaveValue(other.appId);
    fill("Saved apps", other.appId);
    expect(await screen.findByRole("alert")).toHaveTextContent(appUnavailable);
    expect(screen.queryByRole("option", { name: other.title })).toBeNull();
    await waitFor(() => {
      expect(requests.filter(({ path }) => path === APPS)).toHaveLength(2);
    });

    await refresh.resolve(Response.json({ apps: stillListed ? [saved] : [] }));
    const options = within(input("Saved apps")).getAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual(
      stillListed ? ["New draft", saved.title] : ["New draft"],
    );
    expect(input("Saved apps")).toHaveValue(stillListed ? saved.appId : "");
    expect(input("Title")).toHaveValue(stillListed ? "Unsaved issuer review" : "");
    expect(input("Issuers")).toHaveValue(stillListed ? "issuer_a" : "");
  },
);

it("hides an invalidated app immediately and through a failed list retry until reauthorized", async () => {
  const refresh = deferredResponse();
  let revoked = false;
  let listingReads = 0;
  const { requests } = setup(false, (path) => {
    if (path === `${APP}/screen-ref`) {
      revoked = true;
      return notFound();
    }
    if (path === APP && revoked) return notFound();
    if (path === APPS && ++listingReads === 2) return refresh.response;
  });
  await openSaved();
  fill("Screen ID", "screen-1");
  click("Attach to screen");
  expect(await screen.findByRole("alert")).toHaveTextContent(appUnavailable);
  expect(input("Title")).toHaveValue("");
  expect(input("Saved apps")).toHaveValue("");
  expect(screen.queryByRole("option", { name: "Relative value" })).toBeNull();
  expect(requests.filter(({ path }) => path === APP)).toHaveLength(2);

  await refresh.resolve(Response.json({ error: "unavailable" }, { status: 503 }));
  expect(screen.getByText("Saved apps could not be refreshed.")).toBeVisible();
  expect(screen.queryByRole("option", { name: "Relative value" })).toBeNull();

  revoked = false;
  click("Retry saved apps");
  await openSaved();
  expect(screen.queryByText("Saved apps could not be refreshed.")).toBeNull();
});

it("invalidates a missing app during stale preview recovery with one detail recheck", async () => {
  let previewed = false;
  const { requests } = setup(false, (path) => {
    if (path === `${APPS}/preview`) {
      previewed = true;
      return Response.json({ error: "stale_revision" }, { status: 409 });
    }
    if (path === APP && previewed) return notFound();
    if (path === APPS && previewed) return Response.json({ apps: [] });
  });
  await openSaved();
  click("Run preview");
  expect(await screen.findByRole("alert")).toHaveTextContent(appUnavailable);
  expect(input("Title")).toHaveValue("");
  expect(requests.filter(({ path }) => path === APP)).toHaveLength(2);
});

it("explains how to recover when reloading a stale preview definition fails", async () => {
  let previewed = false;
  setup(false, (path) => {
    if (path === `${APPS}/preview`) {
      previewed = true;
      return Response.json({ error: "stale_revision" }, { status: 409 });
    }
    if (path === APP && previewed) return Promise.reject(new TypeError("Failed to fetch"));
  });
  await openSaved();
  click("Run preview");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This app changed in another session, but reloading it failed. Reopen it from Saved apps and try again.",
  );
  expect(input("Title")).toHaveValue("Relative value");
  expect(screen.queryByRole("region", { name: "Source Preview" })).toBeNull();
});

it("discards a late Composer preview after the selected app's sharing read reports a 404", async () => {
  let finishShares: (response: Response) => void = vi.fn();
  let finishPreview: (response: Response) => void = vi.fn();
  const shares = new Promise<Response>((resolve) => {
    finishShares = resolve;
  });
  const preview = new Promise<Response>((resolve) => {
    finishPreview = resolve;
  });
  const { requests } = setup(false, (path) => {
    if (path === `${APP}/shares`) return shares;
    if (path === `${APPS}/preview`) return preview;
  });
  await openSaved();
  click("Sharing & Versions");
  await screen.findByText("Loading shares…");
  click("Composer");
  click("Run preview");
  expect(requests.at(-1)?.path).toBe(`${APPS}/preview`);
  finishShares(Response.json({ error: "unavailable" }, { status: 404 }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This app is no longer available under your current access.",
  );
  await act(async () => {
    finishPreview(Response.json(previewReply(false)));
    await preview;
  });
  expect(input("Title")).toHaveValue("");
  expect(screen.queryByRole("region", { name: "Source Preview" })).toBeNull();
});

it.each([
  { version: 2, grantedVersion: 2, rev: 1 },
  { version: 1, grantedVersion: 1, rev: 2 },
])("reloads a recipient's definition on focus when the list changes to %j", async (next) => {
  const shared = { ...saved, accessRole: "shared", grantedVersion: 1 };
  let changed = false;
  const { requests } = setup(false, (path) => {
    const listed = changed ? { ...shared, ...next, title: "Updated grant" } : shared;
    if (path === APPS) return Response.json({ apps: [listed] });
    if (path === APP)
      return Response.json({
        ...listed,
        definition: changed ? { title: listed.title, blocks: [cmpBlock] } : definition,
        liveStatus: "current",
      });
  });
  await openSaved();
  click("Run preview");
  await screen.findByRole("region", { name: "Source Preview" });
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Run preview" })).toBeEnabled();
  });
  changed = true;
  fireEvent.focus(window);
  await waitFor(() => {
    expect(input("Title")).toHaveValue("Updated grant");
  });
  expect(input("Saved apps")).toHaveValue("review");
  expect(order()).toHaveLength(1);
  expect(screen.queryByRole("region", { name: "Source Preview" })).toBeNull();
  expect(requests.filter(({ path }) => path === APP)).toHaveLength(2);
});

it.each([false, true])(
  "honors a later focus revocation when an earlier detail reload resolves first: %s",
  async (detailFirst) => {
    const detail = deferredResponse();
    const revocation = deferredResponse();
    const shared = { ...saved, accessRole: "shared", grantedVersion: 1 };
    const grant = { ...shared, version: 2, grantedVersion: 2, rev: 2, title: "Updated grant" };
    let reads = 0;
    const { requests } = setup(false, (path) => {
      if (path === APPS) {
        reads += 1;
        if (reads === 3) return revocation.response;
        return Response.json({ apps: [reads === 1 ? shared : grant] });
      }
      if (path === APP) {
        if (reads > 1) return detail.response;
        return Response.json({ ...shared, definition, liveStatus: "current" });
      }
    });
    await openSaved();
    fireEvent.focus(window);
    await waitFor(() => {
      expect(requests.filter(({ path }) => path === APP)).toHaveLength(2);
    });
    expect(screen.getByText("Reloading the saved app…")).toBeVisible();
    fireEvent.focus(window);
    await waitFor(() => {
      expect(reads).toBe(3);
    });
    const reloaded = Response.json({
      ...grant,
      definition: { ...definition, title: grant.title },
      liveStatus: "current",
    });
    if (detailFirst) {
      await detail.resolve(reloaded);
      expect(input("Title")).toHaveValue(grant.title);
    }
    await revocation.resolve(Response.json({ apps: [] }));
    expect(screen.getByRole("alert")).toHaveTextContent(appUnavailable);
    if (!detailFirst) await detail.resolve(reloaded);
    expect(input("Title")).toHaveValue("");
    expect(input("Saved apps")).toHaveValue("");
    expect(order()).toHaveLength(0);
    expect(screen.queryByRole("option", { name: grant.title })).toBeNull();
  },
);

it("keeps the create receipt when a focus listing settles during Save as app", async () => {
  const stale = deferredResponse();
  const write = deferredResponse();
  const fresh = deferredResponse();
  const created = { ...saved, appId: "new-review", title: "New review" };
  let reads = 0;
  setup(false, (path, body) => {
    if (path !== APPS) return;
    if (body) return write.response;
    reads += 1;
    if (reads === 2) return stale.response;
    if (reads === 3) return fresh.response;
  });
  await screen.findByText("Held");
  fill("App ID", created.appId);
  fill("Title", created.title);
  fill("Add a field", "0");
  fireEvent.focus(window);
  await waitFor(() => {
    expect(reads).toBe(2);
  });
  click("Save as app");
  await stale.resolve(Response.json({ apps: [saved] }));
  await write.resolve(Response.json(created, { status: 201 }));
  expect(await screen.findByText("Saved version 1.")).toBeVisible();
  expect(input("Saved apps")).toHaveValue(created.appId);
  expect(input("Title")).toHaveValue(created.title);
  expect(screen.queryByRole("alert")).toBeNull();
  await fresh.resolve(Response.json({ apps: [saved, created] }));
  expect(input("Saved apps")).toHaveValue(created.appId);
});

it("creates a new app from a live field", async () => {
  const { requests } = setup();
  await screen.findByText("Held");
  fill("App ID", "new-review");
  fill("Title", "New review");
  fill("Add a field", "0");
  click("Save as app");
  expect(await screen.findByText("Saved version 1.")).toBeVisible();
  const write = requests.find(({ body }) => body);
  expect(write).toMatchObject({ path: APPS, body: { appId: "new-review" } });
});

it.each([false, true])(
  "replays an ambiguous create with the same generated app and operation IDs (Screen ID edited: %s)",
  async (editScreen) => {
    let attempts = 0;
    const { requests } = setup(false, (path, body) => {
      if (path === APPS && body && typeof body === "object" && "appId" in body) {
        if (++attempts === 1) return Promise.reject(new TypeError("Failed to fetch"));
        return Response.json({ ...saved, appId: body.appId }, { status: 201 });
      }
    });
    await screen.findByText("Held");
    fill("Title", "New review");
    fill("Add a field", "0");
    click("Save as app");
    expect(await screen.findByRole("alert")).toHaveTextContent("connection to the server failed");
    if (editScreen) {
      await waitFor(() => {
        expect(input("Screen ID")).toBeEnabled();
      });
      fill("Screen ID", "screen-1");
    }
    await retryAction("Save as app");
    expect(await screen.findByText("Saved version 1.")).toBeVisible();
    const writes = requests.filter(({ path, body }) => path === APPS && body);
    expect(writes).toHaveLength(2);
    expect(writes[0]?.body).toMatchObject({
      appId: expect.stringMatching(/^app-[a-f0-9-]{36}$/) as unknown,
      operationId: expect.stringMatching(/^[a-f0-9-]{36}$/) as unknown,
    });
    expect(writes[1]?.body).toEqual(writes[0]?.body);
  },
);

it.each([
  ["Save version", "versions", "Saved version 2."],
  ["Attach to screen", "screen-ref", "App attached to screen."],
])("replays an ambiguous %s write", async (action, endpoint, success) => {
  const target = `${APP}/${endpoint}`;
  let attempts = 0;
  const { requests } = setup(false, (path) => {
    if (path === target && ++attempts === 1)
      return Response.json({ error: "unavailable" }, { status: 503 });
  });
  await openSaved();
  fill("Screen ID", "screen-1");
  click(action);
  expect(await screen.findByRole("alert")).toHaveTextContent("The service is unavailable");
  await retryAction(action);
  expect(await screen.findByText(success)).toBeVisible();
  const writes = requests.filter(({ path }) => path === target);
  expect(writes).toHaveLength(2);
  expect(writes[0]?.body).toMatchObject({
    expectedRev: 1,
    operationId: expect.any(String) as unknown,
  });
  expect(writes[1]?.body).toEqual(writes[0]?.body);
});

it("keeps the unavailable status after saving an edited redacted clone", async () => {
  const { requests } = setup(true);
  await openSaved();
  fill("Title", "Edited clone");
  click("Save version");
  await screen.findByText("Saved version 2.");
  const version = requests.find(({ path }) => path === `${APP}/versions`);
  expect(version?.body).toMatchObject({
    definition: {
      title: "Edited clone",
      blocks: [{ capabilityPin: { unavailable: true } }, cmpBlock],
    },
  });
  click("Sharing & Versions");
  expect(screen.getByText("capability_unavailable")).toBeVisible();
});

it("returns structured validation refusals", async () => {
  const migrationPreview = { fieldChanges: { scale: ["1", "100"] } };
  const refusal = { code: "obsolete_capability_schema", path: "$.blocks[0]", message: "Obsolete" };
  const body = { valid: false, refusals: [refusal], migrationPreview };
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json(body, { status: 422 })));
  await expect(validateApp(definition as AppDefinition)).resolves.toEqual(body);
});
