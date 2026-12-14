import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NotificationsBell } from "../../clean-sheet/NotificationsDrawer";
import { RunActivity } from "./RunActivity";
import { readCompletedReports } from "./runActivityParts";
import { CostVisibility } from "./costVisibility";
import { RunProgress } from "./RunProgress";

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("C-12 RunActivity completed runs and inline multi-row resume", () => {
  it("shows completed/published runs on /runs and renders inline Resume stopped run on ALL eligible stopped rows", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url =
          typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
        if (url === "/connected/activity") {
          return Promise.resolve(
            Response.json({
              updated: "2026-12-08T00:15:00Z",
              held: "",
              unreadable: 0,
              runs: [],
              ended: [
                {
                  id: "20261207-230000-03",
                  issuer_name: "Allison Transmission",
                  pathway: "credit_snapshot",
                  status: "failed",
                  reason: "stopped: context_limit",
                  ended_at: "2026-12-07T23:00:00Z",
                  submitted_by: "Analyst",
                  resumable: true,
                },
                {
                  id: "20261207-210000-02",
                  issuer_name: "Allison Transmission",
                  pathway: "credit_snapshot",
                  status: "capped",
                  reason: "Spending cap reached",
                  ended_at: "2026-12-07T21:00:00Z",
                  submitted_by: "Analyst",
                  resumable: true,
                },
                {
                  id: "20261207-193800-01",
                  issuer_name: "Allison Transmission",
                  pathway: "credit_snapshot",
                  status: "interrupted",
                  reason: "Interrupted",
                  ended_at: "2026-12-07T19:38:00Z",
                  submitted_by: "Analyst",
                  resumable: true,
                },
              ],
              ended_total: 3,
            }),
          );
        }
        if (url === "/connected/reports") {
          return Promise.resolve(
            Response.json({
              reports: [
                {
                  id: "20261208-001144-01",
                  issuer: "Allison Transmission",
                  asOf: "2026-11-13",
                  pathway: "credit_snapshot",
                },
                {
                  id: "20261208-001145-02",
                  issuer: "Harbour Packaging",
                  asOf: "2026-11-12",
                  pathway: "lite_credit_assessment",
                  not_assessable: ["CP-3"],
                },
                {
                  id: "20261208-001146-03",
                  issuer: "Meridian Foods",
                  asOf: "2026-11-11",
                  pathway: "credit_snapshot",
                  delivered_with_gaps: ["CP-2"],
                },
              ],
            }),
          );
        }
        throw new Error(`Unexpected fetch ${url}`);
      }),
    );

    render(<RunActivity mode="live" />);

    const completed = await screen.findByRole("region", { name: "Completed" });
    expect(within(completed).getByRole("link", { name: "Allison Transmission" })).toHaveAttribute(
      "href",
      "/report/20261208-001144-01",
    );
    expect(within(completed).getByText("Delivered")).toBeVisible();
    expect(within(completed).getAllByText("Delivered with gaps")).toHaveLength(2);
    expect(within(completed).getByText(/1 module delivered with gaps/)).toBeVisible();
    expect(within(completed).getAllByRole("link", { name: "Run details" })[0]).toHaveAttribute(
      "href",
      "/run/20261208-001146-03",
    );
    expect(within(completed).getAllByRole("link", { name: "Run details" })[1]).toHaveAttribute(
      "href",
      "/run/20261208-001145-02",
    );
    expect(within(completed).getAllByRole("link", { name: "Run details" })[2]).toHaveAttribute(
      "href",
      "/run/20261208-001144-01",
    );

    const ended = screen.getByRole("region", { name: "Ended without a report" });
    const resumeLinks = within(ended).getAllByRole("link", { name: "Resume stopped run" });
    expect(resumeLinks).toHaveLength(3);
    expect(resumeLinks.map((link) => link.getAttribute("href"))).toEqual([
      "/run/20261207-230000-03?resume=1",
      "/run/20261207-210000-02?resume=1",
      "/run/20261207-193800-01?resume=1",
    ]);
  });

  it("preserves keyboard focus on a Completed row across 5-second polls", async () => {
    vi.useFakeTimers({
      toFake: [
        "setTimeout",
        "clearTimeout",
        "Date",
        "requestAnimationFrame",
        "cancelAnimationFrame",
      ],
    });
    let pollCount = 0;
    try {
      vi.stubGlobal(
        "fetch",
        vi.fn((input: RequestInfo | URL) => {
          const url =
            typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
          if (url === "/connected/activity") {
            pollCount += 1;
            return Promise.resolve(
              Response.json({
                updated: `2026-12-08T00:15:0${String(pollCount)}Z`,
                held: "",
                unreadable: 0,
                runs: [],
                ended: [],
                ended_total: 0,
              }),
            );
          }
          if (url === "/connected/reports") {
            return Promise.resolve(
              Response.json({
                reports: [
                  {
                    id: "20261208-001144-01",
                    issuer: "Allison Transmission",
                    asOf: "2026-11-13",
                    pathway: "credit_snapshot",
                  },
                ],
              }),
            );
          }
          throw new Error(`Unexpected fetch ${url}`);
        }),
      );

      render(<RunActivity mode="live" />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      const completed = screen.getByRole("region", { name: "Completed" });
      const detailsLink = within(completed).getByRole("link", { name: "Run details" });
      detailsLink.focus();
      expect(document.activeElement).toBe(detailsLink);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(5000);
      });
      expect(pollCount).toBeGreaterThanOrEqual(2);
      expect(document.activeElement).toBe(detailsLink);
    } finally {
      vi.useRealTimers();
    }
  });

  it("Reader never sees actionable Resume on multiple eligible stopped rows", async () => {
    const meta = document.createElement("meta");
    meta.name = "credit-os-sign-in";
    meta.content = "on";
    document.head.appendChild(meta);
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url =
          typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
        if (url === "/connected/context") {
          return Promise.resolve(
            Response.json({
              run: { as_of: "2026-12-08", pathway: "credit_snapshot", case_kind: "credit" },
              identity: { issuer_name: "", issuer_id: "" },
              run_access: { can_prepare: false, analyst_name: "Reader User" },
            }),
          );
        }
        if (url === "/connected/activity") {
          return Promise.resolve(
            Response.json({
              updated: "2026-12-08T00:15:00Z",
              held: "",
              unreadable: 0,
              runs: [],
              ended: [
                {
                  id: "20261207-230000-03",
                  issuer_name: "Allison Transmission",
                  pathway: "credit_snapshot",
                  status: "failed",
                  reason: "stopped",
                  ended_at: "2026-12-07T23:00:00Z",
                  submitted_by: "Analyst",
                  resumable: true,
                },
                {
                  id: "20261207-210000-02",
                  issuer_name: "Allison Transmission",
                  pathway: "credit_snapshot",
                  status: "capped",
                  reason: "capped",
                  ended_at: "2026-12-07T21:00:00Z",
                  submitted_by: "Analyst",
                  resumable: true,
                },
              ],
              ended_total: 2,
            }),
          );
        }
        if (url === "/connected/reports") return Promise.resolve(Response.json({ reports: [] }));
        throw new Error(`Unexpected fetch ${url}`);
      }),
    );

    try {
      render(<RunActivity mode="live" />);
      const ended = await screen.findByRole("region", { name: "Ended without a report" });
      expect(within(ended).queryByRole("link", { name: /Resume/i })).toBeNull();
      expect(within(ended).queryByRole("button", { name: /Resume/i })).toBeNull();
    } finally {
      meta.remove();
    }
  });
});

describe("C-12 RunProgress real module statuses, node differentiation & flat cards", () => {
  it("shows Delivered/Not assessable/Resumed states, distinguishes resumed vs new nodes, omits Model false gap, and flattens inner borders", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url =
          typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
        if (url === "/connected/activity/20261208-001144-01") {
          return Promise.resolve(
            Response.json({
              id: "20261208-001144-01",
              issuer_name: "Allison Transmission",
              as_of: "2026-11-13",
              pathway: "credit_snapshot",
              status: "finished",
              reason: "",
              stopped_by: "",
              claimed_at: "2026-12-08T00:00:00Z",
              started_at: "2026-12-08T00:01:00Z",
              ended_at: "2026-12-08T00:11:44Z",
              observed_at: "2026-12-08T00:11:44Z",
              resumed_from: "20261207-230000-03",
              retained_modules: ["CP-0", "CP-1"],
              modules: [
                ["CP-0", "done"],
                ["CP-1", "done"],
                ["CP-MODEL", "done"],
                ["CP-2", "done"],
                ["CP-3", "done"],
                ["Report", "done"],
              ],
              module_outputs: [
                {
                  module: "CP-0",
                  assessment: "readable",
                  provenance: "retained-response",
                  response_sha256: "a".repeat(64),
                },
                {
                  module: "CP-1",
                  assessment: "not-assessable",
                  provenance: "retained-response",
                  response_sha256: "b".repeat(64),
                },
                {
                  module: "CP-2",
                  assessment: "readable",
                  provenance: "new-response",
                  response_sha256: "c".repeat(64),
                },
                {
                  module: "CP-3",
                  assessment: "delivered-with-gaps",
                  provenance: "new-response",
                  response_sha256: "d".repeat(64),
                },
              ],
              cap: "30",
              spent: "7.78",
              settled_spent: "7.78",
              held: "0",
              events: [],
            }),
          );
        }
        if (url === "/connected/report/20261208-001144-01") {
          return Promise.resolve(
            Response.json({
              id: "20261208-001144-01",
              issuer: "Allison Transmission",
              asOf: "2026-11-13",
              pathway: "credit_snapshot",
              not_assessable: ["CP-1"],
            }),
          );
        }
        throw new Error(`Unexpected fetch ${url}`);
      }),
    );

    render(
      <CostVisibility.Provider value={true}>
        <RunProgress id="20261208-001144-01" mode="live" />
      </CostVisibility.Provider>,
    );

    const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
    const cp0 = within(pipeline).getByText("Source readiness").closest("li") as HTMLElement;
    const cp1 = within(pipeline).getByText("Financial foundation").closest("li") as HTMLElement;
    const cp2 = within(pipeline).getByText("Fundamental credit").closest("li") as HTMLElement;
    const cp3 = within(pipeline).getByText("Security selection").closest("li") as HTMLElement;

    expect(cp0).toHaveTextContent("Delivered");
    expect(cp0).toHaveTextContent("Carried over");
    expect(cp0.querySelector("[data-node]")).toHaveClass("border-info-mark", "bg-info-fill");

    expect(cp1).toHaveTextContent("Not assessable");
    expect(cp1.querySelector("[data-node]")).toHaveClass("border-dashed", "border-warning-mark");

    expect(cp2).toHaveTextContent("Delivered");
    expect(cp2).not.toHaveTextContent("Carried over");
    expect(cp2.querySelector("[data-node]")).toHaveClass("border-border-hairline");
    expect(cp2.querySelector("[data-node]")).not.toHaveClass("border-success-mark/50");

    expect(cp3).toHaveTextContent("Delivered with gaps");
    expect(cp3.querySelector("[data-node]")).toHaveClass("border-dashed", "border-warning-mark");
    expect(screen.getByText(/carrying over 2 accepted modules/i)).toBeVisible();
    expect(
      screen.getByText(
        /Assessments: 2 delivered · 1 delivered with gaps · 1 not assessable · 2 carried over/,
      ),
    ).toBeVisible();

    // CP-MODEL (Model) must not generate a spurious missing-assessment prose line.
    expect(screen.queryByText(/No assessment status is recorded for/i)).toBeNull();

    // Inner Well containers inside the bordered Pipeline Tile must not add nested card borders.
    const tile = screen.getByRole("region", { name: "Pipeline" });
    const spendSection = within(tile).getByRole("region", { name: "Spend" });
    expect(spendSection.firstElementChild?.className).not.toMatch(/\bborder\b/);
    expect(pipeline.closest("div")?.className).not.toMatch(/\bborder-border-hairline\b/);
  });
});

describe("C-12 NotificationsDrawer stale cleanup and exact count parity", () => {
  it("excludes superseded stopped runs, clears resolved runs, and maintains exact unread parity", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
        if (path === "/connected/activity") {
          return Promise.resolve(
            Response.json({
              updated: "2026-12-08T00:00:00Z",
              held: "",
              ended_total: 3,
              runs: [],
              ended: [
                {
                  id: "20261207-230000-03",
                  issuer_name: "Allison Transmission",
                  pathway: "credit_snapshot",
                  status: "failed",
                  reason: "provider",
                  ended_at: "2026-12-07T23:00:00Z",
                  submitted_by: "",
                },
                {
                  id: "20261207-220000-02",
                  issuer_name: "Northbridge",
                  pathway: "credit_snapshot",
                  status: "failed",
                  reason: "provider",
                  ended_at: "2026-12-07T22:00:00Z",
                  submitted_by: "",
                  active_resume: "20261208-001000-04",
                },
                {
                  id: "20261207-210000-01",
                  issuer_name: "Meridian Foods",
                  pathway: "lite_credit_assessment",
                  status: "capped",
                  reason: "Spending cap reached",
                  ended_at: "2026-12-08T00:05:00Z",
                  submitted_by: "",
                },
              ],
            }),
          );
        }
        if (path === "/connected/reports") {
          return Promise.resolve(
            Response.json({
              reports: [
                {
                  id: "20261208-001144-01",
                  issuer: "Allison Transmission",
                  asOf: "2026-11-13",
                  pathway: "credit_snapshot",
                },
              ],
            }),
          );
        }
        if (path === "/connected/notifications") {
          return Promise.resolve(Response.json({ notifications: [], unread: 0 }));
        }
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );

    render(<NotificationsBell readOnly={false} signal={false} watch />);

    // Both Allison (superseded by completed 20261208-001144-01) and Northbridge (active_resume)
    // are resolved, leaving only Meridian Foods (1 unread).
    const bell = await screen.findByRole("button", { name: "Notifications, 1 unread" });
    expect(bell).toHaveTextContent("1");

    fireEvent.click(bell);
    const dialog = await screen.findByRole("dialog", { name: "Notifications" });
    expect(within(dialog).getAllByLabelText("Unread")).toHaveLength(1);
    expect(within(dialog).getByText("Meridian Foods")).toBeVisible();
    expect(within(dialog).queryByText("Allison Transmission")).toBeNull();
    expect(within(dialog).queryByText("Northbridge")).toBeNull();

    // Mark all read works even when ended_at > activity.updated, and Clear resolved removes ended alerts.
    fireEvent.click(within(dialog).getByRole("button", { name: "Mark all read" }));
    expect(
      screen.getByRole("button", { name: "Notifications", hidden: true }),
    ).toHaveAccessibleName("Notifications");

    fireEvent.click(within(dialog).getByRole("button", { name: "Clear resolved" }));
    expect(within(dialog).queryByText("Meridian Foods")).toBeNull();
    expect(await within(dialog).findByText("All caught up")).toBeVisible();
  });

  it("keeps unread live runs unread when Clear resolved dismisses ended alerts (Failure Mode A)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
        if (path === "/connected/activity") {
          return Promise.resolve(
            Response.json({
              updated: "2026-12-08T10:05:00Z",
              held: "",
              ended_total: 1,
              runs: [
                {
                  id: "20261208-100000-01",
                  issuer_name: "Northbridge",
                  pathway: "credit_snapshot",
                  status: "running",
                  reason: "",
                  submitted_by: "Analyst",
                  started_at: "2026-12-08T10:00:00Z",
                  name_differs: false,
                  stalled: false,
                  files: 1,
                  modules: [["CP-0", "running"]],
                },
              ],
              ended: [
                {
                  id: "20261208-095000-01",
                  issuer_name: "Meridian Foods",
                  pathway: "credit_snapshot",
                  status: "failed",
                  reason: "stopped",
                  ended_at: "2026-12-08T09:50:00Z",
                  submitted_by: "Analyst",
                },
              ],
            }),
          );
        }
        if (path === "/connected/reports") return Promise.resolve(Response.json({ reports: [] }));
        if (path === "/connected/notifications") {
          return Promise.resolve(Response.json({ notifications: [], unread: 0 }));
        }
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );

    render(<NotificationsBell readOnly={false} signal={false} watch />);
    const bell = await screen.findByRole("button", { name: "Notifications, 2 unread" });
    fireEvent.click(bell);
    const dialog = await screen.findByRole("dialog", { name: "Notifications" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Clear resolved" }));

    expect(within(dialog).queryByText("Meridian Foods")).toBeNull();
    expect(within(dialog).getByText("Northbridge")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Notifications, 1 unread", hidden: true }),
    ).toBeInTheDocument();
  });

  it("does not resurrect skewed already-read live runs when Clear resolved runs after Mark all read (Failure Mode B)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
        if (path === "/connected/activity") {
          return Promise.resolve(
            Response.json({
              updated: "2026-12-08T10:05:00Z",
              held: "",
              ended_total: 1,
              runs: [
                {
                  id: "20261208-103000-01",
                  issuer_name: "Northbridge",
                  pathway: "credit_snapshot",
                  status: "running",
                  reason: "",
                  submitted_by: "Analyst",
                  started_at: "2026-12-08T10:30:00Z",
                  name_differs: false,
                  stalled: false,
                  files: 1,
                  modules: [["CP-0", "running"]],
                },
              ],
              ended: [
                {
                  id: "20261208-095000-01",
                  issuer_name: "Meridian Foods",
                  pathway: "credit_snapshot",
                  status: "failed",
                  reason: "stopped",
                  ended_at: "2026-12-08T09:50:00Z",
                  submitted_by: "Analyst",
                },
              ],
            }),
          );
        }
        if (path === "/connected/reports") return Promise.resolve(Response.json({ reports: [] }));
        if (path === "/connected/notifications") {
          return Promise.resolve(Response.json({ notifications: [], unread: 0 }));
        }
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );

    render(<NotificationsBell readOnly={false} signal={false} watch />);
    const bell = await screen.findByRole("button", { name: "Notifications, 2 unread" });
    fireEvent.click(bell);
    const dialog = await screen.findByRole("dialog", { name: "Notifications" });

    fireEvent.click(within(dialog).getByRole("button", { name: "Mark all read" }));
    expect(
      screen.getByRole("button", { name: "Notifications", hidden: true }),
    ).toHaveAccessibleName("Notifications");

    fireEvent.click(within(dialog).getByRole("button", { name: "Clear resolved" }));
    expect(
      screen.getByRole("button", { name: "Notifications", hidden: true }),
    ).toHaveAccessibleName("Notifications");
  });

  it("logs a warning when readCompletedReports fails open while not aborted, and stays silent on abort", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const networkErr = new Error("network down");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(networkErr));

    const liveController = new AbortController();
    await expect(readCompletedReports(liveController.signal)).resolves.toBeNull();
    expect(warn).toHaveBeenCalledTimes(1);
    expect(warn).toHaveBeenCalledWith("Could not load completed reports:", networkErr);

    warn.mockClear();
    const abortedController = new AbortController();
    abortedController.abort();
    await expect(readCompletedReports(abortedController.signal)).resolves.toBeNull();
    expect(warn).not.toHaveBeenCalled();
  });
});
