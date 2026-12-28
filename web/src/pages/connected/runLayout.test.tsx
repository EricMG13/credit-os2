import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "./ConnectedApp";

const ID = "20261124-210000-01";
const run = {
  id: ID,
  status: "running",
  issuer_name: "Northbridge",
  as_of: "2025-03-31",
  pathway: "credit_snapshot",
  modules: [
    ["CP-0", "done"],
    ["CP-1", "running"],
    ["CP-4", "waiting"],
    ["Report", "waiting"],
  ],
  cap: "25",
  spent: "7.4",
  settled_spent: "6.1",
  held: "1.3",
  started_at: "2026-11-24T21:00:00Z",
  observed_at: "2026-11-24T21:04:10Z",
  events: [{ kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-1" }],
  reason: "",
};

type RouteReply = { body: unknown; status?: number } | (() => Response | Promise<Response>);
let unexpectedFetchUrls: string[] = [];

function serveRoutes(routes: Record<string, RouteReply>) {
  const table = new Map(Object.entries(routes));
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = input instanceof Request ? input.url : String(input);
      const { pathname } = new URL(url, "http://localhost");
      const reply = table.get(pathname);
      if (!reply) {
        unexpectedFetchUrls.push(pathname);
        return Promise.reject(new Error(`Unexpected fetch URL: ${pathname}`));
      }
      if (typeof reply === "function") {
        return Promise.resolve(reply());
      }
      return Promise.resolve(Response.json(reply.body, { status: reply.status ?? 200 }));
    }),
  );
}

function serve(body: unknown, status = 200) {
  serveRoutes({
    [`/connected/activity/${ID}`]: { body, status },
    "/connected/activity": { body, status },
    "/connected/reports":
      status >= 200 && status < 300 ? { body: { reports: [] }, status } : { body, status },
  });
}

afterEach(() => {
  const unexpected = unexpectedFetchUrls;
  unexpectedFetchUrls = [];
  cleanup();
  vi.unstubAllGlobals();
  expect(unexpected).toEqual([]);
});

describe("Run progress layout", () => {
  it("draws the live run as the staged pipeline with the Report as its own last stage", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
    expect(
      within(pipeline)
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual(["Sources1", "Financials1", "Structure and market1", "Report delivery1"]);
    const running = within(pipeline).getByText("Financial foundation").closest("li");
    expect(running).toHaveTextContent("Running");
    expect(running).toHaveAttribute("aria-current", "step");
    expect(running?.querySelector("[data-edge='running']")).toHaveClass("pipeline-flow");
    // Only the path into the running module moves: its own edge in (it sits on the trunk).
    expect(pipeline.querySelectorAll(".pipeline-flow")).toHaveLength(1);
  });

  it("makes the pipeline the h2 of its region, with the stage names beneath it", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    await screen.findByRole("list", { name: "Modules in this run" });
    const region = screen.getByRole("region", { name: "Pipeline" });
    expect(
      within(region).getByRole("heading", { level: 2, name: "Module pipeline" }),
    ).toBeVisible();
    expect(screen.getAllByRole("heading", { level: 3 }).length).toBeGreaterThan(0);
    expect(screen.queryAllByRole("heading").map((h) => h.tagName)).not.toContain("H4");
  });

  it("moves nothing on a run that has ended", async () => {
    serve({
      ...run,
      status: "capped",
      reason: "Stopped at the cap.",
      ended_at: "2026-11-24T21:05:00Z",
    });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
    expect(pipeline.querySelector(".pipeline-flow, .pipeline-flow-y")).toBeNull();
  });

  it("hides the Spend section and Spend against cap meter from ConnectedApp", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    await screen.findByRole("region", { name: "Activity" });
    expect(screen.queryByRole("region", { name: "Spend" })).toBeNull();
    expect(screen.queryByRole("progressbar", { name: "Spend against cap" })).toBeNull();
    expect(screen.queryByText(/USD/)).toBeNull();
    expect(screen.queryByText("Synthetic test")).toBeNull();
  });

  it("sets the elapsed numerals in mono and their units in the text face", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const line = (await screen.findByText("Elapsed")).parentElement as HTMLElement;
    expect(within(line).getByText("Started at 21:00:00 UTC")).toBeVisible();
    // The value reads as the record's own text, spaces included.
    expect(line.children[1]?.textContent).toBe("4 min 10 s");
    expect([...line.querySelectorAll(".font-mono")].map((node) => node.textContent)).toEqual([
      "4",
      "10",
    ]);
  });

  it("draws the Modules finished meter and states how many modules", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const meter = await screen.findByRole("progressbar", { name: "Modules finished" });
    expect(screen.getAllByRole("progressbar")).toEqual([meter]);
    expect(meter).toHaveAttribute("aria-valuetext", "1 of 3 modules");
    // The numerals are the figure; the word "modules" is text, as on Run activity.
    const figure = screen.getByText("1 of 3");
    expect(figure).toBeVisible();
    expect(figure).toHaveClass("font-mono");
    expect(figure.parentElement).toHaveTextContent("1 of 3 modules");
    expect(figure.parentElement).not.toHaveClass("font-mono");
  });

  it("draws each module's state on its node (finished, running, queued)", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
    const node = (name: string) => within(pipeline).getByText(name).closest("li");
    expect(node("Source readiness")).toHaveTextContent("Finished");
    expect(node("Financial foundation")).toHaveTextContent("Running");
    expect(node("Legal & covenants")).toHaveTextContent("Queued");
    expect(node("Report")).toHaveTextContent("Queued");
  });

  it("renders the pipeline cleanly without a spend region", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const pipeline = await screen.findByRole("region", { name: "Pipeline" });
    expect(screen.queryByRole("region", { name: "Spend" })).toBeNull();
    const heading = within(pipeline).getByRole("heading", { level: 2 });
    expect(heading).toHaveTextContent("Module pipeline");
    expect(heading.parentElement?.parentElement?.className ?? "").not.toMatch(
      /lg:grid-cols-|lg:col-start-/,
    );
    expect(within(pipeline).getByRole("list", { name: "Modules in this run" })).toBeVisible();
  });

  it("draws the loading page in the same layout as the loaded one", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => undefined)),
    );
    const { unmount } = render(<ConnectedApp path={`/run/${ID}`} mode="synthetic" />);
    const loading = (
      await screen.findByRole("status", { name: "Loading run progress" })
    ).querySelectorAll("section");
    const shapes = [...loading].map((tile) => [
      tile.getAttribute("aria-label")?.replace(", loading", ""),
      tile.className,
    ]);
    unmount();
    vi.unstubAllGlobals();
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="synthetic" />);
    await screen.findByRole("list", { name: "Modules in this run" });
    for (const [label, classes] of shapes) {
      expect(screen.getByRole("region", { name: label ?? "" }).className).toBe(classes);
    }
  });

  it("marks a synthetic run from the first paint, before the run has loaded", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => undefined)),
    );
    render(<ConnectedApp path={`/run/${ID}`} mode="synthetic" />);
    expect(screen.getByText("Synthetic test")).toBeVisible();
    expect(screen.getByRole("status", { name: "Loading run progress" })).toBeVisible();
  });

  const stopped = {
    ...run,
    status: "failed",
    stopped_by: "checker",
    reason: "The checks rejected a draft.",
    ended_at: "2026-11-24T21:03:30Z",
  };

  it("names the recorded cause and reports its rejected drafts", async () => {
    serve({
      ...stopped,
      stopped_module: "CP-2A",
      modules: [
        ["CP-0", "done"],
        ["CP-2", "stopped"],
        ["CP-2A", "stopped"],
        ["CP-2D", "stopped"],
        ["Report", "waiting"],
      ],
      events: [
        { kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-2" },
        { kind: "module_started", at: "2026-11-24T21:03:01Z", module: "CP-2A" },
        { kind: "module_started", at: "2026-11-24T21:03:02Z", module: "CP-2D" },
        { kind: "draft_rejected", at: "2026-11-24T21:03:20Z", module: "CP-2A" },
        { kind: "draft_rejected", at: "2026-11-24T21:03:25Z", module: "CP-2A" },
        { kind: "stopped", at: "2026-11-24T21:03:30Z" },
      ],
    });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const alert = await screen.findByRole("alert");
    expect(
      within(alert).getByText(
        "Where it stopped: Downside. The run stopped here after the checks rejected its draft 2 times.",
      ),
    ).toBeVisible();
    expect(alert).not.toHaveTextContent("Fundamental credit");
  });

  it.each([undefined, null])("keeps the alert at run level for cause %s", async (cause) => {
    serve({
      ...stopped,
      stopped_module: cause,
      modules: [
        ["CP-0", "done"],
        ["CP-2", "stopped"],
        ["CP-2A", "stopped"],
        ["Report", "waiting"],
      ],
      events: [
        { kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-2" },
        { kind: "module_started", at: "2026-11-24T21:03:01Z", module: "CP-2A" },
        { kind: "stopped", at: "2026-11-24T21:03:30Z" },
      ],
    });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Where it stopped: the run record does not say.")).toBeVisible();
    expect(alert).not.toHaveTextContent("Fundamental credit");
    expect(alert).not.toHaveTextContent("Downside");
  });

  it("draws the stop notice, with its action inside, when the record gives no reason", async () => {
    serve({ ...stopped, reason: "" });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const alert = await screen.findByRole("alert");
    // The badge and the notice's title say the run failed; the notice does not say it a third time.
    expect(within(alert).queryByText(/Run failed\./)).toBeNull();
    expect(within(alert).getByText("The run record gives no reason.")).toBeVisible();
    const again = within(alert).getByRole("link", { name: "Use this run's inputs" });
    expect(again).toHaveAttribute("href", `/start?from=${ID}`);
    // One such control, not one in the header as well.
    expect(screen.getAllByRole("link", { name: "Use this run's inputs" })).toHaveLength(1);
  });

  it("states the gap when the record does not say where a stopped run stopped", async () => {
    serve({
      ...stopped,
      status: "capped",
      stopped_by: "",
      modules: [
        ["CP-0", "done"],
        ["CP-1", "done"],
        ["Report", "waiting"],
      ],
    });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Where it stopped: the run record does not say.")).toBeVisible();
  });

  it("draws no empty well and no empty key when the run lists no modules", async () => {
    serve({ ...run, modules: [] });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    await screen.findByRole("region", { name: "Pipeline" });
    expect(screen.queryByRole("list", { name: "Pipeline key" })).toBeNull();
    expect(screen.queryByRole("list", { name: "Modules in this run" })).toBeNull();
    expect(screen.getByText("No analytical modules listed")).toBeVisible();
  });

  it("reads the feed as one list, newest first, each event across one row", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const activity = await screen.findByRole("region", { name: "Activity" });
    const feed = activity.querySelector("ul");
    // No newspaper columns: the order down the page is the order in time.
    expect(feed?.className ?? "").not.toMatch(/columns-/);
    expect(within(activity).getByText("Newest first · times in UTC")).toBeVisible();
    // The zone is said once, in the heading band, not on every row.
    for (const time of activity.querySelectorAll("time"))
      expect(time.textContent).toMatch(/^\d{2}:\d{2}:\d{2}$/);
  });

  it("shows the newest eight events and keeps the earlier ones behind one disclosure", async () => {
    const codes = ["CP-0", "CP-1", "CP-1A", "CP-DR", "CP-4", "CP-2"];
    serve({
      ...run,
      events: codes.flatMap((module, index) => [
        { kind: "module_started", at: `2026-11-24T21:0${String(index)}:10Z`, module },
        { kind: "module_accepted", at: `2026-11-24T21:0${String(index)}:50Z`, module },
      ]),
    });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const activity = await screen.findByRole("region", { name: "Activity" });
    const all = activity.querySelectorAll("article");
    // Twelve module events and the run's start: nothing recorded is dropped.
    expect(all).toHaveLength(13);
    const earlier = activity.querySelector("details");
    expect(earlier).not.toBeNull();
    expect(earlier).not.toHaveAttribute("open");
    expect(earlier?.querySelector("summary")).toHaveTextContent("Earlier events (5)");
    expect(earlier?.querySelectorAll("article")).toHaveLength(5);
    // The newest is the first row outside the disclosure.
    expect(all[0]).toHaveTextContent("Fundamental credit");
    expect(all[0]).toHaveTextContent("21:05:50");
    expect(all[0]?.closest("details")).toBeNull();
  });

  it("says why and where on separate lines, then the action with its note, not one run-on paragraph", async () => {
    serve({ ...stopped, reason: "The checks rejected a draft." });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const alert = await screen.findByRole("alert");
    const lines = [...alert.querySelectorAll("p")];
    expect(lines).toHaveLength(2);
    expect(lines[0]).toHaveTextContent(/^The checks rejected a draft\.$/);
    expect(lines[1]).toHaveTextContent(/^Where it stopped: /);
    const again = within(alert).getByRole("link", { name: "Use this run's inputs" });
    // The action is not inside a sentence, and its note sits beside it.
    expect(again.closest("p")).toBeNull();
    expect(again.parentElement).toHaveTextContent(
      "Review the inputs in a new draft before starting a fresh run.",
    );
    expect(again).toHaveAccessibleDescription(
      "Review the inputs in a new draft before starting a fresh run.",
    );
  });

  it("closes a reason the service left without a full stop, so the next line does not run on", async () => {
    serve({ ...stopped, status: "capped", stopped_by: "", reason: "Spending cap reached" });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Spending cap reached.")).toBeVisible();
    expect(alert).not.toHaveTextContent("Spending cap reached Where it stopped");
    // A reason that ends its own sentence is left as written.
    cleanup();
    serve({ ...stopped, reason: "Did it stop? Yes!" });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    expect(within(await screen.findByRole("alert")).getByText("Did it stop? Yes!")).toBeVisible();
  });

  it("makes the page's buttons and links 44px tall on a phone", async () => {
    serve({ ...stopped, reason: "x" });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const again = await screen.findByRole("link", { name: "Use this run's inputs" });
    expect(again).toHaveClass("max-md:min-h-11");
  });

  it("says where a stopped run stopped and what to do, inside its notice", async () => {
    serve({
      ...stopped,
      modules: [
        ["CP-0", "done"],
        ["CP-4", "stopped"],
        ["Report", "waiting"],
      ],
      events: [
        { kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-4" },
        { kind: "stopped", at: "2026-11-24T21:03:30Z" },
      ],
    });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(/Where it stopped: Legal & covenants\./)).toBeVisible();
    expect(within(alert).getByText(/Review the inputs in a new draft/)).toBeVisible();
    expect(screen.queryByRole("link", { name: "Open report" })).toBeNull();
  });

  it("draws non-cost gap tiles without spend gaps when unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
    );
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    expect(await screen.findByText("The service cannot be reached")).toBeVisible();
    expect(screen.getByText("Progress is not known while this run cannot be read.")).toBeVisible();
    expect(screen.getByText("No activity is known.")).toBeVisible();
    expect(screen.queryByText("Spend is not known.")).toBeNull();
    expect(screen.queryByText(/USD/)).toBeNull();
  });
});

describe("Run activity layout", () => {
  const live = (id: string, issuer: string, extra: object = {}) => ({
    id,
    issuer_name: issuer,
    pathway: "credit_snapshot",
    status: "running",
    reason: "",
    submitted_by: "",
    started_at: "",
    name_differs: false,
    stalled: false,
    files: 1,
    modules: [
      ["CP-0", "done"],
      ["CP-1", "running"],
      ["CP-2", "waiting"],
    ],
    ...extra,
  });
  const ended = (id: string, issuer: string, reason: string) => ({
    id,
    issuer_name: issuer,
    pathway: "credit_snapshot",
    status: "failed",
    reason,
    ended_at: "2026-11-23T10:00:00Z",
    submitted_by: "",
  });
  const list = {
    updated: "2026-11-24T21:04:10Z",
    held: "",
    runs: [
      live("a", "Alder Metals"),
      live("w", "Waiting Co", { status: "queued", reason: "3 runs are already running" }),
    ],
    ended: [ended("b", "Birch Retail", "The checks rejected a draft of the legal module.")],
    ended_total: 1,
  };

  it("draws a run in flight as one compact row: state, modules done of total, and the module it is on", async () => {
    serve(list);
    render(<ConnectedApp path="/runs" mode="live" />);
    await screen.findByRole("link", { name: "Alder Metals" });
    const running = screen.getByRole("region", { name: "Running" });
    const rows = within(running).getAllByRole("listitem");
    expect(rows).toHaveLength(1);
    expect(within(rows[0] as HTMLElement).getByText("1 of 3")).toHaveClass("font-mono");
    expect(within(rows[0] as HTMLElement).getAllByRole("progressbar")).toHaveLength(1);
    expect(within(rows[0] as HTMLElement).getByText("Now: Financial foundation")).toBeVisible();
    // The per-module view is Run progress's: the row does not list every module.
    expect(rows[0]).not.toHaveTextContent("Fundamental credit");
    expect(within(running).queryByRole("grid")).toBeNull();
  });

  it("says what a run is doing when only the report is left, from the record's own row", async () => {
    serve({
      ...list,
      runs: [
        live("a", "Alder Metals", {
          modules: [
            ["CP-0", "done"],
            ["CP-1", "done"],
            ["Report", "running"],
          ],
        }),
      ],
    });
    render(<ConnectedApp path="/runs" mode="live" />);
    const row = (await screen.findByRole("link", { name: "Alder Metals" })).closest("li");
    expect(row).toHaveTextContent("2 of 2");
    expect(within(row as HTMLElement).getByText("Now: Report delivery")).toBeVisible();
  });

  it("names every module that is running, none left to a count", async () => {
    serve({
      ...list,
      runs: [
        live("a", "Alder Metals", {
          modules: [
            ["CP-0", "done"],
            ["CP-2", "running"],
            ["CP-2A", "running"],
            ["CP-2D", "running"],
            ["CP-2E", "running"],
          ],
        }),
      ],
    });
    render(<ConnectedApp path="/runs" mode="live" />);
    const row = (await screen.findByRole("link", { name: "Alder Metals" })).closest("li");
    expect(within(row as HTMLElement).getByText(/^Now: /).textContent).toBe(
      "Now: Fundamental credit, Downside, Liquidity, Rates, FX & hedging",
    );
    expect(row).not.toHaveTextContent(/more/);
  });

  it("draws the gap when a running run lists no modules", async () => {
    serve({ ...list, runs: [live("a", "Alder Metals", { modules: [] })] });
    render(<ConnectedApp path="/runs" mode="live" />);
    const row = (await screen.findByRole("link", { name: "Alder Metals" })).closest("li");
    expect(within(row as HTMLElement).getByText("No analytical modules listed")).toBeVisible();
    expect(within(row as HTMLElement).queryByRole("progressbar")).toBeNull();
  });

  it("labels an end time that was not recorded, and the one that was", async () => {
    serve({
      ...list,
      ended: [{ ...ended("b", "Birch Retail", "x"), ended_at: "" }, ended("c", "Cedar Co", "y")],
      ended_total: 2,
    });
    render(<ConnectedApp path="/runs" mode="live" />);
    await screen.findByRole("link", { name: "Birch Retail" });
    const birch = screen.getByRole("link", { name: "Birch Retail" }).closest("li") as HTMLElement;
    expect(within(birch).getByText("Ended: not recorded")).toBeVisible();
    const cedar = screen.getByRole("link", { name: "Cedar Co" }).closest("li") as HTMLElement;
    expect(cedar).toHaveTextContent(/Ended 23 Nov 2026, 10:00 UTC/);
  });

  it("makes the activity page's controls 44px tall on a phone", async () => {
    serve(list);
    render(<ConnectedApp path="/runs" mode="live" />);
    const library = await screen.findByRole("link", { name: "Finished runs are in the library" });
    expect(library).toHaveClass("min-h-8", "max-[480px]:min-h-11");
    // The page's own header action is gone; the top bar's Start run is the one primary.
    expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
    expect(screen.getByRole("link", { name: "Start run" })).toHaveAttribute("href", "/start");
  });

  it("puts runs in flight first, the runs that stopped directly under them, and waiting runs after", async () => {
    serve(list);
    render(<ConnectedApp path="/runs" mode="live" />);
    await screen.findByRole("link", { name: "Alder Metals" });
    const [first, second, third] = ["Running", "Ended without a report", "Waiting"].map((name) =>
      screen.getByRole("region", { name }),
    ) as [HTMLElement, HTMLElement, HTMLElement];
    expect(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(second.compareDocumentPosition(third) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("says why a run stopped, in words, on its own row", async () => {
    serve(list);
    render(<ConnectedApp path="/runs" mode="live" />);
    await screen.findByRole("link", { name: "Birch Retail" });
    const stopped = screen.getByRole("region", { name: "Ended without a report" });
    const row = within(stopped).getByRole("link", { name: "Birch Retail" }).closest("li");
    expect(row).toHaveTextContent("Failed");
    expect(row).toHaveTextContent("The checks rejected a draft of the legal module.");
  });

  it("says when a stopped run's record gives no reason, rather than leaving the row blank", async () => {
    serve({ ...list, ended: [ended("b", "Birch Retail", "")] });
    render(<ConnectedApp path="/runs" mode="live" />);
    await screen.findByRole("link", { name: "Birch Retail" });
    const stopped = screen.getByRole("region", { name: "Ended without a report" });
    expect(within(stopped).getByText("The run record gives no reason.")).toBeVisible();
  });

  it("makes a run's link 32px tall, 44px on a phone, and breaks its name only between words", async () => {
    serve(list);
    render(<ConnectedApp path="/runs" mode="live" />);
    const link = await screen.findByRole("link", { name: "Alder Metals" });
    expect(link).toHaveClass("min-h-8", "max-[480px]:min-h-11", "wrap-break-word");
    expect(link).not.toHaveClass("wrap-anywhere");
  });

  it("draws the synthetic chip from the app for a synthetic service, and none for a live one", async () => {
    serve(list);
    const { unmount } = render(<ConnectedApp path="/runs" mode="synthetic" />);
    expect(await screen.findByText("Synthetic test")).toBeVisible();
    unmount();
    render(<ConnectedApp path="/runs" mode="live" />);
    expect(await screen.findByRole("link", { name: "Alder Metals" })).toBeVisible();
    expect(screen.queryByText("Synthetic test")).toBeNull();
  });

  it("draws the loading page in the same layout as the loaded one", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => undefined)),
    );
    const { unmount } = render(<ConnectedApp path="/runs" mode="live" />);
    const loading = await screen.findByRole("status", { name: "Loading run activity" });
    const shapes = [...loading.querySelectorAll("section")].map((tile) => [
      tile.getAttribute("aria-label")?.replace(", loading", ""),
      tile.className,
    ]);
    unmount();
    vi.unstubAllGlobals();
    serve(list);
    render(<ConnectedApp path="/runs" mode="live" />);
    await screen.findByRole("link", { name: "Alder Metals" });
    for (const [label, classes] of shapes)
      expect(screen.getByRole("region", { name: label ?? "" }).className).toBe(classes);
  });

  it("shows one recovery alert and no runs when the service cannot be reached", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
    );
    render(<ConnectedApp path="/runs" mode="live" />);
    const alert = await screen.findByRole("alert");
    const recovery = within(alert);
    expect(recovery.getByText("Run activity could not be read")).toBeVisible();
    expect(
      recovery.getByText(
        "Run status is unknown. This page retries every few seconds. Finished reports are in the library.",
      ),
    ).toBeVisible();
    expect(recovery.getByRole("link", { name: "Open the library" })).toHaveAttribute("href", "/");

    const runs = within(screen.getByRole("region", { name: "Runs" }));
    expect(runs.queryByRole("term")).toBeNull();
    expect(
      runs.queryByRole("region", {
        name: /^(?:Running|Ended without a report|Completed|Waiting|Runs unknown)$/u,
      }),
    ).toBeNull();
    expect(runs.queryByText("No run in progress")).toBeNull();
  });

  it("explains a read-only preview of either run screen as a gap with a way back", () => {
    for (const [path, title] of [
      ["/runs", "Run activity"],
      [`/run/${ID}`, "Run progress"],
    ] as const) {
      render(<ConnectedApp path={path} mode="live" readOnly />);
      expect(screen.getByRole("heading", { level: 1, name: title })).toBeVisible();
      expect(screen.getByText(/not available in a read-only preview/)).toBeVisible();
      expect(screen.getByRole("link", { name: "Back to Library" })).toHaveAttribute("href", "/");
      cleanup();
    }
  });
});

describe("U12-R02 read-only run screens", () => {
  it("U12-R02 gives each read-only run screen its own one-time explanation and one Back to Library", () => {
    const explanations = new Map<string, string>();
    for (const path of ["/start", "/runs", "/run/20261117-000000-01"]) {
      render(<ConnectedApp path={path} mode="synthetic" readOnly />);
      const main = screen.getByRole("main");
      expect(within(main).getAllByRole("link", { name: "Back to Library" })).toHaveLength(1);
      // The disabled action is explained once: "read-only preview" is not said twice.
      expect(within(main).queryAllByText(/read-only preview/i).length).toBeLessThanOrEqual(1);
      explanations.set(
        path,
        [...main.querySelectorAll("p")].map((paragraph) => paragraph.textContent).join("|"),
      );
      cleanup();
    }
    expect(new Set(explanations.values()).size).toBe(3);
  });
});

describe("Run progress: a live run reads as live, and an ended one says where it ended", () => {
  it("pulses the running badge and states when the service last answered, a cue that needs no motion", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    expect(await screen.findByText("Running", { selector: "[role=status] *" })).toBeVisible();
    expect(document.querySelector("[role=status] .status-halo")).not.toBeNull();
    // The service's own observation time, as it sent it: 2026-11-24T21:04:10Z.
    const checked = screen.getByText("21:04:10");
    expect(checked.tagName).toBe("TIME");
    expect(checked.parentElement).toHaveTextContent("Checked 21:04:10 UTC");
  });

  it("states no heartbeat for a run that has ended", async () => {
    serve({ ...run, status: "failed", reason: "x", ended_at: "2026-11-24T21:03:30Z" });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    await screen.findByRole("alert");
    expect(screen.queryByText(/Checked/)).toBeNull();
    expect(document.querySelector(".status-halo")).toBeNull();
  });

  it("says a queued run has not started, not that its start time is missing", async () => {
    serve({
      ...run,
      status: "queued",
      started_at: "",
      events: [],
      modules: run.modules.map(([code]) => [code, "waiting"]),
    });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    expect(await screen.findByText("Not started")).toBeVisible();
    expect(screen.queryByText("No start time recorded")).toBeNull();
    expect(screen.queryByText("Elapsed")).toBeNull();
    // Every module is in one state, so the key would explain nothing the badge does not.
    expect(screen.queryByRole("list", { name: "Pipeline key" })).toBeNull();
  });

  it("keeps the key when the modules are in more than one state", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    expect(await screen.findByRole("list", { name: "Pipeline key" })).toBeVisible();
  });

  it("marks the module the checks stopped a failed run at in the failure tone, apart from a bystander", async () => {
    serve({
      ...run,
      status: "failed",
      stopped_by: "checker",
      stopped_module: "CP-2",
      reason: "The checks rejected a draft.",
      ended_at: "2026-11-24T21:03:30Z",
      modules: [
        ["CP-0", "done"],
        ["CP-2", "stopped"],
        ["CP-2A", "stopped"],
        ["Report", "waiting"],
      ],
      events: [
        { kind: "module_started", at: "2026-11-24T21:03:00Z", module: "CP-2" },
        { kind: "module_started", at: "2026-11-24T21:03:01Z", module: "CP-2A" },
        { kind: "draft_rejected", at: "2026-11-24T21:03:20Z", module: "CP-2" },
        { kind: "stopped", at: "2026-11-24T21:03:30Z" },
      ],
    });
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
    const box = (name: string) =>
      within(pipeline).getByText(name, { selector: "span" }).closest("[data-node]");
    expect(box("Fundamental credit")).toHaveClass("border-error-mark", "bg-error-fill");
    expect(box("Downside")).toHaveClass("border-warning-mark");
    expect(box("Downside")).not.toHaveClass("border-error-mark");
    // The notice names the same module the graph marks.
    expect(screen.getByRole("alert")).toHaveTextContent("Where it stopped: Fundamental credit.");
  });

  it("names the report's own row Report, never as an unnamed module", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
    expect(within(pipeline).getByText("Report", { selector: "span" })).toBeVisible();
    expect(within(pipeline).queryByText("Unnamed module")).toBeNull();
    expect(pipeline).not.toHaveTextContent(/CP-/);
  });

  it("draws only the notice for a run the service does not know: no gaps and no skeleton for nothing", async () => {
    serve({ error: "unknown run" }, 404);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    expect(await screen.findByText("This run was not found")).toBeVisible();
    expect(screen.queryByText("Spend is not known.")).toBeNull();
    expect(screen.queryByText("No activity is known.")).toBeNull();
    expect(screen.queryByRole("status", { name: "Run progress unknown" })).toBeNull();
    expect(document.querySelector(".animate-pulse, [class*='skel']")).toBeNull();
  });

  it("puts the state first in the tab's title", async () => {
    serve(run);
    render(<ConnectedApp path={`/run/${ID}`} mode="live" />);
    await screen.findByRole("list", { name: "Modules in this run" });
    await waitFor(() => {
      expect(document.title).toBe("Running · Northbridge run — Credit OS");
    });
  });
});

describe("Run activity: what is in flight leads the page", () => {
  const base = { updated: "2026-11-24T21:05:00Z", held: "", runs: [], ended: [], ended_total: 0 };
  const waiting = {
    id: "w",
    issuer_name: "Cedar Foods",
    pathway: "credit_snapshot",
    status: "queued",
    reason: "",
    submitted_by: "",
    started_at: "",
    name_differs: false,
    stalled: false,
    files: 1,
    modules: [],
  };

  it("offers the one action that changes an empty page, once, and no row of zeros", async () => {
    serve(base);
    render(<ConnectedApp path="/runs" mode="live" />);
    expect(await screen.findByText("No run in progress")).toBeVisible();
    // In the top bar's own words, and secondary: the top bar holds the one primary action.
    const empty = screen.getByText("No run in progress").closest("div")?.parentElement;
    const start = within(empty ?? document.body).getByRole("link", { name: "Start run" });
    expect(start).toHaveAttribute("href", "/start");
    expect(screen.queryByRole("link", { name: "Start a run" })).toBeNull();
    expect(screen.getByRole("link", { name: "Open the library" })).toHaveAttribute("href", "/");
    expect(screen.queryByText("Ended without a report")).toBeNull();
  });

  it("says why waiting runs wait with them, not as a warning above the runs", async () => {
    serve({ ...base, held: "3 runs are already running", runs: [waiting] });
    render(<ConnectedApp path="/runs" mode="live" />);
    const group = await screen.findByRole("region", { name: "Waiting" });
    expect(within(group).getByText("Held by the service.")).toBeVisible();
    expect(group).toHaveTextContent("3 runs are already running");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says the held reason once: a waiting row drops a reason the list already states, and keeps one that differs", async () => {
    const held = "3 runs are already running";
    serve({
      ...base,
      held,
      runs: [
        { ...waiting, id: "same", issuer_name: "Cedar Foods", reason: held },
        {
          ...waiting,
          id: "other",
          issuer_name: "Dune Energy",
          reason: "Its files are still being read",
        },
      ],
    });
    render(<ConnectedApp path="/runs" mode="live" />);
    const group = await screen.findByRole("region", { name: "Waiting" });
    expect(within(group).getAllByText(held, { exact: false })).toHaveLength(1);
    const row = (name: string) => within(group).getByRole("link", { name }).closest("li");
    expect(row("Cedar Foods")).not.toHaveTextContent(held);
    expect(row("Dune Energy")).toHaveTextContent("Its files are still being read");
  });

  it("keeps the held notice as an alert when no waiting run is listed to carry it", async () => {
    serve({ ...base, held: "The service is paused." });
    render(<ConnectedApp path="/runs" mode="live" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The service is paused.");
  });

  it("states unread run records in one line beside a list, and as an alert when nothing is listed", async () => {
    serve({ ...base, runs: [waiting], unreadable: 2 });
    render(<ConnectedApp path="/runs" mode="live" />);
    const note = await screen.findByText("2 run records could not be read and are not listed.");
    expect(note.closest("[role=status]")).not.toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    cleanup();
    serve({ ...base, unreadable: 1 });
    render(<ConnectedApp path="/runs" mode="live" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "1 run record could not be read and is not listed.",
    );
  });

  it("propagates non-200 status to /connected/reports and rejects unexpected URLs", async () => {
    serve({ error: "unavailable" }, 503);
    const reportsReply = await fetch("/connected/reports");
    expect(reportsReply.status).toBe(503);
    await expect(fetch("/connected/unexpected")).rejects.toThrow(
      "Unexpected fetch URL: /connected/unexpected",
    );
    expect(unexpectedFetchUrls).toEqual(["/connected/unexpected"]);
    unexpectedFetchUrls = [];
  });

  it("surfaces the completed-runs warning when /connected/reports returns non-200", async () => {
    serveRoutes({
      "/connected/activity": { body: base },
      "/connected/reports": { body: { error: "unavailable" }, status: 503 },
    });
    render(<ConnectedApp path="/runs" mode="live" />);
    expect(await screen.findByText("Completed runs could not be loaded")).toBeVisible();
  });
});
