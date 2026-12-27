import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { FilterDrawer, filterAst, withoutField } from "./FilterDrawer";
import { selectionFromSavedView } from "./ScopeBar";
import type { MetaPayload, SavedViewV2 } from "./workbenchTypes";
const json = Response.json.bind(Response);
const empty: [] = [];
const facets = { runSectors: empty, periods: empty, pathways: empty, currencies: empty };
const meta: MetaPayload = {
  ...facets,
  ratingBuckets: empty,
  instrumentCurrencies: empty,
  portfolios: empty,
  watchlists: empty,
  totalCount: 2,
  rvLoaded: true,
  signalState: null,
  runStates: ["Delivered"],
  taxonomy: { l1: empty, l2: empty, l3: empty, subGroup: empty, deskGroup: empty },
  recReferences: [{ kind: "standing", key: "clo", name: "CLO" }],
};
const view: SavedViewV2 = {
  id: "v1",
  owner: 1,
  revision: 3,
  schemaVersion: 2,
  name: "Desk view",
  shared: false,
  deskDefault: false,
  lens: "screener",
  subView: "issuers",
  scope: { kind: "watchlist", watchlistId: "private1" },
  recommendationReference: { key: "clo", kind: "standing" },
  period: { mode: "latest" },
  filter: { op: "and", children: [] },
  columns: ["issuer.name", "run.sector"],
  sort: ["run.sector", "taxonomy.l1"].map((field) => ({ field, dir: "asc" })),
  instrumentMatchMode: "same_tranche",
  notify: { membership: true, levels: [], news: false },
};
const never = () => new Promise<Response>(() => {});
const account = () => json({ account: { id: 1, display_name: "Ada", profile_type: "analyst" } });
const env = (data: object) =>
  json({ schemaVersion: 2, snapshotRevision: "r1", data, warnings: [] });
const body = (init?: RequestInit): unknown =>
  JSON.parse(typeof init?.body === "string" ? init.body : "");
function setup(
  screens: (url: string, init?: RequestInit) => Response | Promise<Response>,
  readAccount: () => Response | Promise<Response> = account,
  search?: string,
) {
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (url === "/connected/watchlists")
      return json({
        watchlists: [{ id: "private1", name: "Private", items: [], kind: "issuers" }],
      });
    if (url === "/auth/me") return readAccount();
    if (url.endsWith("/meta")) return env(meta);
    if (url.endsWith("/query")) {
      const rows = search ? [{ key: "desk-issuer", name: "Desk issuer" }] : [];
      return env({ rows, totalCount: rows.length, excludedCounts: {} });
    }
    return screens(url, init);
  });
  return render(<CoverageWorkbench initialSearch={new URLSearchParams(search)} />);
}
const menu = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Saved views (1)" }));
  return within(await screen.findByRole("dialog", { name: "Saved views" }));
};
const click = (name: string, query: Pick<typeof screen, "getByRole"> = screen) =>
  fireEvent.click(query.getByRole("button", { name }));
const saveCopy = (q: Pick<typeof screen, "getByLabelText" | "getByRole">) => {
  fireEvent.change(q.getByLabelText("Saved view name"), { target: { value: "Copy" } });
  click("Save view", q);
};
afterEach(cleanup);
afterEach(vi.unstubAllGlobals);
it("applies the linked saved view before showing its Screener", async () => {
  setup(() => json({ screens: [{ ...view, scope: { kind: "all" } }] }), account, "view=v1");
  const screener = await screen.findByRole("region", { name: "Screener workspace" });
  expect(within(screener).getByRole("columnheader", { name: "Sector" })).toBeVisible();
});
it("uses the v2 wire contract for private sharing, revision recovery and deletion", async () => {
  let latest = view;
  const share = "Switch scope and recommendation reference to shared/public before sharing.";
  const saves: SavedViewV2[] = [];
  setup((url, init) => {
    expect(new Headers(init?.headers).get("X-Coverage-Schema")).toBe("2");
    const method = init?.method ?? "GET";
    const suffix = method === "GET" || method === "POST" ? "" : "/v1";
    expect(url).toBe(`/connected/screens${suffix}?schema=2`);
    if (method === "GET") return json({ screens: [latest] });
    if (method === "DELETE") return json({ deleted: view.id });
    const sent = body(init) as SavedViewV2;
    saves.push(sent);
    if (method === "POST") return json({ error: "share_policy", message: share }, { status: 400 });
    const conflict = { error: "revision_conflict", message: "screen revision changed" };
    return sent.revision === 4 ? json({ ...view, revision: 5 }) : json(conflict, { status: 409 });
  });
  click(view.name, await menu());
  await screen.findByText("No issuers match current filters");
  const q = await menu();
  expect(q.queryByLabelText("Desk default")).toBeNull();
  fireEvent.click(q.getByLabelText("Shared"));
  saveCopy(q);
  await q.findByText(share);
  expect(saves[0]).toMatchObject({
    shared: true,
    scope: view.scope,
    sort: view.sort,
    columns: view.columns,
  });
  click("Edit", q);
  click("Cancel edit", q);
  expect(q.getByRole("button", { name: "Save view" })).toBeVisible();
  expect(q.queryByRole("button", { name: "Save changes" })).toBeNull();
  click("Edit", q);
  click("Save changes", q);
  await q.findByText("This view changed elsewhere.");
  latest = { ...view, revision: 4, name: "Updated" };
  click("Reload latest", q);
  await q.findByText("Updated");
  click("Save changes", q);
  await q.findByText(view.name);
  expect(saves.slice(1).map((body) => body.revision)).toEqual([3, 4]);
  click("Delete", q);
  click("Confirm delete", q);
  await q.findByText("No saved views yet.");
});
it("U13-C03 explains membership notifications with owner-only Edit and Delete", async () => {
  const desk = { ...view, name: "Desk sample" };
  const shared = {
    ...view,
    id: "v2",
    owner: 2,
    scope: { kind: "all" },
    shared: true,
    notify: undefined,
  };
  setup((url, init) => {
    expect(url).toBe("/connected/screens?schema=2");
    expect(init?.method ?? "GET").toBe("GET");
    return json({ screens: [desk, shared] });
  });
  fireEvent.click(await screen.findByRole("button", { name: "Saved views (2)" }));
  const q = within(await screen.findByRole("dialog", { name: "Saved views" }));
  const deskRow = q.getByRole("button", { name: "Desk sample" }).closest("li");
  const sharedRow = q.getByRole("button", { name: view.name }).closest("li");
  if (!deskRow || !sharedRow) throw new Error("Expected owner and shared saved view rows");

  const owner = within(deskRow);
  const edit = await owner.findByRole("button", { name: /^Edit\b/u });
  expect(owner.getByRole("button", { name: /^Delete\b/u })).toBeVisible();
  const restricted = /^(?:Edit|Delete|Set default)\b/u;
  expect(within(sharedRow).queryByRole("button", { name: restricted })).toBeNull();
  fireEvent.click(edit);
  expect(q.getByLabelText("Saved view name")).toHaveValue("Desk sample");
  const membership = q.getByRole("checkbox", {
    name: /\bmembership\b|\b(?:enters?|joins?|added)\b.*\b(?:leaves?|exits?|removed)\b/iu,
  });
  expect(membership).toBeVisible();
  expect(membership).toBeChecked();
  expect(membership).toHaveAttribute("name", "membership");
  click("Cancel edit", q);
  expect(q.queryByRole("button", { name: "Save changes" })).toBeNull();
});

it("keeps owner controls and stale views hidden during pending reads", async () => {
  let reads = 0;
  const r = setup(() => (++reads === 1 ? json({ screens: [view] }) : never()), never);
  const q = await menu();
  expect(q.queryByText("Alerts on")).toBeNull();
  expect(q.queryByRole("button", { name: /Edit|Delete/ })).toBeNull();
  r.rerender(<CoverageWorkbench readOnly />);
  r.rerender(<CoverageWorkbench />);
  expect(reads).toBe(2);
  expect(screen.queryByRole("button", { name: /Saved views/ })).toBeNull();
});
it("round-trips range, trend lens and tranche matching through a new save", async () => {
  const period = { mode: "range", start: "FY:2022-Q4", end: "FY:2024-Q4" };
  const lens = "charts_compare";
  const context = { lens, subView: "trends", instrumentMatchMode: "any_tranche", period };
  setup((_, init) => {
    if (init?.method !== "POST") return json({ screens: [{ ...view, ...context }] });
    expect(body(init)).toMatchObject(context);
    return json({ ...view, ...context, id: "v2", name: "Copy" });
  });
  click(view.name, await menu());
  await screen.findByText("This saved period or tranche match is unavailable here.");
  const q = await menu();
  saveCopy(q);
  await q.findByText("Copy");
});
const eq = (field: string, value: string | boolean | number, includeMissing?: boolean) =>
  ({ op: "eq", field, value, includeMissing }) as const;
const restore = (...children: SavedViewV2["filter"][]) =>
  selectionFromSavedView({ ...view, filter: { op: "and", children } }, meta);
it.each(["rec", "cp2"])("restores a reordered %s heatmap outside its base cohort", (schema) => {
  const score = (axis: string, value: number, includeMissing?: boolean) =>
    eq(schema === "rec" ? `rec.${axis}_score` : `cp2.scores.${axis}`, value, includeMissing);
  const state = eq("run.state", "Delivered");
  const children = [score("valuation", 3, false), state, score("credit", 2)];
  const { filters } = restore(...children);
  const includingMissing = [score("valuation", 3, true), state, score("credit", 2)];
  const { heatmap, leaves } = restore(...includingMissing).filters;
  expect([heatmap, leaves]).toEqual([undefined, includingMissing]);
  expect(filters.heatmap).toEqual({ credit: 2, valuation: 3 });
  expect(filterAst(withoutField(filters, "heatmap"))).toEqual(state);
  expect(restore(...children, score("credit", 1)).filters.heatmap).toBeUndefined();
});
it("restores editable completeness OR and preserves unrelated groups", async () => {
  const sector = eq("run.sector", "Tech");
  const flags = ["creditAssessment", "forecast"].map((key) => eq(`completeness.${key}`, true));
  const range = { op: "between", field: "cp1.ratio.net_lev", min: 4, max: null } as const;
  const other: SavedViewV2["filter"][] = [
    { op: "not", child: sector },
    { op: "or", children: [sector, eq("rating.bucket", "BBB")] },
  ];
  const { filters, reference } = restore(sector, range, { op: "or", children: flags }, ...other);
  expect(reference.label).toBe("Standing · CLO");
  const apply = vi.fn();
  render(<FilterDrawer meta={meta} filters={filters} onApply={apply} />);
  click("Filters 5");
  const applied = within(await screen.findByRole("group", { name: "Applied filters" }));
  expect(applied.getByText(/NOT \(Run sector is Tech\)/)).toBeVisible();
  expect(applied.getByText(/Run sector is Tech OR Rating bucket is BBB/)).toBeVisible();
  expect(applied.queryByText("Saved predicates")).toBeNull();
  expect(await screen.findByRole("button", { name: "OR", pressed: true })).toBeVisible();
  expect(screen.getByLabelText("Has Forecast")).toBeChecked();
  const assessment = screen.getByLabelText("Has Credit Assessment");
  expect(assessment).toBeChecked();
  fireEvent.click(assessment);
  click("Apply");
  expect(apply.mock.calls[0]?.[0]).toEqual({
    heatmap: undefined,
    leaves: [sector, range, flags[1]],
    completeness: "or",
    extra: other,
  });
});
it("M6 a pending save elsewhere does not pull focus back to a confirming row's Cancel", async () => {
  setup((_url, init) => (init?.method === "POST" ? never() : json({ screens: [view] })));
  const q = await menu();
  click("Delete", q);
  const cancel = q.getByRole("button", { name: "Cancel" });
  await waitFor(() => {
    expect(cancel).toHaveFocus();
  });
  const name = q.getByLabelText("Saved view name");
  act(() => {
    name.focus();
  });
  fireEvent.change(name, { target: { value: "Copy" } });
  click("Save view", q);
  await waitFor(() => {
    expect(q.getByRole("button", { name: "Save view" })).toBeDisabled();
  });
  expect(name).toHaveFocus();
  expect(q.getByText('Delete "Desk view"?')).toBeVisible();
});

const focusOn = (el: HTMLElement) => {
  act(() => {
    el.focus();
  });
};

it("B07-F09 groups the inline delete prompt with Confirm delete and Cancel", async () => {
  setup(() => json({ screens: [view] }));
  const q = await menu();
  click("Delete", q);
  const prompt = q.getByText('Delete "Desk view"?');
  const promptId = prompt.getAttribute("id");
  expect(promptId).toBeTruthy();
  expect(q.getByRole("group", { name: 'Delete "Desk view"?' })).toBeVisible();
  for (const name of ["Confirm delete", "Cancel"]) {
    expect(q.getByRole("button", { name })).toHaveAttribute("aria-describedby", promptId);
  }
});

it("D1587 returns focus to Delete after a failed delete when activeElement sits on the enclosing dialog", async () => {
  let failDelete: () => void = () => undefined;
  setup((_url, init) =>
    init?.method === "DELETE"
      ? new Promise<Response>((_, reject) => {
          failDelete = () => {
            reject(new Error("delete failed"));
          };
        })
      : json({ screens: [view] }),
  );
  const q = await menu();
  const dialog = screen.getByRole("dialog", { name: "Saved views" });
  click("Delete", q);
  click("Confirm delete", q);
  focusOn(dialog);
  expect(dialog).toHaveFocus();
  act(() => {
    failDelete();
  });
  await waitFor(() => {
    expect(q.getByRole("button", { name: "Delete" })).toHaveFocus();
  });
});

it("D1587 returns focus to Delete after Cancel while busy when activeElement is on the dialog, and clears returnFocus if focus moved", async () => {
  const resolvers: (() => void)[] = [];
  let savedCount = 0;
  setup((_url, init) =>
    init?.method === "POST"
      ? new Promise<Response>((resolve) => {
          resolvers.push(() => {
            savedCount += 1;
            const id = `v-copy-${String(savedCount)}`;
            const name = `Copy ${String(savedCount)}`;
            resolve(json({ ...view, id, name }));
          });
        })
      : json({ screens: [view] }),
  );
  const q = await menu();
  const dialog = screen.getByRole("dialog", { name: "Saved views" });
  const rowOf = (label: string) => {
    const row = q.getByRole("button", { name: label }).closest("li");
    if (!row) throw new Error(`missing row ${label}`);
    return within(row);
  };
  const nameInput = q.getByLabelText("Saved view name");
  const startSave = async (name: string) => {
    fireEvent.change(nameInput, { target: { value: name } });
    click("Save view", q);
    await waitFor(() => {
      expect(q.getByRole("button", { name: "Save view" })).toBeDisabled();
    });
  };
  const cancelBusyDelete = async (copyName: string, focusTarget: HTMLElement) => {
    click("Delete", rowOf("Desk view"));
    await startSave(copyName);
    click("Cancel", rowOf("Desk view"));
    focusOn(focusTarget);
    expect(focusTarget).toHaveFocus();
    act(() => {
      resolvers.shift()?.();
    });
  };

  // Part A: Cancel while busy, activeElement sits on enclosing dialog -> Delete reclaims focus.
  await cancelBusyDelete("Copy 1", dialog);
  await waitFor(() => {
    expect(rowOf("Desk view").getByRole("button", { name: "Delete" })).toHaveFocus();
  });

  // Part B: Cancel while busy, user moves focus to Saved view name -> focus stays and returnFocus clears.
  await cancelBusyDelete("Copy 2", nameInput);
  await q.findByRole("button", { name: "Copy 2" });
  expect(nameInput).toHaveFocus();

  // Subsequent busy cycle while focus is on dialog must not reclaim focus from returnFocus.
  await startSave("Copy 3");
  focusOn(dialog);
  act(() => {
    resolvers.shift()?.();
  });
  await q.findByRole("button", { name: "Copy 3" });
  // React Aria blurs and refocuses a dialog 500 ms after it opens; the refocus takes one frame.
  await waitFor(() => {
    expect(dialog).toHaveFocus();
  });
});

it("updates and clears copiedFrom metadata after editing or deleting an applied view under saveAuthority", async () => {
  const v1 = { ...view, revisionToken: "tok-1" };
  const v1Edited = { ...v1, revision: 4, revisionToken: "tok-2" };
  const posts: Record<string, unknown>[] = [];
  let opCount = 0;
  setup((url, init) => {
    const method = init?.method ?? "GET";
    if (url === "/connected/screens/save-capability" && method === "POST") {
      opCount += 1;
      return json({
        createOperationId: `op-${String(opCount)}`,
        expiresAt: "2026-12-31T00:00:00Z",
      });
    }
    if (method === "GET") return json({ screens: [v1], saveAuthority: true });
    if (method === "PUT") {
      expect(body(init)).toMatchObject({ expectedSourceRevision: "tok-1" });
      expect(body(init)).not.toHaveProperty("revision");
      return json(v1Edited);
    }
    if (method === "POST") {
      const sent = body(init) as Record<string, unknown>;
      posts.push(sent);
      const idx = String(posts.length);
      return json(
        { ...v1, id: `v-copy-${idx}`, name: sent.name, revisionToken: `tok-c-${idx}` },
        { status: 201 },
      );
    }
    if (method === "DELETE") return json({ deleted: v1.id });
    throw new Error(`Unexpected ${method} ${url}`);
  });
  click(v1.name, await menu());
  await screen.findByText("No issuers match current filters");
  const q = await menu();
  click("Edit", q);
  click("Save changes", q);
  await q.findByRole("button", { name: "Save view" });
  saveCopy(q);
  await q.findByRole("button", { name: "Copy" });
  expect(posts[0]).toMatchObject({
    copiedFromId: "v1",
    copiedFromRevisionToken: "tok-2",
    createOperationId: "op-1",
  });
  const deskRow = q.getByRole("button", { name: v1.name }).closest("li");
  if (!deskRow) throw new Error("Expected v1 row");
  click("Delete", within(deskRow));
  click("Confirm delete", within(deskRow));
  await waitFor(() => {
    expect(q.queryByRole("button", { name: v1.name })).toBeNull();
  });
  fireEvent.change(q.getByLabelText("Saved view name"), { target: { value: "Fresh" } });
  click("Save view", q);
  await q.findByRole("button", { name: "Fresh" });
  expect(posts[1]).not.toHaveProperty("copiedFromId");
  expect(posts[1]).not.toHaveProperty("copiedFromRevisionToken");
  expect(posts[1]).toMatchObject({ createOperationId: "op-2" });
});
