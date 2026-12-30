import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import MaintenanceTab from "./MaintenanceTab";

const BASE = "/admin/api/maintenance";
const requestOptions = { cache: "no-store", signal: expect.any(AbortSignal) as unknown };
const stores = {
  "accounts.db": "healthy",
  "watchlists.db": "not_configured",
  "screens.db": "healthy",
  "iq.db": "unavailable",
  "host_private.db": "healthy",
  "library.db": "healthy",
  "market.sqlite": "unavailable",
  "signal.db": "healthy",
  "shared_catalog.db": "not_configured",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

async function confirmOperation(name: string, decision = "Confirm") {
  fireEvent.click(await screen.findByRole("button", { name }));
  const dialog = screen.getByRole("dialog", { name });
  fireEvent.click(within(dialog).getByRole("button", { name: decision }));
  expect(dialog).not.toBeInTheDocument();
}

it("loads the nine stores only on request and refreshes from the server", async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      Response.json({ stores: { ...stores, "iq.db": "degraded", "future.db": "unknown" } }),
    )
    .mockResolvedValueOnce(Response.json({ stores: { ...stores, "iq.db": "healthy" } }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  expect(screen.getByRole("heading", { name: "Maintenance" })).toBeVisible();
  expect(fetcher).not.toHaveBeenCalled();
  click("Load maintenance status");
  const table = within(await screen.findByRole("table", { name: "SQLite stores" }));
  expect(table.getAllByRole("row")).toHaveLength(10);
  for (const name of [
    "accounts.db Private Healthy",
    "watchlists.db Private Not configured",
    "screens.db Private Healthy",
    "iq.db Private Degraded",
    "host_private.db Private Healthy",
    "library.db Shared Healthy",
    "market.sqlite Shared Unavailable",
    "signal.db Shared Healthy",
    "shared_catalog.db Shared Not configured",
  ]) {
    expect(table.getByRole("row", { name })).toBeVisible();
  }
  expect(fetcher).toHaveBeenNthCalledWith(1, `${BASE}/status`, requestOptions);

  click("Refresh");
  expect(await screen.findByRole("row", { name: "iq.db Private Healthy" })).toBeVisible();
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it("shows unknown backup and authority state when the server omits metadata", async () => {
  const status = pendingReply();
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockReturnValueOnce(status.promise));
  render(<MaintenanceTab />);
  const operations = within(screen.getByRole("region", { name: "Maintenance operations" }));
  const selector = operations.getByRole("combobox", { name: "Backup snapshot" });
  expect(operations.getAllByText("Not loaded yet")).toHaveLength(3);
  expect(selector).toHaveDisplayValue("Not loaded yet");

  click("Load maintenance status");
  expect(operations.getAllByText("Loading…")).toHaveLength(3);
  expect(selector).toHaveDisplayValue("Loading…");
  expect(operations.getByRole("button", { name: "Restore drill" })).toBeDisabled();
  status.resolve(Response.json({ stores }));
  await screen.findByRole("table", { name: "SQLite stores" });

  expect(selector).toBeDisabled();
  expect(selector).toHaveDisplayValue("No verified backups reported by server");
  expect(operations.getAllByText("Unknown — not reported by server")).toHaveLength(2);
});

const verifiedBackupMetadata = {
  backups: [
    { id: "backup-17", createdAt: "2026-12-22T01:00:00Z", verified: true },
    { id: "backup-23", createdAt: "2026-12-23T01:00:00Z", verified: true },
    { id: "backup-unverified", createdAt: "2026-12-24T01:00:00Z", verified: false },
  ],
  lastVerifiedBackup: { id: "backup-23", verifiedAt: "2026-12-23T01:05:00Z" },
  authorityState: { complete: true, revision: "authority-6" },
};
const verifiedBackupStatus = { stores, ...verifiedBackupMetadata };

function pendingReply() {
  let finish!: (response: Response) => void;
  const promise = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  return { promise, resolve: finish };
}

it("offers verified backups and shows the latest verification and authority revision", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json(verifiedBackupStatus)),
  );
  render(<MaintenanceTab />);
  click("Load maintenance status");
  await screen.findByRole("table", { name: "SQLite stores" });

  const operations = within(screen.getByRole("region", { name: "Maintenance operations" }));
  const selector = operations.getByRole("combobox", { name: "Backup snapshot" });
  expect(selector).toBeEnabled();
  expect(within(selector).getByRole("option", { name: "backup-17" })).toBeInTheDocument();
  expect(within(selector).getByRole("option", { name: "backup-23" })).toBeInTheDocument();
  expect(within(selector).queryByRole("option", { name: "backup-unverified" })).toBeNull();
  fireEvent.change(selector, { target: { value: "backup-17" } });
  expect(selector).toHaveValue("backup-17");
  expect(operations.getByText("Last verified backup").nextElementSibling).toHaveTextContent(
    "backup-23 · 23 Dec 2026, 01:05 UTC",
  );
  expect(operations.getByText("Authority reconciliation").nextElementSibling).toHaveTextContent(
    "Complete · Revision authority-6",
  );
});

it("hides filtered backup IDs in visible copy and submits the exact selected ID", async () => {
  const id = "backup-USD-01";
  const label = "Verified backup (identifier hidden)";
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(
      Response.json({
        stores,
        backups: [{ id, createdAt: "2026-12-23T01:00:00.123456+00:00", verified: true }],
        lastVerifiedBackup: { id, verifiedAt: "2026-12-23T01:05:00.123456+00:00" },
      }),
    )
    .mockResolvedValueOnce(Response.json({ message: "Restore drill completed." }));
  vi.stubGlobal("fetch", fetcher);
  const { baseElement } = render(<MaintenanceTab />);

  click("Load maintenance status");
  const option = await screen.findByRole("option", { name: label });
  const selector = screen.getByRole("combobox", { name: "Backup snapshot" });
  expect(selector).toBeEnabled();
  expect(option).toHaveAttribute("value", id);
  expect(screen.getByText("Last verified backup").nextElementSibling).toHaveTextContent(
    `${label} · 23 Dec 2026, 01:05 UTC`,
  );
  fireEvent.change(selector, { target: { value: id } });
  expect(selector).toHaveValue(id);

  click("Restore drill");
  const dialog = within(await screen.findByRole("dialog", { name: "Restore drill" }));
  expect(dialog.getByText(label)).toBeVisible();
  expect(baseElement).not.toHaveTextContent(/USD|No verified backup/);
  const reason = "Quarterly recovery check";
  fireEvent.change(dialog.getByRole("textbox", { name: /^Reason/ }), { target: { value: reason } });
  fireEvent.click(dialog.getByRole("button", { name: "Run restore drill" }));

  expect(await screen.findByText("Restore drill completed.")).toBeVisible();
  expect(fetcher).toHaveBeenNthCalledWith(2, `${BASE}/restore-drill`, {
    ...requestOptions,
    method: "POST",
    body: JSON.stringify({ reason, backup_id: id }),
    headers: { "Content-Type": "application/json" },
  });
});

it.each([
  { label: "a non-array backup list", metadata: { backups: {} } },
  {
    label: "a backup with an invalid creation timestamp",
    metadata: { backups: [{ id: "backup-23", createdAt: "0", verified: true }] },
  },
  {
    label: "a last verified backup with an invalid ID",
    metadata: { lastVerifiedBackup: { id: "backup-../23", verifiedAt: "2026-12-23T01:05:00Z" } },
  },
  {
    label: "a last verified backup with a missing verification timestamp",
    metadata: { lastVerifiedBackup: { id: "backup-23" } },
  },
])("reports $label as unreadable backup metadata", async ({ metadata }) => {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json({ stores, ...metadata })),
  );
  render(<MaintenanceTab />);

  click("Load maintenance status");
  expect(await screen.findByRole("alert")).toHaveTextContent("unreadable backup metadata");
  expect(screen.getByRole("combobox", { name: "Backup snapshot" })).toHaveDisplayValue(
    "Metadata unavailable",
  );
  expect(screen.queryByText(/^No verified backups?$/)).toBeNull();
});

it.each([
  { label: "all metadata", status: { stores }, jobs: verifiedBackupMetadata },
  {
    label: "only authority metadata",
    status: { ...verifiedBackupStatus, authorityState: { complete: false } },
    jobs: { authorityState: verifiedBackupStatus.authorityState },
  },
])("uses job history that reports $label", async ({ status, jobs }) => {
  const { backups, lastVerifiedBackup, authorityState } = verifiedBackupStatus;
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(status))
    .mockResolvedValueOnce(Response.json(jobs));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load maintenance status");
  await screen.findByRole("table", { name: "SQLite stores" });
  click("Load job history");
  await screen.findByText("No recent job logs returned.");

  const operations = within(screen.getByRole("region", { name: "Maintenance operations" }));
  const selector = operations.getByRole("combobox", { name: "Backup snapshot" });
  expect(selector).toBeEnabled();
  for (const { id } of backups.filter(({ verified }) => verified)) {
    expect(within(selector).getByRole("option", { name: id })).toBeInTheDocument();
  }
  expect(operations.getByText("Last verified backup").nextElementSibling).toHaveTextContent(
    `${lastVerifiedBackup.id} · 23 Dec 2026, 01:05 UTC`,
  );
  expect(operations.getByText("Authority reconciliation").nextElementSibling).toHaveTextContent(
    `Complete · Revision ${authorityState.revision}`,
  );
  expect(fetcher).toHaveBeenLastCalledWith(`${BASE}/jobs`, requestOptions);
});

it("waits for a status refresh before starting a drill and drops unavailable choices", async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(verifiedBackupStatus))
    .mockResolvedValueOnce(Response.json({ stores, backups: [] }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);
  click("Load maintenance status");
  await screen.findByRole("option", { name: "backup-17" });
  const selector = screen.getByRole("combobox", { name: "Backup snapshot" });
  fireEvent.change(selector, { target: { value: "backup-17" } });

  click("Refresh");
  const restore = screen.getByRole("button", { name: "Restore drill" });
  expect(restore).toBeDisabled();
  await screen.findByRole("button", { name: "Refresh" });
  expect(restore).toBeEnabled();
  expect(selector).toBeDisabled();
  expect(selector).toHaveValue("");
});

it.each([200, 500])("clears prior status metadata after an HTTP %s refresh", async (status) => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(verifiedBackupStatus))
    .mockResolvedValueOnce(Response.json({ stores }, { status }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load maintenance status");
  await screen.findByRole("option", { name: "backup-23" });
  const operations = within(screen.getByRole("region", { name: "Maintenance operations" }));
  expect(operations.getByText("Last verified backup").nextElementSibling).toHaveTextContent(
    "backup-23",
  );
  expect(operations.getByText("Authority reconciliation").nextElementSibling).toHaveTextContent(
    "Complete",
  );

  click("Refresh");
  if (status === 200) await screen.findByRole("table", { name: "SQLite stores" });
  else expect(await screen.findByRole("alert")).toHaveTextContent(/maintenance request failed/);
  expect(operations.getByRole("combobox", { name: "Backup snapshot" })).toBeDisabled();
  const expected = status === 200 ? "Unknown — not reported by server" : "Metadata unavailable";
  for (const label of ["Last verified backup", "Authority reconciliation"]) {
    expect(operations.getByText(label).nextElementSibling?.textContent).toBe(expected);
  }
});

it("keeps newer jobs metadata when an older status response finishes later", async () => {
  let finishStatus: ((response: Response) => void) | undefined;
  const pendingStatus = new Promise<Response>((resolve) => {
    finishStatus = resolve;
  });
  const fetcher = vi
    .fn<typeof fetch>()
    .mockReturnValueOnce(pendingStatus)
    .mockResolvedValueOnce(
      Response.json({ backups: [], lastVerifiedBackup: null, authorityState: { complete: false } }),
    );
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load maintenance status");
  click("Load job history");
  expect(await screen.findByText("Incomplete")).toBeVisible();
  finishStatus?.(Response.json(verifiedBackupStatus));
  await screen.findByRole("table", { name: "SQLite stores" });

  expect(screen.getByRole("combobox", { name: "Backup snapshot" })).toBeDisabled();
  expect(screen.getByText("Last verified backup").nextElementSibling).toHaveTextContent(
    "No verified backup",
  );
  expect(screen.getByText("Incomplete")).toBeVisible();
});

it.each([
  ["a blank", ""],
  ["a whitespace-only", "   "],
])("blocks a restore drill with %s reason", async (_label, reason) => {
  const fetcher = vi.fn<typeof fetch>();
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);
  click("Restore drill");

  const dialog = within(await screen.findByRole("dialog", { name: "Restore drill" }));
  const field = dialog.getByRole("textbox", { name: /^Reason/ });
  fireEvent.change(field, { target: { value: reason } });
  fireEvent.click(dialog.getByRole("button", { name: "Run restore drill" }));

  expect(dialog.getByText("Enter a reason.")).toBeVisible();
  expect(field).toHaveFocus();
  expect(fetcher).not.toHaveBeenCalled();
});

it.each([
  { backupId: "", body: '{"reason":"Quarterly recovery check"}' },
  { backupId: "backup-17", body: '{"reason":"Quarterly recovery check","backup_id":"backup-17"}' },
])("submits the trimmed reason and backup selection '$backupId'", async ({ backupId, body }) => {
  const fetcher = vi.fn<typeof fetch>();
  if (backupId) fetcher.mockResolvedValueOnce(Response.json(verifiedBackupStatus));
  fetcher.mockResolvedValueOnce(Response.json({ message: "Restore drill completed." }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  if (backupId) {
    click("Load maintenance status");
    await screen.findByRole("option", { name: backupId });
    fireEvent.change(screen.getByRole("combobox", { name: "Backup snapshot" }), {
      target: { value: backupId },
    });
  }
  click("Restore drill");
  const dialog = within(await screen.findByRole("dialog", { name: "Restore drill" }));
  fireEvent.change(dialog.getByRole("textbox", { name: /^Reason/ }), {
    target: { value: "  Quarterly recovery check  " },
  });
  fireEvent.click(dialog.getByRole("button", { name: "Run restore drill" }));

  expect(await screen.findByText("Restore drill completed.")).toBeVisible();
  expect(screen.queryByRole("dialog", { name: "Restore drill" })).not.toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledTimes(backupId ? 2 : 1);
  expect(fetcher).toHaveBeenLastCalledWith(`${BASE}/restore-drill`, {
    ...requestOptions,
    method: "POST",
    body,
    headers: { "Content-Type": "application/json" },
  });
});

it.each([401, 403])("reports HTTP %s and allows a fresh status request", async (status) => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ error: "auth_required" }, { status }))
    .mockResolvedValueOnce(Response.json({ stores }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load maintenance status");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    /^Maintenance requires a signed-in Admin account\.$/,
  );
  expect(screen.queryByRole("table")).toBeNull();
  click("Retry");
  expect(await screen.findByRole("table", { name: "SQLite stores" })).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

function expectPermissionDenied() {
  expect(screen.getAllByRole("alert")).toHaveLength(1);
  expect(screen.getByRole("alert")).toHaveTextContent(
    /^Maintenance requires a signed-in Admin account\.$/,
  );
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.queryByRole("combobox")).toBeNull();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByText("backup-23")).toBeNull();
  expect(screen.queryByText("authority-6")).toBeNull();
  expect(screen.queryByText("Maintenance operations")).toBeNull();
}

it("clears loaded status and closes an open restore dialog when jobs are forbidden", async () => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(verifiedBackupStatus))
    .mockResolvedValueOnce(new Response(null, { status: 403 }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load maintenance status");
  await screen.findByRole("row", { name: "accounts.db Private Healthy" });
  await screen.findByRole("option", { name: "backup-23" });
  expect(screen.getByText("authority-6")).toBeVisible();
  fireEvent.change(screen.getByRole("combobox", { name: "Backup snapshot" }), {
    target: { value: "backup-23" },
  });
  const jobs = screen.getByRole("button", { name: "Load job history" });
  click("Restore drill");
  const dialog = await screen.findByRole("dialog", { name: "Restore drill" });
  expect(within(dialog).getByText("backup-23")).toBeVisible();
  fireEvent.click(jobs);

  await screen.findByRole("alert");
  expect(fetcher).toHaveBeenLastCalledWith(`${BASE}/jobs`, requestOptions);
  expectPermissionDenied();
});

it("aborts outstanding requests and ignores their responses after a successful retry", async () => {
  const olderStatus = pendingReply();
  const fetcher = vi
    .fn<typeof fetch>()
    .mockReturnValueOnce(olderStatus.promise)
    .mockResolvedValueOnce(new Response(null, { status: 401 }))
    .mockResolvedValueOnce(Response.json({ stores, backups: [] }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load maintenance status");
  click("Load job history");
  await screen.findByRole("alert");
  expectPermissionDenied();
  const signal = fetcher.mock.calls[0]?.[1]?.signal;
  expect(signal?.aborted).toBe(true);
  expect(fetcher.mock.calls[1]?.[1]?.signal).toBe(signal);

  click("Retry");
  await screen.findByRole("table", { name: "SQLite stores" });
  expect(fetcher.mock.calls[2]?.[1]?.signal?.aborted).toBe(false);
  await act(async () => {
    olderStatus.resolve(Response.json(verifiedBackupStatus));
    await olderStatus.promise;
  });
  expect(screen.queryByRole("option", { name: "backup-23" })).toBeNull();
  expect(screen.queryByText("authority-6")).toBeNull();
  expect(screen.getByRole("combobox", { name: "Backup snapshot" })).toBeDisabled();
});

it.each([401, 403])("clears all panels when a drill returns HTTP %s", async (status) => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json(verifiedBackupStatus))
    .mockResolvedValueOnce(
      Response.json({ schedule: [{ name: "Daily backup", schedule: "Daily" }] }),
    )
    .mockResolvedValueOnce(Response.json({ message: "SQLite FTS5 is available." }))
    .mockResolvedValueOnce(new Response(null, { status }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load maintenance status");
  await screen.findByRole("table", { name: "SQLite stores" });
  click("Load job history");
  await screen.findByRole("table", { name: "Job schedule" });
  await confirmOperation("Environment doctor");
  expect(await screen.findByText("SQLite FTS5 is available.")).toBeVisible();
  click("Restore drill");
  const dialog = within(await screen.findByRole("dialog", { name: "Restore drill" }));
  fireEvent.change(dialog.getByRole("textbox", { name: /^Reason/ }), {
    target: { value: "Quarterly recovery check" },
  });
  fireEvent.click(dialog.getByRole("button", { name: "Run restore drill" }));

  await screen.findByRole("alert");
  expectPermissionDenied();
  expect(screen.queryByText("Daily backup")).toBeNull();
  expect(screen.queryByText("SQLite FTS5 is available.")).toBeNull();
  expect(fetcher).toHaveBeenLastCalledWith(`${BASE}/restore-drill`, {
    ...requestOptions,
    method: "POST",
    body: '{"reason":"Quarterly recovery check"}',
    headers: { "Content-Type": "application/json" },
  });
});

it("refreshes backup metadata before allowing a newly verified backup to be selected", async () => {
  const jobs = pendingReply();
  const refresh = pendingReply();
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ stores, backups: [], lastVerifiedBackup: null }))
    .mockReturnValueOnce(jobs.promise)
    .mockResolvedValueOnce(Response.json({ message: "Backup integrity verified." }))
    .mockReturnValueOnce(refresh.promise);
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load maintenance status");
  await screen.findByRole("table", { name: "SQLite stores" });
  const selector = screen.getByRole("combobox", { name: "Backup snapshot" });
  const restore = screen.getByRole("button", { name: "Restore drill" });
  expect(selector).toBeDisabled();
  click("Load job history");
  await confirmOperation("Quiesced backup");
  expect(await screen.findByText("Backup integrity verified.")).toBeVisible();
  expect(fetcher).toHaveBeenNthCalledWith(4, `${BASE}/status`, requestOptions);
  expect(selector).toBeDisabled();
  expect(selector).toHaveDisplayValue("Loading…");
  expect(restore).toBeDisabled();

  refresh.resolve(Response.json(verifiedBackupStatus));
  await screen.findByRole("option", { name: "backup-23" });
  expect(selector).toBeEnabled();
  expect(screen.getByText("Last verified backup").nextElementSibling).toHaveTextContent(
    "backup-23 · 23 Dec 2026, 01:05 UTC",
  );
  jobs.resolve(Response.json({ backups: [], lastVerifiedBackup: null }));
  await screen.findByText("No recent job logs returned.");
  expect(selector).toBeEnabled();
  fireEvent.change(selector, { target: { value: "backup-23" } });
  expect(selector).toHaveValue("backup-23");
  click("Restore drill");
  const dialog = within(await screen.findByRole("dialog", { name: "Restore drill" }));
  expect(dialog.getByText("backup-23")).toBeVisible();
});

it.each([
  { label: "ASCII", reason: "r".repeat(500), overlong: "r".repeat(501) },
  { label: "Unicode", reason: `${"r".repeat(499)}😀`, overlong: `${"r".repeat(500)}😀` },
])("enforces the 500-character limit for $label reasons", async ({ reason, overlong }) => {
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ message: "Restore drill completed." }));
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);
  click("Restore drill");

  const dialog = within(await screen.findByRole("dialog", { name: "Restore drill" }));
  const field = dialog.getByRole("textbox", { name: /^Reason/ });
  const submit = dialog.getByRole("button", { name: "Run restore drill" });
  expect(field).not.toHaveAttribute("maxlength");
  expect(field).toHaveAccessibleDescription("Maximum 500 characters.");
  fireEvent.change(field, { target: { value: overlong } });
  fireEvent.click(submit);
  expect(await dialog.findByText("Enter a reason of 500 characters or fewer.")).toBeVisible();
  expect(field).toHaveValue(overlong);
  expect(fetcher).not.toHaveBeenCalled();

  fireEvent.change(field, { target: { value: reason } });
  fireEvent.click(submit);
  expect(await screen.findByText("Restore drill completed.")).toBeVisible();
  expect(fetcher).toHaveBeenCalledExactlyOnceWith(`${BASE}/restore-drill`, {
    ...requestOptions,
    method: "POST",
    body: JSON.stringify({ reason }),
    headers: { "Content-Type": "application/json" },
  });
});

it.each([
  {
    error: "restore_drill_audit_failed",
    expected:
      "The restore drill completed, but its audit record could not be saved. Reconcile the maintenance history before retrying.",
  },
  { error: "/var/private/iq.db locked", expected: "The maintenance request failed. Try again." },
])("shows only the safe restore-drill failure message for $error", async ({ error, expected }) => {
  const reply = Response.json(
    { ok: false, status: "failed", error, message: "Raw server error", log: "/var/private/iq.db" },
    { status: 500 },
  );
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValueOnce(reply));
  const { baseElement } = render(<MaintenanceTab />);
  click("Restore drill");
  const dialog = within(await screen.findByRole("dialog", { name: "Restore drill" }));
  fireEvent.change(dialog.getByRole("textbox", { name: /^Reason/ }), {
    target: { value: "Quarterly recovery check" },
  });
  fireEvent.click(dialog.getByRole("button", { name: "Run restore drill" }));

  expect(await dialog.findByText(expected, { exact: true })).toBeVisible();
  expect(baseElement).not.toHaveTextContent(
    /\/var\/private|Raw server error|restore_drill_audit_failed/,
  );
  if (error === "restore_drill_audit_failed") {
    expect(screen.queryByText("The maintenance request failed. Try again.")).toBeNull();
  }
});

it("shows a safe alert for an HTTP 500 response", async () => {
  const reply = Response.json({ error: "/var/private/iq.db locked" }, { status: 500 });
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValueOnce(reply));
  render(<MaintenanceTab />);

  click("Load maintenance status");
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/^The maintenance request failed\. Try again\.$/);
  expect(alert).not.toHaveTextContent(/\/var\/private|iq\.db/);
});

it.each([
  { label: "an array", value: Object.values(stores) },
  { label: "a missing status", value: { ...stores, "iq.db": undefined } },
  { label: "an unknown status", value: { ...stores, "iq.db": "unknown" } },
])("rejects $label in the stores payload", async ({ value }) => {
  const reply = Response.json({ stores: value });
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValueOnce(reply));
  render(<MaintenanceTab />);

  click("Load maintenance status");
  expect(await screen.findByRole("alert")).toHaveTextContent("nine expected store statuses");
  expect(screen.queryByRole("table")).toBeNull();
});

const operationCases = [
  ["Quiesced backup", "backup", "POST", 404, "Backup integrity verified."],
  ["Environment doctor", "doctor", "GET", 501, "SQLite FTS5 is available."],
] as const;

it.each(operationCases)(
  "confirms %s and shows the server receipt or unavailable notice",
  async (label, endpoint, method, status, message) => {
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ message, log: "Verification complete." }));
    if (endpoint === "backup") fetcher.mockResolvedValueOnce(Response.json({ stores }));
    fetcher.mockResolvedValueOnce(new Response(null, { status }));
    vi.stubGlobal("fetch", fetcher);
    render(<MaintenanceTab />);

    await confirmOperation(label, "Cancel");
    expect(fetcher).not.toHaveBeenCalled();
    await confirmOperation(label);
    expect(await screen.findByText(message)).toBeVisible();
    expect(screen.getByText("Verification complete.")).toBeVisible();
    expect(fetcher).toHaveBeenNthCalledWith(
      1,
      `${BASE}/${endpoint}`,
      method === "POST"
        ? {
            ...requestOptions,
            method: "POST",
            body: "{}",
            headers: { "Content-Type": "application/json" },
          }
        : requestOptions,
    );
    if (endpoint === "backup") {
      expect(fetcher).toHaveBeenNthCalledWith(2, `${BASE}/status`, requestOptions);
      expect(await screen.findByRole("table", { name: "SQLite stores" })).toBeVisible();
    }

    await confirmOperation(label);
    expect(await screen.findByRole("alert")).toHaveTextContent("Not enabled on this server");
    expect(screen.queryByText(message)).toBeNull();
    expect(screen.queryByText("Verification complete.")).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(endpoint === "backup" ? 3 : 2);
  },
);

it("reports a missing receipt even when the server responds with HTTP 200", async () => {
  vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json({})));
  render(<MaintenanceTab />);

  await confirmOperation("Quiesced backup");
  expect(await screen.findByRole("alert")).toHaveTextContent("no maintenance receipt");
});

it.each(["failed", "error"])("reports a %s receipt as an alert", async (status) => {
  const message = "The backup did not complete.";
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json({ status, message })),
  );
  render(<MaintenanceTab />);

  await confirmOperation("Quiesced backup");
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
});

it("distinguishes empty job history from returned schedules and logs", async () => {
  const day = "2026-12-23T01:00:00Z";
  const timestamp = "23 Dec 2026, 01:00 UTC";
  const fetcher = vi
    .fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({}))
    .mockResolvedValueOnce(
      Response.json({
        schedule: [{ name: "Daily backup", schedule: "Daily at 01:00 UTC", next_run_at: day }],
        logs: [{ name: "Daily backup", at: day, status: "Succeeded", message: "Stores verified" }],
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  render(<MaintenanceTab />);

  click("Load job history");
  expect(await screen.findByText("No job schedule returned.")).toBeVisible();
  expect(screen.getByText("No recent job logs returned.")).toBeVisible();
  click("Refresh jobs");
  const schedule = within(await screen.findByRole("table", { name: "Job schedule" }));
  const scheduledJob = `Daily backup Daily at 01:00 UTC ${timestamp}`;
  expect(schedule.getByRole("row", { name: scheduledJob })).toBeVisible();
  const logs = within(screen.getByRole("table", { name: "Recent job logs" }));
  const loggedJob = `Daily backup ${timestamp} Succeeded Stores verified`;
  expect(logs.getByRole("row", { name: loggedJob })).toBeVisible();
  expect(fetcher).toHaveBeenNthCalledWith(2, `${BASE}/jobs`, requestOptions);
});
