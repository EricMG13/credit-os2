import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunActivity } from "./RunActivity";
import { RunProgress } from "./RunProgress";
import { ANALYST_NAME_RULE } from "./start/analystName";
import { AdminCosts } from "./costVisibility.testWrapper";

const RUN_ID = "20261124-210000-01";
const NEW_RUN_ID = "20261124-220000-02";

function makeRun(over: Record<string, unknown> = {}) {
  return {
    id: RUN_ID,
    status: "failed",
    issuer_name: "Northbridge",
    as_of: "2025-03-31",
    pathway: "credit_snapshot",
    modules: [
      ["CP-0", "done"],
      ["CP-1", "done"],
      ["CP-2", "stopped"],
      ["Report", "waiting"],
    ],
    cap: "30",
    spent: "6.4",
    settled_spent: "5.2",
    held: "1.2",
    started_at: "2026-11-24T21:00:00Z",
    ended_at: "2026-11-24T21:05:00Z",
    observed_at: "2026-11-24T21:05:00Z",
    stopped_by: "checker",
    reason: "Draft rejected for CP-2.",
    events: [
      { kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-2" },
      { kind: "stopped", at: "2026-11-24T21:05:00Z" },
    ],
    resumable: true,
    ...over,
  };
}

function makePreview(over: Record<string, unknown> = {}) {
  return {
    run_id: RUN_ID,
    issuer_id: "northbridge",
    issuer_name: "Northbridge",
    as_of: "2025-03-31",
    pathway: "credit_snapshot",
    model: "gpt-5.4",
    effort: "medium",
    status: "failed",
    reason: "Draft rejected for CP-2.",
    accepted_modules: ["CP-0", "CP-1"],
    remaining_modules: ["CP-2", "CP-4"],
    ordered_modules: ["CP-0", "CP-1", "CP-2", "CP-4"],
    cap: "20",
    cap_ceiling: "30",
    previous_cap: "30",
    hold: "2.5",
    estimated_remaining: "6.25",
    estimate_note: "Estimated from remaining module benchmarks.",
    previous_spent: "6.4",
    previous_unsettled: "1.2",
    prior: null,
    prior_choice: "auto",
    web_lookup: true,
    web_search: true,
    actor_locked: false,
    submitted_by: "Eric G",
    digest: "sha256:abc123",
    ...over,
  };
}

function makeEndedRow(over: Record<string, unknown> = {}) {
  return {
    id: RUN_ID,
    issuer_name: "Northbridge",
    pathway: "credit_snapshot",
    status: "failed",
    reason: "Stopped at CP-2.",
    ended_at: "2026-11-24T21:05:00Z",
    submitted_by: "Eric G",
    ...over,
  };
}

function makeActivity(over: Record<string, unknown> = {}) {
  return {
    updated: "2026-11-24T21:05:00Z",
    held: "",
    unreadable: 0,
    runs: [],
    ended: [],
    ended_total: 0,
    ...over,
  };
}

function setSignInMeta(on: boolean) {
  document.querySelector('meta[name="credit-os-sign-in"]')?.remove();
  if (!on) return;
  const meta = document.createElement("meta");
  meta.name = "credit-os-sign-in";
  meta.content = "on";
  document.head.appendChild(meta);
}

function stubRoutes(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url =
      typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    return Promise.resolve(handler(url, init));
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  cleanup();
  setSignInMeta(false);
  window.history.replaceState(null, "", "/");
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("RunProgress fault-tolerant resume", () => {
  it("shows both Resume stopped run and Use this run's inputs while keeping alert paragraph count at 2", async () => {
    stubRoutes((url) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      throw new Error(`Unexpected fetch ${url}`);
    });
    render(<RunProgress id={RUN_ID} mode="live" />, { wrapper: AdminCosts });
    const alert = await screen.findByRole("alert");
    expect(alert.querySelectorAll("p")).toHaveLength(2);
    expect(within(alert).getByRole("button", { name: "Resume stopped run" })).toBeVisible();
    expect(
      within(alert).getByText(/skip already-accepted modules without re-paying/i),
    ).toBeVisible();
    const restart = within(alert).getByRole("link", { name: "Use this run's inputs" });
    expect(restart).toHaveAttribute("href", `/start?from=${RUN_ID}`);
    expect(restart.closest("p")).toBeNull();
    expect(restart.parentElement).toHaveTextContent("Review the inputs in a new draft.");
  });

  it("omits Resume stopped run when the stopped run is not resumable", async () => {
    stubRoutes((url) => {
      if (url === `/connected/activity/${RUN_ID}`)
        return Response.json(makeRun({ resumable: false }));
      throw new Error(`Unexpected fetch ${url}`);
    });
    render(<RunProgress id={RUN_ID} mode="live" />, { wrapper: AdminCosts });
    const alert = await screen.findByRole("alert");
    expect(within(alert).queryByRole("button", { name: "Resume stopped run" })).toBeNull();
    expect(within(alert).getByRole("link", { name: "Use this run's inputs" })).toBeVisible();
  });

  it.each([
    [
      { prior_history: [{ id: "a", as_of: "2024-12-31", pathway: "credit_snapshot" }] },
      "Compared with 1 earlier run",
    ],
    [
      {
        prior_history: [
          { id: "a", as_of: "2024-09-30", pathway: "credit_snapshot" },
          { id: "b", as_of: "2024-12-31", pathway: "credit_snapshot" },
        ],
        overflow_count: 0,
      },
      "Compared with 2 earlier runs",
    ],
    [
      {
        prior_history: [
          { id: "a", as_of: "2024-09-30", pathway: "credit_snapshot" },
          { id: "b", as_of: "2024-12-31", pathway: "credit_snapshot" },
        ],
        overflow_count: 3,
      },
      "Compared with 2 earlier runs; 3 older outside the window",
    ],
    [{}, null],
  ])("states the compared history in the resume preview: %o", async (fields, line) => {
    stubRoutes((url) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume`) return Response.json(makePreview(fields));
      throw new Error(`Unexpected fetch ${url}`);
    });
    render(<RunProgress id={RUN_ID} mode="live" />, { wrapper: AdminCosts });
    fireEvent.click(await screen.findByRole("button", { name: "Resume stopped run" }));
    const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    expect(await within(dialog).findByText("Fresh spending cap")).toBeVisible();
    if (line === null) expect(within(dialog).queryByText(/Compared with/)).toBeNull();
    else expect(within(dialog).getByText(line, { exact: true })).toBeVisible();
  });

  it("opens preview modal with reader module names (zero CP- codes), validates analyst name, and posts exact X-Shown-Cap", async () => {
    const onNavigate = vi.fn();
    let postHeaders: Headers | undefined;
    let postBody: unknown;
    stubRoutes((url, init) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume` && (!init?.method || init.method === "GET")) {
        return Response.json(makePreview());
      }
      if (url === `/api/runs/${RUN_ID}/resume` && init?.method === "POST") {
        postHeaders = new Headers(init.headers);
        postBody = JSON.parse(typeof init.body === "string" ? init.body : "{}");
        return Response.json({
          run: NEW_RUN_ID,
          status: "queued",
          resumed_from: RUN_ID,
          retained_modules: ["CP-0", "CP-1"],
          cap: "20",
        });
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={RUN_ID} mode="live" onNavigate={onNavigate} />, {
      wrapper: AdminCosts,
    });
    fireEvent.click(await screen.findByRole("button", { name: "Resume stopped run" }));

    const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    expect(await within(dialog).findByText("USD 20.00")).toBeVisible();
    expect(within(dialog).getByText(/As of 31 March 2025/)).toBeVisible();
    expect(dialog.textContent).not.toContain("2025-03-31");
    expect(within(dialog).getByText("USD 2.50")).toBeVisible();
    expect(within(dialog).getByText("USD 6.25")).toBeVisible();
    expect(within(dialog).getByText("USD 6.40")).toBeVisible();
    expect(within(dialog).getByText("Includes USD 1.20 unsettled or unknown")).toBeVisible();

    const capLabel = within(dialog).getByText("Fresh spending cap");
    expect(capLabel).toHaveClass("text-text-primary");
    expect(capLabel.parentElement).toHaveClass("border-brand-200", "bg-brand-50");
    const holdLabel = within(dialog).getByText("Single-call hold");
    expect(holdLabel.parentElement).toHaveClass("border-border-hairline");

    const skippedBadge = within(dialog).getByText("Source readiness");
    const remainingBadge = within(dialog).getByText("Fundamental credit");
    expect(skippedBadge).toBeVisible();
    expect(within(dialog).getByText("Financial foundation")).toBeVisible();
    expect(remainingBadge).toBeVisible();
    expect(within(dialog).getByText("Legal & covenants")).toBeVisible();
    expect(skippedBadge).toHaveClass("bg-utility-neutral-50");
    expect(skippedBadge).not.toHaveClass("bg-utility-brand-50");
    expect(remainingBadge).toHaveClass("bg-utility-brand-50");
    expect(dialog.textContent).not.toMatch(/CP-/);

    const submit = within(dialog).getByRole("button", { name: "Approve and resume run" });
    expect(submit).toBeDisabled();

    const nameInput = within(dialog).getByLabelText("Your name");
    fireEvent.change(nameInput, { target: { value: "InvalidName" } });
    expect(within(dialog).getByText(ANALYST_NAME_RULE)).toBeVisible();

    const checkbox = within(dialog).getByRole("checkbox");
    fireEvent.click(checkbox);
    expect(submit).toBeDisabled();

    fireEvent.change(nameInput, { target: { value: "Ada L" } });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);

    await waitFor(() => {
      expect(onNavigate).toHaveBeenCalledWith(`/run/${NEW_RUN_ID}`);
    });
    expect(postHeaders?.get("X-Shown-Cap")).toBe("20");
    expect(postBody).toEqual({
      approved: true,
      digest: "sha256:abc123",
      submitted_by: "Ada L",
    });
  });

  it("hides analyst name input and omits submitted_by when actor_locked is true", async () => {
    const onNavigate = vi.fn();
    let postBody: unknown;
    stubRoutes((url, init) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume` && (!init?.method || init.method === "GET")) {
        return Response.json(makePreview({ actor_locked: true, submitted_by: "Locked Analyst" }));
      }
      if (url === `/api/runs/${RUN_ID}/resume` && init?.method === "POST") {
        postBody = JSON.parse(typeof init.body === "string" ? init.body : "{}");
        return Response.json({
          run: NEW_RUN_ID,
          status: "queued",
          resumed_from: RUN_ID,
          retained_modules: ["CP-0", "CP-1"],
          cap: "20",
        });
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={RUN_ID} mode="live" initialResume onNavigate={onNavigate} />, {
      wrapper: AdminCosts,
    });
    const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    expect(await within(dialog).findByText("Locked Analyst")).toBeVisible();
    expect(within(dialog).queryByLabelText("Your name")).toBeNull();

    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve and resume run" }));

    await waitFor(() => {
      expect(onNavigate).toHaveBeenCalledWith(`/run/${NEW_RUN_ID}`);
    });
    expect(postBody).toEqual({ approved: true, digest: "sha256:abc123" });
  });

  it("auto-opens once on initialResume or ?resume=1 and stays closed after dismissing", async () => {
    let previewCalls = 0;
    stubRoutes((url) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume`) {
        previewCalls += 1;
        return Response.json(makePreview());
      }
      throw new Error(`Unexpected fetch ${url}`);
    });
    window.history.replaceState(null, "", `/run/${RUN_ID}?resume=1`);

    render(<RunProgress id={RUN_ID} mode="live" />, { wrapper: AdminCosts });
    const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    await within(dialog).findByText("USD 20.00");
    expect(previewCalls).toBe(1);

    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Resume stopped run" })).toBeNull();
    });
    expect(previewCalls).toBe(1);
  });

  it("renders honest unmeasured estimate and delivery-only breakdown when applicable", async () => {
    stubRoutes((url) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume`) {
        return Response.json(
          makePreview({
            estimated_remaining: null,
            estimate_note: "Cost estimate is unavailable for this model.",
            remaining_modules: [],
          }),
        );
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={RUN_ID} mode="live" initialResume />, { wrapper: AdminCosts });
    const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    expect(await within(dialog).findByText("Not measured")).toBeVisible();
    expect(within(dialog).getByText("Cost estimate is unavailable for this model.")).toBeVisible();
    expect(
      within(dialog).getByText(
        "All analytical modules are already accepted. Resuming will only assemble and publish the report.",
      ),
    ).toBeVisible();
  });

  it("sanitizes preview and submit errors through serviceText", async () => {
    stubRoutes((url, init) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume` && (!init?.method || init.method === "GET")) {
        return Response.json({ error: "Cannot resume because CP-2 is locked." }, { status: 409 });
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={RUN_ID} mode="live" initialResume />, { wrapper: AdminCosts });
    const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent("This run cannot be resumed");
    expect(alert).toHaveTextContent("Cannot resume because Fundamental credit is locked.");
    expect(dialog.textContent).not.toMatch(/CP-/);
    expect(
      within(dialog).getByRole("link", { name: "Start new run from these files" }),
    ).toHaveAttribute("href", `/start?from=${RUN_ID}`);
    cleanup();

    stubRoutes((url, init) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume` && (!init?.method || init.method === "GET")) {
        return Response.json(makePreview());
      }
      if (url === `/api/runs/${RUN_ID}/resume` && init?.method === "POST") {
        return Response.json({ error: "CP-4 changed since preview." }, { status: 409 });
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={RUN_ID} mode="live" initialResume />, { wrapper: AdminCosts });
    const submitDialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    await within(submitDialog).findByText("USD 20.00");
    fireEvent.click(within(submitDialog).getByRole("checkbox"));
    fireEvent.click(within(submitDialog).getByRole("button", { name: "Approve and resume run" }));

    const submitAlert = await within(submitDialog).findByRole("alert");
    expect(submitAlert).toHaveTextContent("Could not resume run");
    expect(submitAlert).toHaveTextContent("Legal & covenants changed since preview.");
    expect(submitDialog.textContent).not.toMatch(/CP-/);
  });

  it("renders friendly unreachable message instead of raw browser fetch errors on resume preview and submit", async () => {
    stubRoutes((url, init) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume` && (!init?.method || init.method === "GET")) {
        return Promise.reject(new TypeError("Failed to fetch"));
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={RUN_ID} mode="live" initialResume />, { wrapper: AdminCosts });
    const dialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent("The service cannot be reached");
    expect(alert.textContent).not.toContain("Failed to fetch");
    cleanup();

    stubRoutes((url, init) => {
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume` && (!init?.method || init.method === "GET")) {
        return Response.json(makePreview());
      }
      if (url === `/api/runs/${RUN_ID}/resume` && init?.method === "POST") {
        return Promise.reject(new TypeError("Failed to fetch"));
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={RUN_ID} mode="live" initialResume />, { wrapper: AdminCosts });
    const submitDialog = await screen.findByRole("dialog", { name: "Resume stopped run" });
    await within(submitDialog).findByText("USD 20.00");
    fireEvent.click(within(submitDialog).getByRole("checkbox"));
    fireEvent.click(within(submitDialog).getByRole("button", { name: "Approve and resume run" }));

    const submitAlert = await within(submitDialog).findByRole("alert");
    expect(submitAlert).toHaveTextContent("The service cannot be reached");
    expect(submitAlert.textContent).not.toContain("Failed to fetch");
  });

  it("shows Open resumed run instead of Resume stopped run when active_resume is present", async () => {
    stubRoutes((url) => {
      if (url === `/connected/activity/${RUN_ID}`) {
        return Response.json(makeRun({ resumable: true, active_resume: NEW_RUN_ID }));
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={RUN_ID} mode="live" initialResume />, { wrapper: AdminCosts });
    const alert = await screen.findByRole("alert");
    expect(within(alert).queryByRole("button", { name: "Resume stopped run" })).toBeNull();
    expect(within(alert).getByRole("link", { name: "Open resumed run" })).toHaveAttribute(
      "href",
      `/run/${NEW_RUN_ID}`,
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("renders Resumed badge and provenance notice with human module names on a resumed run", async () => {
    stubRoutes((url) => {
      if (url === `/connected/activity/${NEW_RUN_ID}`) {
        return Response.json(
          makeRun({
            id: NEW_RUN_ID,
            status: "running",
            reason: "",
            resumed_from: RUN_ID,
            retained_modules: ["CP-0", "CP-1"],
            resumable: false,
          }),
        );
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunProgress id={NEW_RUN_ID} mode="live" />, { wrapper: AdminCosts });
    expect(await screen.findByText("Resumed")).toBeVisible();
    const link = screen.getByRole("link", { name: "View earlier stopped run" });
    expect(link).toHaveAttribute("href", `/run/${RUN_ID}`);
    const carriedList = screen.getByRole("list", { name: "Carried-over modules" });
    expect(within(carriedList).getByText("Source readiness")).toBeVisible();
    expect(within(carriedList).getByText("Financial foundation")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/CP-/);
  });

  it("hides Resume stopped run and skips ?resume=1 auto-open for a signed-in Reader", async () => {
    setSignInMeta(true);
    let previewCalled = false;
    stubRoutes((url) => {
      if (url === "/connected/context") {
        return Response.json({
          run: { as_of: "2026-11-24", pathway: "credit_snapshot", case_kind: "credit" },
          identity: { issuer_name: "", issuer_id: "" },
          run_access: { can_prepare: false, analyst_name: "Reader R" },
        });
      }
      if (url === `/connected/activity/${RUN_ID}`) return Response.json(makeRun());
      if (url === `/api/runs/${RUN_ID}/resume`) {
        previewCalled = true;
        return Response.json(makePreview());
      }
      throw new Error(`Unexpected fetch ${url}`);
    });
    window.history.replaceState(null, "", `/run/${RUN_ID}?resume=1`);

    render(<RunProgress id={RUN_ID} mode="live" />, { wrapper: AdminCosts });
    const alert = await screen.findByRole("alert");
    await waitFor(() => {
      expect(within(alert).getByText(/Draft rejected/)).toBeVisible();
    });
    // E-RN-07: a Reader does not prepare runs, so no "Use this run's inputs" either.
    expect(within(alert).queryByRole("link", { name: "Use this run's inputs" })).toBeNull();
    expect(within(alert).queryByRole("button", { name: "Resume stopped run" })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(previewCalled).toBe(false);
  });
});

describe("RunActivity fault-tolerant resume", () => {
  it("renders resume and start-new links on resumable ended rows, Open resumed run on active_resume, and omits both otherwise", async () => {
    stubRoutes((url) => {
      if (url === "/connected/activity") {
        return Response.json(
          makeActivity({
            runs: [
              {
                id: "run-live-resumed",
                issuer_name: "Live Resumed Co",
                pathway: "credit_snapshot",
                status: "running",
                reason: "",
                submitted_by: "Eric G",
                started_at: "2026-11-24T21:00:00Z",
                name_differs: false,
                stalled: false,
                files: 2,
                modules: [
                  ["CP-0", "done"],
                  ["CP-1", "running"],
                ],
                resumed_from: "old-1",
              },
              {
                id: "run-wait-resumed",
                issuer_name: "Waiting Resumed Co",
                pathway: "credit_snapshot",
                status: "queued",
                reason: "",
                submitted_by: "Eric G",
                started_at: "",
                name_differs: false,
                stalled: false,
                files: 1,
                modules: [],
                resumed_from: "old-2",
              },
            ],
            ended: [
              makeEndedRow({ id: "ended-resumable", issuer_name: "Resumable Co", resumable: true }),
              makeEndedRow({
                id: "ended-active",
                issuer_name: "Active Resume Co",
                resumable: true,
                active_resume: "run-live-resumed",
              }),
              makeEndedRow({
                id: "ended-plain",
                issuer_name: "Plain Stopped Co",
                resumable: false,
              }),
            ],
            ended_total: 3,
          }),
        );
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunActivity mode="live" />);
    const resumableRow = (await screen.findByRole("link", { name: "Resumable Co" })).closest(
      "li",
    ) as HTMLElement;
    const resumeLink = within(resumableRow).getByRole("link", { name: "Resume stopped run" });
    expect(resumeLink).toHaveAttribute("href", "/run/ended-resumable?resume=1");
    expect(resumeLink).toHaveClass("font-medium");
    const startNewLink = within(resumableRow).getByRole("link", {
      name: "Start new run from these files",
    });
    expect(startNewLink).toHaveAttribute("href", "/start?from=ended-resumable");
    expect(startNewLink).toHaveClass("font-normal");

    const activeRow = screen
      .getByRole("link", { name: "Active Resume Co" })
      .closest("li") as HTMLElement;
    expect(within(activeRow).getByRole("link", { name: "Open resumed run" })).toHaveAttribute(
      "href",
      "/run/run-live-resumed",
    );
    expect(within(activeRow).queryByRole("link", { name: "Resume stopped run" })).toBeNull();

    const plainRow = screen
      .getByRole("link", { name: "Plain Stopped Co" })
      .closest("li") as HTMLElement;
    expect(within(plainRow).queryByRole("link", { name: "Resume stopped run" })).toBeNull();
    expect(within(plainRow).queryByRole("link", { name: "Open resumed run" })).toBeNull();
    expect(
      within(plainRow).queryByRole("link", { name: "Start new run from these files" }),
    ).toBeNull();

    const runningRegion = screen.getByRole("region", { name: "Running" });
    expect(within(runningRegion).getByText("Resumed")).toBeVisible();
    const waitingRegion = screen.getByRole("region", { name: "Waiting" });
    expect(within(waitingRegion).getByText("Resumed")).toBeVisible();
  });

  it("hides Resume stopped run for signed-in Readers while keeping Open resumed run visible", async () => {
    setSignInMeta(true);
    stubRoutes((url) => {
      if (url === "/connected/context") {
        return Response.json({
          run: { as_of: "2026-11-24", pathway: "credit_snapshot", case_kind: "credit" },
          identity: { issuer_name: "", issuer_id: "" },
          run_access: { can_prepare: false, analyst_name: "Reader R" },
        });
      }
      if (url === "/connected/activity") {
        return Response.json(
          makeActivity({
            ended: [
              makeEndedRow({ id: "ended-resumable", issuer_name: "Resumable Co", resumable: true }),
              makeEndedRow({
                id: "ended-active",
                issuer_name: "Active Resume Co",
                resumable: true,
                active_resume: NEW_RUN_ID,
              }),
            ],
            ended_total: 2,
          }),
        );
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunActivity mode="live" />);
    await screen.findByRole("link", { name: "Resumable Co" });
    expect(screen.queryByRole("link", { name: "Resume stopped run" })).toBeNull();
    expect(screen.getByRole("link", { name: "Open resumed run" })).toHaveAttribute(
      "href",
      `/run/${NEW_RUN_ID}`,
    );
  });

  it("restores focus cleanly to the run's issuer link when a focused Resume stopped run link disappears on poll", async () => {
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
    stubRoutes((url) => {
      if (url === "/connected/activity") {
        pollCount += 1;
        return Response.json(
          makeActivity({
            ended: [
              makeEndedRow(
                pollCount === 1
                  ? { id: RUN_ID, issuer_name: "Northbridge", resumable: true }
                  : {
                      id: RUN_ID,
                      issuer_name: "Northbridge",
                      resumable: true,
                      active_resume: NEW_RUN_ID,
                    },
              ),
            ],
            ended_total: 1,
          }),
        );
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunActivity mode="live" />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });
    const resumeLink = screen.getByRole("link", { name: "Resume stopped run" });
    act(() => {
      resumeLink.focus();
    });
    expect(resumeLink).toHaveFocus();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(32);
    });
    expect(screen.queryByRole("link", { name: "Resume stopped run" })).toBeNull();
    expect(screen.getByRole("link", { name: "Northbridge" })).toHaveFocus();
  });

  it("keeps focus on Open resumed run across unchanged polls and restores to the ended row issuer link when it disappears", async () => {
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
    const activePayload = () =>
      makeActivity({
        runs: [
          {
            id: "new-1",
            issuer_name: "Northbridge",
            pathway: "credit_snapshot",
            status: "running",
            reason: "",
            submitted_by: "Eric G",
            started_at: "2026-11-24T21:06:00Z",
            name_differs: false,
            stalled: false,
            files: 2,
            modules: [["CP-0", "running"]],
            resumed_from: "old-1",
          },
        ],
        ended: [
          makeEndedRow({
            id: "old-1",
            issuer_name: "Northbridge",
            resumable: true,
            active_resume: "new-1",
          }),
        ],
        ended_total: 1,
      });

    stubRoutes((url) => {
      if (url === "/connected/activity") {
        pollCount += 1;
        if (pollCount <= 2) return Response.json(activePayload());
        return Response.json(
          makeActivity({
            runs: [],
            ended: [
              makeEndedRow({
                id: "old-1",
                issuer_name: "Northbridge",
                resumable: true,
              }),
            ],
            ended_total: 1,
          }),
        );
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunActivity mode="live" />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });

    const openResumedLink = screen.getByRole("link", { name: "Open resumed run" });
    act(() => {
      openResumedLink.focus();
    });
    expect(openResumedLink).toHaveFocus();

    // Second poll returns the exact same payload: focus must stay on Open resumed run.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(32);
    });
    expect(screen.getByRole("region", { name: "Runs" })).not.toHaveFocus();
    expect(screen.getByRole("link", { name: "Open resumed run" })).toHaveFocus();

    // Third poll clears active_resume and new-1 finishes: focus restores to old-1's issuer link.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(32);
    });
    expect(screen.queryByRole("link", { name: "Open resumed run" })).toBeNull();
    const endedRegion = screen.getByRole("region", { name: "Ended without a report" });
    expect(within(endedRegion).getByRole("link", { name: "Northbridge" })).toHaveFocus();
  });

  it("remounts Open resumed run and restores focus when active_resume swaps to a different run ID", async () => {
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
    stubRoutes((url) => {
      if (url === "/connected/activity") {
        pollCount += 1;
        const activeId = pollCount === 1 ? "resume-1" : "resume-2";
        return Response.json(
          makeActivity({
            ended: [
              makeEndedRow({
                id: "old-1",
                issuer_name: "Northbridge",
                resumable: true,
                active_resume: activeId,
              }),
            ],
            ended_total: 1,
          }),
        );
      }
      throw new Error(`Unexpected fetch ${url}`);
    });

    render(<RunActivity mode="live" />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });

    const firstLink = screen.getByRole("link", { name: "Open resumed run" });
    expect(firstLink).toHaveAttribute("href", "/run/resume-1");
    act(() => {
      firstLink.focus();
    });
    expect(firstLink).toHaveFocus();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(32);
    });
    const secondLink = screen.getByRole("link", { name: "Open resumed run" });
    expect(secondLink).toHaveAttribute("href", "/run/resume-2");
    expect(secondLink).not.toBe(firstLink);
    expect(screen.getByRole("link", { name: "Northbridge" })).toHaveFocus();
  });
});
