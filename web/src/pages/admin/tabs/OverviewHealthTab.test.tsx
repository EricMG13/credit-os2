import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import OverviewHealthTab from "./OverviewHealthTab";
import { overviewHealthApi } from "./overviewHealthApi";

const FORBIDDEN_COPY = /USD|Spend(?:s|ing)?|spent|\b(?:caps?|prices?)\b|cost-capped/i;
const OVERVIEW = "/admin/api/overview";
const MAINTENANCE = "/admin/api/maintenance/status";
const COMMIT = "d2155a146274824fff1d5c91eaeea021774c9d82";
const RELEASE = { commit: COMMIT, profile: "Work PC" };
const STORES = {
  "accounts.db": "healthy",
  "watchlists.db": "healthy",
  "screens.db": "healthy",
  "iq.db": "unavailable",
  "host_private.db": "healthy",
  "library.db": "healthy",
  "market.sqlite": "not_configured",
  "signal.db": "healthy",
  "shared_catalog.db": "healthy",
};

function stubHealth(overview: Response | Error, maintenance: Response | Error) {
  const replies = new Map<RequestInfo | URL, Response | Error>([
    [OVERVIEW, overview],
    [MAINTENANCE, maintenance],
  ]);
  const fetchHealth = vi.fn<typeof fetch>((url) => {
    const reply = replies.get(url);
    if (!reply) throw new Error("Unexpected health request");
    if (reply instanceof Error) return Promise.reject(reply);
    return Promise.resolve(reply.clone());
  });
  vi.stubGlobal("fetch", fetchHealth);
  return fetchHealth;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("keeps the existing sections visible and waits for an explicit health request", async () => {
  const fetchHealth = stubHealth(Response.json({ release: RELEASE }), Response.json({}));
  const { container } = render(
    <OverviewHealthTab>
      <h2>Configured pathways</h2>
    </OverviewHealthTab>,
  );

  expect(await screen.findByRole("heading", { name: "Configured pathways" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Load health status" })).toBeVisible();
  expect(fetchHealth).not.toHaveBeenCalled();
  expect(container).not.toHaveTextContent(FORBIDDEN_COPY);
});

it("loads health only once for two activations in the same tick", async () => {
  const fetchHealth = stubHealth(Response.json({ release: RELEASE }), Response.json({}));
  render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  const button = screen.getByRole("button", { name: "Load health status" });

  act(() => {
    fireEvent.click(button);
    fireEvent.click(button);
  });

  expect(fetchHealth).toHaveBeenCalledTimes(2);
  expect(button).toBeDisabled();
  expect(await screen.findByRole("button", { name: "Refresh health" })).toBeEnabled();
});

it("shows all nine store checks, release details and attention items", async () => {
  const fetchHealth = stubHealth(
    Response.json({
      release: RELEASE,
      stores: [{ name: "signal.db", status: "degraded" }],
      provider_cost_usd: "USD 12.40",
    }),
    Response.json({ stores: STORES }),
  );
  const { container } = render(<OverviewHealthTab>{null}</OverviewHealthTab>);

  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));
  expect(screen.getByText("Loading health status…")).toBeInTheDocument();
  expect(fetchHealth.mock.calls.map(([url, init]) => [url, init?.method ?? "GET"])).toEqual([
    [OVERVIEW, "GET"],
    [MAINTENANCE, "GET"],
  ]);

  const grid = await screen.findByRole("list", { name: "SQLite stores" });
  expect(within(grid).getAllByRole("listitem")).toHaveLength(9);
  for (const store of Object.keys(STORES)) expect(within(grid).getByText(store)).toBeVisible();
  expect(within(grid).getByText("Unavailable")).toBeVisible();
  expect(within(grid).getByText("Not configured")).toBeVisible();
  expect(screen.getByText("6 / 9")).toBeVisible();
  const serviceHealth = within(screen.getByRole("region", { name: "Service health" }));
  expect(serviceHealth.getByRole("heading", { name: "Service health", level: 3 })).toBeVisible();
  for (const name of ["Needs attention", "SQLite stores", "Release details"]) {
    expect(serviceHealth.getByRole("heading", { name, level: 4 })).toBeVisible();
  }
  expect(serviceHealth.getAllByRole("status")).toHaveLength(1);
  const attention = serviceHealth.getByRole("group", { name: "Needs attention" });
  expect(attention).toHaveTextContent("iq.db: Unavailable");
  expect(attention).toHaveTextContent("signal.db: Degraded");
  expect(attention).not.toHaveTextContent("market.sqlite");
  const release = screen.getByRole("region", { name: "Release details" });
  expect(within(release).getByText(COMMIT)).toBeVisible();
  expect(within(release).getByText("Work PC")).toBeVisible();
  expect(screen.getByRole("button", { name: "Refresh health" })).toBeVisible();
  expect(container).not.toHaveTextContent(FORBIDDEN_COPY);
});

it.each([
  [403, "Sign in as an admin"],
  [404, "Health status is unavailable"],
  [501, "Health status is unavailable"],
  [503, "The service could not load health status"],
])("shows an actionable alert and retries after HTTP %i", async (status, message) => {
  const error = Response.json({ error: "Internal USD cap detail" }, { status });
  stubHealth(error, error);
  const { container } = render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.queryByRole("list", { name: "SQLite stores" })).not.toBeInTheDocument();
  expect(container).not.toHaveTextContent(FORBIDDEN_COPY);

  const retry = stubHealth(Response.json({ release: RELEASE }), Response.json({ stores: STORES }));
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText(COMMIT)).toBeVisible();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(retry).toHaveBeenCalledTimes(2);
});

it.each([404, 503])(
  "shows maintenance results when the overview endpoint returns HTTP %i",
  async (status) => {
    stubHealth(new Response(null, { status }), Response.json({ stores: STORES }));
    render(<OverviewHealthTab>{null}</OverviewHealthTab>);
    fireEvent.click(screen.getByRole("button", { name: "Load health status" }));

    expect(await screen.findByText("Overview details are unavailable.")).toBeVisible();
    expect(screen.getByText("7 / 9")).toBeVisible();
    expect(screen.queryByText(COMMIT)).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  },
);

it("shows overview results when the maintenance request fails on the network", async () => {
  stubHealth(Response.json({ release: RELEASE }), new TypeError("Failed to fetch"));
  render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));

  expect(await screen.findByText("Maintenance checks are unavailable.")).toBeVisible();
  expect(screen.getByText(COMMIT)).toBeVisible();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("marks unreported stores when the surviving health endpoint has no checks", async () => {
  stubHealth(Response.json({}), new Response(null, { status: 503 }));
  render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));

  expect(await screen.findByText("Maintenance checks are unavailable.")).toBeVisible();
  const grid = screen.getByRole("list", { name: "SQLite stores" });
  expect(within(grid).getAllByText("Not reported")).toHaveLength(9);
  const integrity = within(screen.getByRole("region", { name: "Integrity and authority" }));
  expect(integrity.getByText("Unknown — not reported by server")).toBeVisible();
  expect(integrity.queryByText("Healthy")).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("rejects the load when neither health endpoint is supported", async () => {
  stubHealth(new Response(null, { status: 404 }), new Response(null, { status: 501 }));

  await expect(overviewHealthApi.load()).rejects.toThrow();
});

it("distinguishes omitted checks and filters unsafe release text", async () => {
  stubHealth(
    Response.json({
      release: { commit: COMMIT, profile: "Spend controls" },
      stores: [{ name: "accounts.db", status: "not_configured" }],
    }),
    new Response(null, { status: 501 }),
  );
  const { container } = render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));

  expect(await screen.findByText("Maintenance checks are unavailable.")).toBeVisible();
  const grid = screen.getByRole("list", { name: "SQLite stores" });
  expect(within(grid).getAllByText("Not reported")).toHaveLength(8);
  expect(screen.getByText("Unknown — not reported by server")).toBeVisible();
  expect(within(grid).getByText("Not configured")).toBeVisible();
  expect(screen.queryByRole("group", { name: "Needs attention" })).not.toBeInTheDocument();
  expect(container).not.toHaveTextContent(FORBIDDEN_COPY);
});

it.each([
  ["degraded", "Degraded"],
  ["unhealthy", "Unhealthy"],
  ["healthy", "Healthy"],
])("shows integrity warnings alongside the reported %s status", async (status, badge) => {
  stubHealth(
    Response.json({
      k12Health: {
        status,
        authorityComplete: false,
        authorityRevision: "authority-31",
        schemaMismatches: [{ store: "iq.db", reason: "Journal mode mismatch" }],
        missingEditions: [{ revisionId: "revision-17", reason: "File digest mismatch" }],
        ftsLag: [{ index: "fts_signal", reason: "Index epoch is stale" }],
        pendingMarkers: [{ store: "watchlists.db", kind: "save operations", count: 3 }],
      },
    }),
    Response.json({}),
  );
  render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));

  const card = await screen.findByRole("region", { name: "Integrity and authority" });
  expect(within(card).getByText(badge)).toBeVisible();
  expect(card).toHaveTextContent("Authority reconciliation: Incomplete · Revision authority-31");
  const warnings = within(card).getByRole("group", { name: "Integrity warnings" });
  expect(warnings).toBeVisible();
  expect(warnings).toHaveTextContent("Schema · iq.db — Journal mode mismatch");
  expect(warnings).toHaveTextContent("Edition · revision-17 — File digest mismatch");
  expect(warnings).toHaveTextContent("Search index · fts_signal — Index epoch is stale");
  expect(warnings).toHaveTextContent("Pending markers · watchlists.db — save operations (3)");
});

it("shows a failed marker check separately from a numeric marker count", async () => {
  stubHealth(
    Response.json({
      k12Health: {
        status: "degraded",
        pendingMarkers: [
          {
            store: "watchlists.db",
            kind: "pending_marker_check_failed",
            count: null,
            reason: "watchlists",
          },
          { store: "iq.db", kind: "pending_feedback", count: 0 },
          { store: "signal.db", kind: "negative count", count: -1 },
          { store: "accounts.db", kind: "fractional count", count: 1.5 },
        ],
      },
    }),
    Response.json({}),
  );
  render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));

  const warnings = await screen.findByRole("group", { name: "Integrity warnings" });
  const items = within(warnings).getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(items[0]).toHaveTextContent(
    "Pending marker check · watchlists.db — pending_marker_check_failed (watchlists)",
  );
  expect(items[0]).not.toHaveTextContent("(0)");
  expect(items[1]).toHaveTextContent("Pending markers · iq.db — pending_feedback (0)");
});

it("filters forbidden copy out of every integrity string field", async () => {
  stubHealth(
    Response.json({
      k12Health: {
        status: "degraded",
        authorityRevision: "USD 25",
        schemaMismatches: [{ store: "spent", reason: "caps" }],
        missingEditions: [{ revisionId: "prices", reason: "cost-capped" }],
        ftsLag: [{ index: "spending", reason: "USD 50" }],
        pendingMarkers: [{ store: "Spend", kind: "cap", count: 2 }],
      },
    }),
    Response.json({}),
  );
  const { container } = render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));

  const warnings = await screen.findByRole("group", { name: "Integrity warnings" });
  expect(within(warnings).getAllByRole("listitem")).toHaveLength(4);
  expect(container).not.toHaveTextContent(FORBIDDEN_COPY);
});

it.each([401, 403])("clears earlier results when a refresh returns HTTP %i", async (status) => {
  stubHealth(Response.json({ release: RELEASE }), Response.json({ stores: STORES }));
  render(<OverviewHealthTab>{null}</OverviewHealthTab>);
  fireEvent.click(screen.getByRole("button", { name: "Load health status" }));
  expect(await screen.findByText(COMMIT)).toBeVisible();

  stubHealth(Response.json({ release: RELEASE }), new Response(null, { status }));
  fireEvent.click(screen.getByRole("button", { name: "Refresh health" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Sign in as an admin");
  expect(screen.queryByText(COMMIT)).not.toBeInTheDocument();
});
