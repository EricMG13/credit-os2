// Answer key M6 (watchlists) of the 2026-12-19 a11y Mediums (spec v2): Delete asks inline in the row
// before calling the API; Confirm delete calls it once with the id; one row confirms at a time.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import type { Watchlist } from "./workbenchTypes";

const reply = (data: object, status = 200) => Promise.resolve(Response.json(data, { status }));
const envelope = (data: object) =>
  reply({ schemaVersion: 2, snapshotRevision: "r1", warnings: [], data });
const made = (id: string, name: string): Watchlist => ({
  id,
  ownerId: 1,
  name,
  kind: "issuers",
  items: ["ABC,2029"],
  shared: false,
  deskDefault: false,
  preset: false,
  revision: 1,
  createdAt: "",
  updatedAt: "",
});
const focus = made("w1", "Focus");
const other = made("w2", "Other");

function setup() {
  const deletes: string[] = [];
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (url === "/connected/coverage/meta")
      return envelope({
        totalCount: 0,
        taxonomy: { l1: [], l2: [], deskGroup: [] },
        runSectors: [],
        runStates: ["Delivered"],
        portfolios: [],
        watchlists: [],
        periods: [],
        recReferences: [],
      });
    if (url.endsWith("/query")) return envelope({ rows: [], totalCount: 0, excludedCounts: {} });
    if (url === "/auth/me")
      return reply({ account: { id: 1, display_name: "Ada", profile_type: "analyst" } });
    if (url.startsWith("/connected/screens")) return reply({}, 404);
    if (url.startsWith("/connected/watchlists")) {
      if (init?.method === "DELETE") {
        deletes.push(url);
        return reply({ deleted: url.split("/").at(-1) });
      }
      return reply({ watchlists: [focus, other] });
    }
    return Promise.reject(new Error(`Unexpected request ${url}`));
  });
  render(<CoverageWorkbench />);
  return deletes;
}

async function openManager() {
  fireEvent.click(await screen.findByRole("button", { name: "Watchlists (2)" }));
  const dialog = await screen.findByRole("dialog", { name: "Watchlists" });
  const rowOf = (name: string) => {
    const row = within(dialog).getByText(name).closest("li");
    if (!row) throw new Error(`no row for ${name}`);
    return row;
  };
  return { dialog: within(dialog), rowOf };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it('M6 Delete does not call the API; the row asks Delete "Focus"? with Confirm delete and Cancel, focus on Cancel', async () => {
  const deletes = setup();
  const { rowOf } = await openManager();
  const row = rowOf("Focus");
  fireEvent.click(await within(row).findByRole("button", { name: "Delete" }));
  expect(deletes).toHaveLength(0);
  expect(within(row).getByText('Delete "Focus"?')).toBeVisible();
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
  const { rowOf } = await openManager();
  const row = rowOf("Focus");
  fireEvent.click(await within(row).findByRole("button", { name: "Delete" }));
  fireEvent.click(within(row).getByRole("button", { name: "Cancel" }));
  expect(within(row).getByRole("button", { name: "Delete" })).toBeVisible();
  expect(within(row).queryByRole("button", { name: "Confirm delete" })).toBeNull();
  expect(screen.queryByText('Delete "Focus"?')).toBeNull();
  expect(deletes).toHaveLength(0);
});

it("M6 Confirm delete calls the API once with that id", async () => {
  const deletes = setup();
  const { rowOf, dialog } = await openManager();
  fireEvent.click(await within(rowOf("Focus")).findByRole("button", { name: "Delete" }));
  fireEvent.click(await dialog.findByRole("button", { name: "Confirm delete" }));
  await waitFor(() => {
    expect(deletes).toEqual(["/connected/watchlists/w1"]);
  });
  await waitFor(() => {
    expect(dialog.queryByText("Focus")).toBeNull();
  });
  expect(dialog.getByText("Other")).toBeVisible();
});

it("M6 only one row confirms at a time", async () => {
  const deletes = setup();
  const { rowOf, dialog } = await openManager();
  fireEvent.click(await within(rowOf("Focus")).findByRole("button", { name: "Delete" }));
  fireEvent.click(await within(rowOf("Other")).findByRole("button", { name: "Delete" }));
  expect(dialog.getAllByRole("button", { name: "Confirm delete" })).toHaveLength(1);
  expect(dialog.getByText('Delete "Other"?')).toBeVisible();
  expect(dialog.queryByText('Delete "Focus"?')).toBeNull();
  expect(deletes).toHaveLength(0);
});
