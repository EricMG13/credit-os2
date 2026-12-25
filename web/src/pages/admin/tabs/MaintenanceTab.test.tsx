import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import MaintenanceTab from "./MaintenanceTab";

const BASE = "/admin/api/maintenance";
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
  const dialog = await screen.findByRole("dialog", { name });
  fireEvent.click(within(dialog).getByRole("button", { name: decision }));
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
  expect(fetcher).toHaveBeenNthCalledWith(1, `${BASE}/status`, { cache: "no-store" });

  click("Refresh");
  expect(await screen.findByRole("row", { name: "iq.db Private Healthy" })).toBeVisible();
  expect(fetcher).toHaveBeenCalledTimes(2);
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
      .mockResolvedValueOnce(Response.json({ message, log: "Verification complete." }))
      .mockResolvedValueOnce(new Response(null, { status }));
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
            cache: "no-store",
            method: "POST",
            body: "{}",
            headers: { "Content-Type": "application/json" },
          }
        : { cache: "no-store" },
    );

    await confirmOperation(label);
    expect(await screen.findByRole("alert")).toHaveTextContent("Not enabled on this server");
    expect(screen.queryByText(message)).toBeNull();
    expect(screen.queryByText("Verification complete.")).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(2);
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
  expect(fetcher).toHaveBeenNthCalledWith(2, `${BASE}/jobs`, { cache: "no-store" });
});
