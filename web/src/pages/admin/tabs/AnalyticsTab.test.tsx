import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import AnalyticsTab from "./AnalyticsTab";

const EMPTY_MESSAGE = "No analytics metrics recorded for this timeframe.";

// Wire shape and nearest rank sample counts from summarize_operations.
const empty = {
  turnaround: {
    overall: { count: 0, p50_ms: null, p95_ms: null },
    by_pathway: {},
  },
  failures_by_status: { run: {}, module: {} },
  trust_mix: { evidence: {}, grounding: {}, readiness: {} },
  blank_proposal_causes: {},
  research_note_adoption_count: 0,
  human_model_agreement: { agrees: 0, differs: 0, count: 0 },
};

const metrics = {
  turnaround: {
    overall: { count: 3, p50_ms: 12_500, p95_ms: 78_000 },
    by_pathway: { lite_credit_assessment: { count: 3, p50_ms: 12_500, p95_ms: 78_000 } },
  },
  failures_by_status: { run: { failed: 1 }, module: { refused: 2 } },
  trust_mix: {
    evidence: { Working: 2, Sparse: 1 },
    grounding: { Strong: 2 },
    readiness: { Conditional: 2, "Not Decidable": 1 },
  },
  blank_proposal_causes: { insufficient_peers: 4 },
  research_note_adoption_count: 5,
  human_model_agreement: { agrees: 5, differs: 1, count: 6 },
};

function renderTab() {
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal("fetch", fetchMock);
  render(<AnalyticsTab />);
  return fetchMock;
}

function clickButton(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("shows the Admin heading and waits for explicit interaction before loading", () => {
  const fetchMock = renderTab();
  expect(screen.getByRole("heading", { name: "Operations and quality analytics" })).toBeVisible();
  expect(screen.getByRole("radio", { name: "All time", checked: true })).toBeVisible();
  expect(screen.getByRole("button", { name: "Load analytics" })).toBeEnabled();
  expect(fetchMock).not.toHaveBeenCalled();
});

it("renders the exact projection after the loading state", async () => {
  const fetchMock = renderTab();
  let finish: ((response: Response) => void) | undefined;
  const pending = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  fetchMock.mockReturnValueOnce(pending);

  clickButton("Load analytics");
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock.mock.calls[0]?.[0]).toBe("/admin/api/analytics");
  expect(screen.getByRole("status")).toHaveTextContent("Loading analytics");
  await act(async () => {
    finish?.(Response.json(metrics));
    await pending;
  });

  expect(screen.getByText("Runs timed").nextElementSibling).toHaveTextContent("3");
  expect(screen.getByText("Median (p50)").nextElementSibling).toHaveTextContent("12.5 s");
  expect(screen.getByText("95th percentile (p95)").nextElementSibling).toHaveTextContent(
    "1 min 18 s",
  );
  const failures = screen.getByRole("table", { name: "Run and module failures by status" });
  const refused = within(failures).getByRole("row", { name: "Refused 0 2" });
  expect(within(refused).getByRole("cell", { name: "2" })).toBeVisible();
  for (const label of ["Evidence", "Grounding", "Readiness"]) {
    expect(screen.getByRole("heading", { name: label })).toBeVisible();
  }
  expect(screen.getByText("Working").nextElementSibling).toHaveTextContent("2");
  expect(screen.getByText("Strong").nextElementSibling).toHaveTextContent("2");
  expect(screen.getByText("Not Decidable").nextElementSibling).toHaveTextContent("1");
  expect(screen.getByText("Insufficient peers").nextElementSibling).toHaveTextContent("4");
  expect(screen.getByText("Notes created").nextElementSibling).toHaveTextContent("5");
  expect(screen.getByText("Comparisons recorded").nextElementSibling).toHaveTextContent("6");
  expect(screen.getByText("Agrees with model").nextElementSibling).toHaveTextContent("5");
  expect(screen.getByText("Differs from model").nextElementSibling).toHaveTextContent("1");
});

it("shows minute and hour durations without losing fractional seconds", async () => {
  const fetchMock = renderTab();
  fetchMock.mockResolvedValueOnce(
    Response.json({
      ...empty,
      turnaround: {
        ...empty.turnaround,
        overall: { count: 2, p50_ms: 60_000, p95_ms: 3_600_500 },
      },
    }),
  );

  clickButton("Load analytics");
  expect(await screen.findByText("1 min 0 s")).toBeVisible();
  expect(screen.getByText("1 h 0 min 0.5 s")).toBeVisible();
});

it("sends rolling UTC cutoffs and ignores a superseded response", async () => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse("2026-12-23T12:00:00.000Z"));
  const fetchMock = renderTab();
  let finish: ((response: Response) => void) | undefined;
  const superseded = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  fetchMock
    .mockReturnValueOnce(superseded)
    .mockResolvedValueOnce(Response.json(empty))
    .mockResolvedValueOnce(Response.json(empty));

  fireEvent.click(screen.getByRole("radio", { name: "Last 7 days" }));
  fireEvent.click(screen.getByRole("radio", { name: "Last 30 days" }));
  expect(fetchMock.mock.calls[0]?.[0]).toBe(
    "/admin/api/analytics?since=2026-12-16T12%3A00%3A00.000Z",
  );
  expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
  expect(fetchMock.mock.calls[1]?.[0]).toBe(
    "/admin/api/analytics?since=2026-11-23T12%3A00%3A00.000Z",
  );
  expect(await screen.findByText(EMPTY_MESSAGE)).toBeVisible();
  await act(async () => {
    finish?.(Response.json(metrics));
    await superseded;
  });
  expect(screen.getByRole("status")).toHaveTextContent(EMPTY_MESSAGE);
  expect(screen.queryByText("Runs timed")).toBeNull();

  fireEvent.click(screen.getByRole("radio", { name: "All time" }));
  expect(fetchMock.mock.calls[2]?.[0]).toBe("/admin/api/analytics");
  expect(await screen.findByText(EMPTY_MESSAGE)).toBeVisible();
});

it("keeps non-run metrics visible when no run durations were recorded", async () => {
  const fetchMock = renderTab();
  fetchMock.mockResolvedValueOnce(Response.json({ ...empty, research_note_adoption_count: 2 }));
  clickButton("Load analytics");

  expect((await screen.findByText("Notes created")).nextElementSibling).toHaveTextContent("2");
  expect(screen.getByText("Runs timed").nextElementSibling).toHaveTextContent("0");
  expect(screen.getAllByText("Not recorded")).toHaveLength(2);
});

it.each([
  [403, "Analytics requires an authenticated admin account."],
  [404, "Analytics is unavailable on this service."],
  [501, "Analytics is unavailable on this service."],
])("shows HTTP %s as an error and retries the selected timeframe", async (status, message) => {
  const fetchMock = renderTab();
  fetchMock
    .mockResolvedValueOnce(Response.json({ error: "unavailable" }, { status }))
    .mockResolvedValueOnce(Response.json(empty));

  fireEvent.click(screen.getByRole("radio", { name: "Last 7 days" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.queryByText(EMPTY_MESSAGE)).toBeNull();
  clickButton("Retry");

  expect(await screen.findByText(EMPTY_MESSAGE)).toBeVisible();
  const retryPath = fetchMock.mock.calls[1]?.[0];
  expect(retryPath).toEqual(expect.stringMatching(/^\/admin\/api\/analytics\?since=/));
  expect(screen.getByRole("radio", { name: "Last 7 days", checked: true })).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("shows a recoverable error on network failure or an unexpected success payload", async () => {
  const fetchMock = renderTab();
  fetchMock.mockRejectedValueOnce(new TypeError("Network failure"));
  clickButton("Load analytics");
  expect(await screen.findByRole("alert")).toHaveTextContent("Analytics could not be loaded.");

  fetchMock.mockResolvedValueOnce(Response.json({}));
  clickButton("Retry");
  expect(await screen.findByRole("alert")).toHaveTextContent("Analytics could not be loaded.");
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it("lists runs flagged as stalled by the live activity feed", async () => {
  const fetchMock = renderTab();
  const run = {
    id: "run-1",
    issuer_name: "Stalled issuer",
    status: "running",
    stalled: true,
    pathway: "lite_credit_assessment",
    submitted_by: "",
    started_at: "2026-12-23T10:00:00Z",
    name_differs: false,
    files: 1,
    modules: [],
    reason: "",
  };
  fetchMock.mockResolvedValueOnce(
    Response.json({
      updated: "2026-12-23T12:00:00Z",
      held: "",
      runs: [run, { ...run, id: "run-2", issuer_name: "Active issuer", stalled: false }],
      unreadable: 1,
    }),
  );

  clickButton("Check live run status");
  expect(fetchMock.mock.calls[0]?.[0]).toBe("/connected/activity");
  const link = await screen.findByRole("link", { name: "Stalled issuer" });
  expect(link).toHaveAttribute("href", "/run/run-1");
  expect(screen.getByText(/Flagged as stalled/)).toBeVisible();
  expect(screen.queryByText("Active issuer")).toBeNull();
  expect(screen.getByText("Unreadable run records: 1")).toBeVisible();
  expect(screen.getByText("Run cancellation is unavailable in this tab.")).toBeVisible();
});
