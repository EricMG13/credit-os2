// Answer key M6 (saved views) of the 2026-12-19 a11y Mediums (spec v2): Delete asks inline in the
// row before calling the API; Confirm delete calls it once with the id; one row confirms at a time.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import type { MetaPayload, SavedViewV2 } from "./workbenchTypes";

const json = Response.json.bind(Response);
const reply = (body: unknown) => Promise.resolve(json(body));
const empty: [] = [];
const meta: MetaPayload = {
  runSectors: empty,
  periods: empty,
  pathways: empty,
  currencies: empty,
  ratingBuckets: empty,
  instrumentCurrencies: empty,
  portfolios: empty,
  watchlists: empty,
  totalCount: 2,
  rvLoaded: true,
  signalState: null,
  runStates: ["Delivered"],
  taxonomy: { l1: empty, l2: empty, l3: empty, subGroup: empty, deskGroup: empty },
  recReferences: empty,
};
const view = (id: string, name: string): SavedViewV2 => ({
  id,
  owner: 1,
  revision: 3,
  schemaVersion: 2,
  name,
  shared: false,
  deskDefault: false,
  lens: "screener",
  subView: "issuers",
  scope: { kind: "all" },
  recommendationReference: { kind: "none" },
  period: { mode: "latest" },
  filter: { op: "and", children: [] },
  columns: ["issuer.name", "run.sector"],
  sort: [{ field: "run.sector", dir: "asc" }],
  instrumentMatchMode: "same_tranche",
  notify: { membership: false, levels: [], news: false },
});
const desk = view("v1", "Desk view");
const second = view("v2", "Second view");

function setup() {
  const deletes: string[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (url === "/connected/watchlists") return reply({ watchlists: [] });
    if (url === "/auth/me")
      return reply({ account: { id: 1, display_name: "Ada", profile_type: "analyst" } });
    if (url.endsWith("/meta"))
      return reply({ schemaVersion: 2, snapshotRevision: "r1", data: meta, warnings: [] });
    if (url.endsWith("/query"))
      return reply({
        schemaVersion: 2,
        snapshotRevision: "r1",
        data: { rows: [], totalCount: 0, excludedCounts: {} },
        warnings: [],
      });
    if (init?.method === "DELETE") {
      deletes.push(url);
      return reply({ deleted: url.split("/").at(-1)?.split("?")[0] });
    }
    return reply({ screens: [desk, second] });
  });
  render(<CoverageWorkbench />);
  return deletes;
}

async function openMenu() {
  fireEvent.click(await screen.findByRole("button", { name: "Saved views (2)" }));
  const dialog = await screen.findByRole("dialog", { name: "Saved views" });
  const rowOf = (name: string) => {
    const row = within(dialog).getByRole("button", { name }).closest("li");
    if (!row) throw new Error(`no row for ${name}`);
    return row;
  };
  return { dialog: within(dialog), rowOf };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it('M6 Delete does not call the API; the row asks Delete "Desk view"? with Confirm delete and Cancel, focus on Cancel', async () => {
  const deletes = setup();
  const { rowOf } = await openMenu();
  const row = rowOf("Desk view");
  fireEvent.click(await within(row).findByRole("button", { name: "Delete" }));
  expect(deletes).toHaveLength(0);
  expect(within(row).getByText('Delete "Desk view"?')).toBeVisible();
  expect(within(row).getByRole("button", { name: "Confirm delete" })).toBeVisible();
  const cancel = within(row).getByRole("button", { name: "Cancel" });
  await waitFor(() => {
    expect(cancel).toHaveFocus();
  });
  // Inline in the row: no modal is drawn over the popover.
  expect(screen.queryByRole("alertdialog")).toBeNull();
});

it("M6 Cancel restores the row with no call", async () => {
  const deletes = setup();
  const { rowOf } = await openMenu();
  const row = rowOf("Desk view");
  fireEvent.click(await within(row).findByRole("button", { name: "Delete" }));
  fireEvent.click(within(row).getByRole("button", { name: "Cancel" }));
  expect(within(row).getByRole("button", { name: "Delete" })).toBeVisible();
  expect(within(row).queryByRole("button", { name: "Confirm delete" })).toBeNull();
  expect(screen.queryByText('Delete "Desk view"?')).toBeNull();
  expect(deletes).toHaveLength(0);
});

it("M6 Confirm delete calls the API once with that id", async () => {
  const deletes = setup();
  const { rowOf, dialog } = await openMenu();
  fireEvent.click(await within(rowOf("Desk view")).findByRole("button", { name: "Delete" }));
  fireEvent.click(await dialog.findByRole("button", { name: "Confirm delete" }));
  await waitFor(() => {
    expect(deletes).toEqual(["/connected/screens/v1?schema=2"]);
  });
  await waitFor(() => {
    expect(dialog.queryByRole("button", { name: "Desk view" })).toBeNull();
  });
  expect(dialog.getByRole("button", { name: "Second view" })).toBeVisible();
});

it("M6 only one row confirms at a time", async () => {
  const deletes = setup();
  const { rowOf, dialog } = await openMenu();
  fireEvent.click(await within(rowOf("Desk view")).findByRole("button", { name: "Delete" }));
  fireEvent.click(await within(rowOf("Second view")).findByRole("button", { name: "Delete" }));
  expect(dialog.getAllByRole("button", { name: "Confirm delete" })).toHaveLength(1);
  expect(dialog.getByText('Delete "Second view"?')).toBeVisible();
  expect(dialog.queryByText('Delete "Desk view"?')).toBeNull();
  expect(deletes).toHaveLength(0);
});
