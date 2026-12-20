import { render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MarketFileSettings } from "./MarketFileSettings";
import { press, status, stubFetch } from "./MarketFileSettings.support";

afterEach(() => vi.unstubAllGlobals());

it("starts off, saves retention, and purges only after confirmation", async () => {
  const range = { earliest_date: "2026-11-28", latest_date: "2026-12-05" };
  const enabled = { ...range, retain: true, revision: 0, snapshot_count: 2 };
  const purged = { ...enabled, earliest_date: null, latest_date: null, snapshot_count: 0 };
  const replies = [status(), status({ rv_history: enabled }), status({ rv_history: purged })];
  const calls = stubFetch((_, i) => ({ body: replies[i] }));
  render(<MarketFileSettings />);
  const off = await screen.findByRole("checkbox", { name: "Retain RV history", checked: false });
  press(off);
  await screen.findByRole("checkbox", { name: "Retain RV history", checked: true });
  expect(screen.getByText("2 stored snapshots · 2026-11-28 to 2026-12-05")).toBeInTheDocument();
  const purge = screen.getByRole("button", { name: "Purge stored RV history" });
  press(purge);
  press(purge);
  const dialog = await screen.findByRole("alertdialog");
  expect(dialog).toHaveAttribute("aria-modal", "true");
  const cancel = within(dialog).getByRole("button", { name: "Cancel" });
  expect(cancel).toHaveFocus();
  expect(calls).toHaveLength(2);
  press(cancel);
  press(purge);
  const reopened = await screen.findByRole("alertdialog");
  press(within(reopened).getByRole("button", { name: "Confirm purge" }));
  await screen.findByText("No stored RV history yet");
  expect(calls.slice(1)).toEqual([
    { method: "POST", body: { action: "retain_history", enabled: true } },
    { method: "POST", body: { action: "purge_history" } },
  ]);
});

it("U11-M02 keeps the retention label stable and sends an immediate write beside a staged read edit", async () => {
  const retained = {
    retain: true,
    revision: 0,
    snapshot_count: 2,
    earliest_date: "2026-11-28",
    latest_date: "2026-12-05",
  };
  const calls = stubFetch((call) => {
    if (call.method === "GET") return { body: status() };
    expect(call).toEqual({ method: "POST", body: { action: "retain_history", enabled: true } });
    return { body: status({ rv_history: retained }) };
  });
  render(<MarketFileSettings />);

  const scheduled = await screen.findByRole("checkbox", { name: "Enable scheduled reads" });
  const history = within(screen.getByRole("region", { name: "RV history" }));
  const retention = (checked: boolean) => {
    const options = { name: "Retain RV history", checked };
    return history.queryByRole("switch", options) ?? history.getByRole("checkbox", options);
  };
  expect(scheduled).toBeChecked();
  press(scheduled);
  expect(scheduled).not.toBeChecked();
  expect(calls).toEqual([{ method: "GET", body: undefined }]);

  press(retention(false));
  expect(await history.findByText("2 stored snapshots · 2026-11-28 to 2026-12-05")).toBeVisible();
  expect(retention(true)).toBeVisible();
  expect(screen.getByRole("checkbox", { name: "Enable scheduled reads" })).not.toBeChecked();
  expect(calls).toEqual([
    { method: "GET", body: undefined },
    { method: "POST", body: { action: "retain_history", enabled: true } },
  ]);
});

it("shows the compaction note after a purge whose compaction is pending", async () => {
  const held = {
    retain: true,
    revision: 0,
    snapshot_count: 2,
    earliest_date: "2026-12-04",
    latest_date: "2026-12-05",
  };
  const empty = { ...held, earliest_date: null, latest_date: null, snapshot_count: 0 };
  const note = "The market store file is waiting to be compacted.";
  const replies = [
    status({ rv_history: held }),
    status({ rv_history: empty, compactionPending: true, compactionNote: note }),
  ];
  stubFetch((_, i) => ({ body: replies[i] }));
  render(<MarketFileSettings />);
  press(await screen.findByRole("button", { name: "Purge stored RV history" }));
  const dialog = await screen.findByRole("alertdialog");
  press(within(dialog).getByRole("button", { name: "Confirm purge" }));
  expect(await screen.findByText("RV history purged.")).toBeInTheDocument();
  expect(screen.getByText(note)).toBeInTheDocument();
});

it("shows no compaction note when the purge compacted", async () => {
  const held = {
    retain: true,
    revision: 0,
    snapshot_count: 2,
    earliest_date: "2026-12-04",
    latest_date: "2026-12-05",
  };
  const empty = { ...held, earliest_date: null, latest_date: null, snapshot_count: 0 };
  const replies = [status({ rv_history: held }), status({ rv_history: empty })];
  stubFetch((_, i) => ({ body: replies[i] }));
  render(<MarketFileSettings />);
  press(await screen.findByRole("button", { name: "Purge stored RV history" }));
  const dialog = await screen.findByRole("alertdialog");
  press(within(dialog).getByRole("button", { name: "Confirm purge" }));
  expect(await screen.findByText("RV history purged.")).toBeInTheDocument();
  expect(screen.queryByText(/waiting to be compacted/)).not.toBeInTheDocument();
  expect(screen.queryByText(/could not be compacted/)).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("shows a compaction that keeps failing as an alert", async () => {
  const held = {
    retain: true,
    revision: 0,
    snapshot_count: 2,
    earliest_date: "2026-12-04",
    latest_date: "2026-12-05",
  };
  const empty = { ...held, earliest_date: null, latest_date: null, snapshot_count: 0 };
  const note =
    "The market store file could not be compacted after 3 attempts (OperationalError: disk I/O error)." +
    " Check that the disk has free space and the store file is writable; the desk keeps retrying every 15 minutes.";
  const replies = [
    status({ rv_history: held }),
    status({
      rv_history: empty,
      compactionPending: true,
      compactionFailed: true,
      compactionFailures: 3,
      compactionNote: note,
    }),
  ];
  stubFetch((_, i) => ({ body: replies[i] }));
  render(<MarketFileSettings />);
  press(await screen.findByRole("button", { name: "Purge stored RV history" }));
  const dialog = await screen.findByRole("alertdialog");
  press(within(dialog).getByRole("button", { name: "Confirm purge" }));
  expect(await screen.findByText("RV history purged.")).toBeInTheDocument();
  const alert = screen.getByRole("alert");
  expect(alert).toHaveTextContent(note);
  expect(screen.queryByText(/waiting to be compacted/)).not.toBeInTheDocument();
});

it("B07-F15 places RV history Feedback on its own row below the flex control row", async () => {
  stubFetch(() => ({ body: status() }));
  render(<MarketFileSettings />);
  const section = within(await screen.findByRole("region", { name: "RV history" }));
  const feedback = section.getByRole("status");
  const controlRow = section.getByRole("button", { name: "Purge stored RV history" }).parentElement;
  expect(controlRow).not.toBeNull();
  expect(controlRow?.contains(feedback)).toBe(false);
});
