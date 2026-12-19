import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "./LibraryIndex";
import { RunActivity } from "./RunActivity";
import { RunProgress } from "./RunProgress";

const entry = {
  id: "north-2026",
  issuer: "raw-north-key",
  name: "Northbridge",
  date: "2026-03-31",
  sector: "Industrials",
  title: "Full credit assessment",
  period: "FY2025",
  metrics: {},
};
const library = {
  catalogue: { real: [entry] },
  workspace: {
    runs: { north: { folder: entry.id, issuerKey: entry.issuer, pathway: "credit_snapshot" } },
  },
};
const running = {
  id: "north-run",
  issuer_name: "Northbridge",
  pathway: "credit_snapshot",
  status: "running",
  reason: "",
  submitted_by: "",
  started_at: "2026-11-17T07:00:00Z",
  name_differs: false,
  stalled: false,
  files: 2,
  modules: [["CP-1", "running"]],
};
const queued = { ...running, id: "south-run", issuer_name: "Southbridge", status: "queued" };
const run = {
  ...running,
  status: "failed",
  as_of: "2026-03-31",
  observed_at: "2026-11-17T07:02:00Z",
  ended_at: "2026-11-17T07:01:00Z",
  events: [],
  cap: "25",
  spent: "0",
  modules: [
    ["CP-1", "done"],
    ["Report", "stopped"],
  ],
};

function reply(data: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(Response.json(data))),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

/** Opens the select menu named `label` and chooses `option` (a React Aria select, not a native one). */
async function choose(label: string, option: string) {
  fireEvent.click(screen.getByRole("button", { name: new RegExp(label) }));
  fireEvent.click(await screen.findByRole("option", { name: option }));
}

describe("Library batch findings", () => {
  it("C1-008 shows delivery state and sector group instead of the raw issuer ID", async () => {
    reply(library);
    render(<ReportLibrary />);
    fireEvent.click(await screen.findByRole("button", { name: "Status & schedule" }));
    const row = within(screen.getByRole("row", { name: /Northbridge/ }));
    expect(row.getByText("Unverified")).toBeVisible();
    // G-19: the sector header is the RV book's, not the run's; this reply carries no RV book.
    expect(screen.getByRole("button", { name: "Sector not known (1)" })).toBeVisible();
    expect(document.body).not.toHaveTextContent("raw-north-key");
  });

  it("C1-019 restores every filter from its copied address after returning", async () => {
    // G-19: Sector L1 is the RV book's, so the reply carries one placing Northbridge in Industrials.
    reply({
      ...library,
      rv: { desk: "configured", issuers: { "raw-north-key": { sectorL1: "Industrials" } } },
    });
    render(<ReportLibrary />);
    fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "North" } });
    await choose("Sector L1", "Industrials");
    await choose("Pathway", "Full credit assessment");
    const query = new URLSearchParams(window.location.search);
    expect([query.get("q"), query.get("sector"), query.get("pathway")]).toEqual([
      "North",
      "Industrials",
      "Full credit assessment",
    ]); // G-18
    cleanup();
    render(<ReportLibrary />);
    expect(await screen.findByRole("searchbox")).toHaveValue("North");
    // G-18: the State entry was removed; Sector and Pathway still restore from the address
    expect(screen.getByRole("button", { name: /Sector L1/ })).toHaveTextContent("Industrials");
    expect(screen.getByRole("button", { name: /Pathway/ })).toHaveTextContent(
      "Full credit assessment",
    );
  });

  it("C1-022 draws the filters as labelled select menus under one filter bar", async () => {
    // G-19: five select menus (Sector L1, Sector L2, Pathway, Rating, Period); the RV book supplies the first two.
    reply({
      ...library,
      rv: {
        desk: "configured",
        issuers: { "raw-north-key": { sectorL1: "Industrials", sectorL2: "Machinery" } },
      },
    });
    render(<ReportLibrary />);
    await screen.findByRole("searchbox", { name: "Search the library" });
    for (const name of ["Sector L1", "Sector L2", "Pathway", "Period"])
      expect(screen.getByRole("button", { name: new RegExp(name) })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /Pathway/ }));
    expect((await screen.findAllByRole("option")).length).toBeGreaterThan(1);
  });

  it("C1-023 and C1-014 use the long case date and identify the Library browser tab", async () => {
    reply(library);
    render(<ReportLibrary />);
    // G-19: the as-of date is written in the opened row's run list, in the long form.
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Northbridge" }));
    expect(await screen.findByText(/31 March 2026/)).toBeVisible();
    expect(document.title).toBe("Library — Credit OS");
  });

  it("C1-032 draws static loading blocks in place of report cards", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => undefined)),
    );
    render(<ReportLibrary />);
    const loading = screen.getByRole("status", { name: "Loading reports" });
    expect(loading.querySelectorAll(".bg-surface-subtle").length).toBeGreaterThan(1);
    expect(loading.className).not.toMatch(/animate|pulse|shimmer/);
  });
});

describe("Run activity batch findings", () => {
  it("C1-018 draws the module a run is on, in words, beside a visible state word", async () => {
    reply({ updated: "2026-11-17T08:00:00Z", held: "", runs: [running], ended: [] });
    render(<RunActivity />);
    const item = (await screen.findByText("Now: Financial foundation")).closest("li");
    expect(item).not.toBeNull();
    expect(within(item as HTMLElement).getByText("Running")).not.toHaveClass("sr-only");
  });

  it("J1-008 names what the ended count covers and always points to published reports", async () => {
    reply({
      updated: "2026-11-17T08:00:00Z",
      held: "",
      runs: [running],
      ended: [],
      ended_total: 4,
    });
    render(<RunActivity />);
    expect(await screen.findByText("Ended without a report", { selector: "dt" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Finished runs are in the library" })).toHaveAttribute(
      "href",
      "/",
    );
    expect(document.title).toBe("Run activity — Credit OS");
  });

  it("J2-015 explains a queued row's wait when no specific reason was supplied", async () => {
    reply({ updated: "2026-11-17T08:00:00Z", held: "", runs: [queued], ended: [] });
    render(<RunActivity />);
    expect(await screen.findByText("Waiting for an available run slot.")).toBeVisible();
  });
});

describe("Run progress batch findings", () => {
  it("J2-009 says Use this run's inputs opens a new draft", async () => {
    reply(run);
    render(<RunProgress id={run.id} mode="synthetic" />);
    expect(await screen.findByRole("link", { name: "Use this run's inputs" })).toHaveAttribute(
      "href",
      "/start?from=north-run",
    );
    expect(
      screen.getByText("Review the inputs in a new draft before starting a fresh run."),
    ).toBeVisible();
  });

  it("S6-037 names the delivery step alongside analytical modules and formats the case date", async () => {
    reply(run);
    render(<RunProgress id={run.id} mode="synthetic" />);
    const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
    // The delivery step is its own last stage, named beside the analytical stages.
    expect(
      within(pipeline)
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent)
        .at(-1),
    ).toBe("Report delivery1");
    expect(within(pipeline).getByText("Report", { selector: "span" })).toBeVisible();
    expect(screen.getByText("31 Mar 2026")).toBeVisible();
    await waitFor(() => {
      expect(document.title).toBe("Failed · Northbridge run — Credit OS");
    });
  });

  it("J2-015 explains a queued run's wait without inventing a count or queue position", async () => {
    reply({ ...run, status: "queued", reason: "", ended_at: undefined });
    render(<RunProgress id={run.id} mode="synthetic" />);
    expect(await screen.findByText("Waiting for an available run slot.")).toBeVisible();
  });
});

// G-19: an opened row lists its runs; the card's credit view, its finding and its source control are gone.
describe("C1-008 the opened row", () => {
  it("lists the run with its Changes and Deliverables links and reads no report", async () => {
    const fetch = vi.fn((path: string) =>
      Promise.resolve(Response.json(path === "/connected/context" ? {} : library)),
    );
    vi.stubGlobal("fetch", fetch);
    render(<ReportLibrary />);
    fireEvent.click(await screen.findByRole("button", { name: "Show runs of Northbridge" }));
    expect(screen.getByRole("link", { name: "Changes" })).toHaveAttribute(
      "href",
      "/report/north-2026#changes",
    );
    expect(screen.getByRole("link", { name: "Deliverables" })).toHaveAttribute(
      "href",
      "/report/north-2026#deliverables",
    );
    expect(screen.queryByText(/verified finding/)).toBeNull();
    // The capability (`/connected/context`) is read once at most: the iq api module caches it
    // for the whole file, so it is 0 when an earlier test here already read it.
    expect(
      fetch.mock.calls.filter(([url]) => url === "/connected/context").length,
    ).toBeLessThanOrEqual(1);
    expect(fetch.mock.calls.filter(([url]) => url !== "/connected/context")).toHaveLength(1);
  });
});

describe("C1-028 published blocked modules", () => {
  it("keeps delivery and progress counts while naming a declared blocked output Not assessable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) =>
        Promise.resolve(
          Response.json(
            path.startsWith("/connected/report/")
              ? { id: run.id, not_assessable: ["CP-1"] }
              : {
                  ...run,
                  status: "finished",
                  modules: [
                    ["CP-1", "done"],
                    ["Report", "done"],
                  ],
                },
          ),
        ),
      ),
    );
    render(<RunProgress id={run.id} mode="synthetic" />);
    const pipeline = await screen.findByRole("list", { name: "Modules in this run" });
    const state = within(pipeline).getByText("Not assessable");
    expect(state.closest("li")).toHaveTextContent("Financial foundation");
    expect(screen.getByRole("progressbar", { name: "Modules finished" })).toBeVisible();
    expect(screen.getByRole("progressbar", { name: "Modules finished" })).toHaveAttribute(
      "aria-valuetext",
      "1 of 1 modules",
    );
    expect(screen.getByText("Report", { selector: "span" }).closest("li")).toHaveTextContent(
      "Finished",
    );
  });

  it("keeps an older report with no assessment metadata readable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) =>
        Promise.resolve(
          Response.json(
            path.startsWith("/connected/report/")
              ? { id: run.id }
              : {
                  ...run,
                  status: "finished",
                  modules: [
                    ["CP-1", "done"],
                    ["Report", "done"],
                  ],
                },
          ),
        ),
      ),
    );
    render(<RunProgress id={run.id} mode="synthetic" />);
    await screen.findByRole("link", { name: "Open report" });
    expect(screen.queryByText("Not assessable")).toBeNull();
    expect(
      screen.getByText("Financial foundation", { selector: "span" }).closest("li"),
    ).toHaveTextContent("Finished");
  });
});
