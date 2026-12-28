import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import type { SavedViewV2, Watchlist } from "./workbenchTypes";
const address = "/connected/watchlists";
const reply = (data: object, status = 200) => Response.json(data, { status });
const envelope = (data: object) =>
  reply({ schemaVersion: 2, snapshotRevision: "r1", warnings: [], data });
const watchlist: Watchlist = {
  id: "w1",
  ownerId: 1,
  name: "Focus",
  kind: "issuers",
  items: ["ABC,2029"],
  shared: false,
  deskDefault: false,
  preset: false,
  revision: 1,
  createdAt: "",
  updatedAt: "",
};
function payload(init: RequestInit | undefined) {
  if (typeof init?.body !== "string") throw new Error("Expected a watchlist payload");
  return JSON.parse(init.body) as Record<string, unknown>;
}
type FetchLists = (init?: RequestInit, url?: string) => Response | Promise<Response>;
function setup(
  lists: FetchLists,
  profile: { profile_type: string; local?: boolean } = { profile_type: "analyst" },
  saved?: SavedViewV2,
  mode?: "readOnly" | "preview",
) {
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/connected/coverage/meta")
      return envelope({
        totalCount: 0,
        taxonomy: { l1: [], l2: [], deskGroup: [] },
        runSectors: [],
        runStates: mode === "preview" ? ["Test preview"] : ["Delivered"],
        portfolios: [],
        watchlists: [],
        periods: [],
        recReferences: [],
      });
    if (url.endsWith("/query")) return envelope({ rows: [], totalCount: 0, excludedCounts: {} });
    if (url === "/auth/me") return reply({ account: { id: 1, display_name: "Ada", ...profile } });
    if (url.startsWith("/connected/screens")) {
      if (init?.method === "POST") return reply({ ...saved, name: "Copy", id: "v2" }, 201);
      return saved ? reply({ screens: [saved] }) : reply({}, 404);
    }
    if (url === address || url.startsWith(address + "/")) return lists(init, url);
    throw new Error(`Unexpected request ${url}`);
  });
  vi.stubGlobal("fetch", fetcher);
  render(<CoverageWorkbench readOnly={mode === "readOnly"} />);
  return fetcher;
}
const button = (name: string | RegExp) => screen.getByRole("button", { name });
async function open(count: number) {
  fireEvent.click(await screen.findByRole("button", { name: `Watchlists (${String(count)})` }));
  return within(await screen.findByRole("dialog", { name: "Watchlists" }));
}
const scope = () => fireEvent.click(button(/Scope\*?$/));
const option = (name: string) => screen.findByRole("option", { name: `Watchlist · ${name}` });
function fill(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it.each(["readOnly", "preview"] as const)("hides Watchlists in %s mode", async (mode) => {
  const lists = vi.fn(() => reply({ watchlists: [watchlist] }));
  setup(lists, undefined, undefined, mode);
  await screen.findByRole("button", { name: /^Filters/ });
  expect(lists).not.toHaveBeenCalled();
});
it.each([{ profile_type: "admin" }, { profile_type: "analyst", local: true }])(
  "gates Desk default for %j",
  async (profile) => {
    const other = { ...watchlist, id: "w2", ownerId: 2, shared: true };
    setup(() => reply({ watchlists: [watchlist, other] }), profile);
    const dialog = await open(2);
    await dialog.findByRole("button", { name: "Edit" });
    const admin = profile.profile_type === "admin";
    expect(Boolean(dialog.queryByLabelText("Desk default"))).toBe(admin);
    expect(Boolean(dialog.queryByRole("button", { name: "Set default" }))).toBe(admin);
    expect(dialog.getAllByRole("button", { name: "Edit" })).toHaveLength(1);
  },
);
it("enforces UTF-8 size, item count and character limits", async () => {
  const lists = vi.fn<FetchLists>((init) =>
    init?.method === "POST" ? reply(watchlist, 201) : reply({ watchlists: [] }),
  );
  setup(lists);
  const dialog = await open(0);
  fill("Watchlist name", "Focus");
  const submit = button("Create watchlist");
  const keys = ["x".repeat(120), ...Array.from({ length: 1999 }, (_, i) => `key-${String(i)}`)];
  fill("Watchlist kind", "instruments");
  fill("Watchlist items", [...keys, "overflow"].join("\n"));
  expect(submit).toBeDisabled();
  fill("Watchlist items", "x".repeat(121));
  expect(submit).toBeDisabled();
  fill(
    "Watchlist items",
    keys
      .slice(1, 300)
      .map((key) => key + "界".repeat(100))
      .join("\n"),
  );
  expect(submit).toBeDisabled();
  expect(dialog.getByRole("alert")).toHaveTextContent("65,536-byte limit");
  expect(lists).toHaveBeenCalledTimes(1);
  fill("Watchlist items", [...keys, " key-0 "].join("\n"));
  fireEvent.click(submit);
  await dialog.findByText("Focus");
  expect(payload(lists.mock.calls[1]?.[0])).toMatchObject({ kind: "instruments", items: keys });
});
it("U13-C04 keeps item guidance visible and specific to the selected kind", async () => {
  setup((init) => {
    expect(init?.method ?? "GET").toBe("GET");
    return reply({ watchlists: [watchlist] });
  });
  const dialog = await open(1);
  fireEvent.click(await dialog.findByRole("button", { name: "Edit" }));
  const input = dialog.getByRole("textbox", { name: "Watchlist items" });
  expect(input).toHaveValue("ABC,2029");
  const entered = "ABC,2029\nfigi:F3";
  fireEvent.change(input, { target: { value: entered } });

  const label =
    /^(?:(?:Watchlist )?(?:items|entries|identifiers|keys)|(?:issuer|instrument|tranche) keys?)(?: \(one per line\))?$/iu;
  expect(dialog.getByText(label)).toBeVisible();
  expect(dialog.getByText(/\bissuer keys?\b/iu)).toBeVisible();
  expect(dialog.getByText(/\b(?:one per line|one .* per line|one .* each line)\b/iu)).toBeVisible();
  expect(input).toHaveValue(entered);

  fill("Watchlist kind", "instruments");
  expect(dialog.getByText(label)).toBeVisible();
  expect(dialog.getByText(/\b(?:instrument|tranche) keys?\b/iu)).toBeVisible();
  expect(dialog.getByText(/\bFIGIs?\b/iu, { selector: "p" })).toBeVisible();
  expect(dialog.getByText(/\bBloomberg\b/iu)).toBeVisible();
  expect(dialog.getByText(/\b(?:all|every)\b[^.!?]*\b(?:tranches|instruments)\b/iu)).toBeVisible();
  expect(dialog.getByRole("textbox", { name: "Watchlist items" })).toHaveValue(entered);
});

it("preserves comma keys on edit and syncs a CAS reload and rename to Scope", async () => {
  const latest = { ...watchlist, name: "Focus refreshed", revision: 2 };
  const lists = vi
    .fn<FetchLists>()
    .mockResolvedValueOnce(reply({ watchlists: [watchlist] }))
    .mockResolvedValueOnce(reply({}, 409))
    .mockResolvedValueOnce(reply({ watchlists: [latest] }))
    .mockResolvedValueOnce(reply({ ...latest, name: "Focus revised", revision: 3 }));
  setup(lists);
  await screen.findByRole("button", { name: "Watchlists (1)" });
  scope();
  fireEvent.click(await option("Focus"));
  await open(1);
  const edit = await screen.findByRole("button", { name: "Edit" });
  for (const rowAction of [edit, button("Delete")]) {
    expect(rowAction).toHaveClass("min-h-8", "min-w-8", "text-secondary");
  }
  fireEvent.click(edit);
  expect(screen.getByLabelText("Watchlist items")).toHaveValue("ABC,2029");
  fill("Watchlist items", "ABC,2029\nDEF");
  fireEvent.click(button("Save changes"));
  fireEvent.click(await screen.findByRole("button", { name: "Reload latest" }));
  await screen.findByDisplayValue("Focus refreshed");
  fill("Watchlist name", "Focus revised");
  fireEvent.click(button("Save changes"));
  const renamed = await screen.findByText("Focus revised");
  const updates = lists.mock.calls.filter(([init]) => init?.method === "PUT");
  expect(updates.map(([init]) => payload(init).revision)).toEqual([1, 2]);
  expect(payload(updates[0]?.[0]).items).toEqual(["ABC,2029", "DEF"]);
  fireEvent.keyDown(renamed, { key: "Escape" });
  scope();
  expect(await option("Focus revised")).toBeVisible();
});

const selected = { kind: "watchlist", watchlistId: "w1" } as const;
it.each(["scope", "recommendationReference"] as const)("clears deleted saved %s", async (field) => {
  const saved: SavedViewV2 = {
    id: "v1",
    owner: 1,
    revision: 1,
    schemaVersion: 2,
    name: "Saved Focus",
    shared: false,
    deskDefault: false,
    lens: "monitor",
    subView: "overview",
    scope: { kind: "all" },
    recommendationReference: { kind: "none" },
    period: { mode: "latest" },
    filter: { op: "and", children: [] },
    columns: [],
    sort: [],
    instrumentMatchMode: "same_tranche",
    [field]: selected,
  };
  const fetcher = setup(
    (init) =>
      init?.method === "DELETE" ? reply({ deleted: "w1" }) : reply({ watchlists: [watchlist] }),
    undefined,
    saved,
  );
  const apply = async () => {
    fireEvent.click(await screen.findByRole("button", { name: "Saved views (1)" }));
    fireEvent.click(button(saved.name));
  };
  const queries = () =>
    fetcher.mock.calls.filter(([url]) => url.endsWith("/query")).map(([, init]) => payload(init));
  await screen.findByRole("button", { name: "Watchlists (1)" });
  if (field === "recommendationReference") {
    await apply();
    await screen.findByRole("button", {
      name: "Remove filter Recommendation reference · Watchlist · Focus",
    });
    expect(queries().at(-1)?.[field]).toEqual(selected);
  }
  await open(1);
  fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
  fireEvent.click(await screen.findByRole("button", { name: "Confirm delete" }));
  fireEvent.keyDown(await screen.findByText("No watchlists yet."), { key: "Escape" });
  expect(screen.queryByRole("group", { name: "Active filters" })).toBeNull();
  if (field === "recommendationReference")
    expect(queries().at(-1)?.[field]).toEqual({ kind: "none" });
  const afterDelete = queries().length;
  await apply();
  await waitFor(() => {
    expect(queries().length).toBeGreaterThan(afterDelete);
  });
  const selectors = queries().map((query) => query[field]);
  expect(selectors.slice(afterDelete)).not.toContainEqual(selected);
  expect(button(/Scope\*?$/)).toHaveTextContent("All Coverage");
  expect(screen.queryByRole("group", { name: "Active filters" })).toBeNull();
  fireEvent.click(button("Saved views (1)"));
  fill("Saved view name", "Copy");
  fireEvent.click(button("Save view"));
  await screen.findByRole("button", { name: "Copy" });
  const post = fetcher.mock.calls.find(
    ([url, init]) => url.includes("/screens") && init?.method === "POST",
  );
  expect(payload(post?.[1])[field]).toEqual({ kind: field === "scope" ? "all" : "none" });
});

it("removes stale Scope and Reference options when conflict reload returns 404", async () => {
  setup(
    vi
      .fn<FetchLists>()
      .mockResolvedValueOnce(reply({ watchlists: [watchlist] }))
      .mockResolvedValueOnce(reply({}, 409))
      .mockResolvedValueOnce(reply({}, 404)),
  );
  await screen.findByRole("button", { name: "Watchlists (1)" });
  scope();
  fireEvent.click(await option("Focus"));
  await open(1);
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  fireEvent.click(button("Save changes"));
  fireEvent.click(await screen.findByRole("button", { name: "Reload latest" }));
  const scopeButton = await screen.findByRole("button", { name: /Scope\*?$/ });
  expect(screen.queryByRole("button", { name: /Watchlists/ })).toBeNull();
  fireEvent.click(scopeButton);
  expect(await screen.findByRole("option", { name: "All Coverage", selected: true })).toBeVisible();
  expect(screen.queryByRole("option", { name: "Watchlist · Focus" })).toBeNull();
  fireEvent.click(screen.getByRole("option", { name: "All Coverage" }));
  fireEvent.click(button(/Recommendation reference/));
  await screen.findByRole("option", { name: "None" });
  expect(screen.queryByRole("option", { name: "Watchlist · Focus" })).toBeNull();
});
