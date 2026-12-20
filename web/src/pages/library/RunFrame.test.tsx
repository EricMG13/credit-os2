import { readFileSync } from "node:fs";
import path from "node:path";
import { useContext, useEffect } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { LibraryData } from "@/data";
import { SourceContext } from "../source";
import { RunContext } from "./parts/RunContext";
import { RunFrame } from "./parts/RunFrame";
import { TRACE_HOST, TraceControl } from "./parts/TraceControl";

type Json = Record<string, unknown>;
type Run = Json & {
  head: Json;
  modules: unknown;
  overview: unknown;
  changes: unknown;
  traces: Record<string, Json & { derivation: Json }>;
};
type Slice = { home: Json; issuers: (Json & { runs: Run[] })[] };

const fixture = JSON.parse(
  readFileSync(
    path.resolve(import.meta.dirname, "..", "..", "..", "fixtures", "library.json"),
    "utf8",
  ),
) as { issuers: LibraryData["issuers"]; slice: Slice };

const fresh = (): Slice => structuredClone(fixture.slice);
const HALDEN = "halden-aerostructures";

function renderFrame(
  opts: { issuer?: string; run?: string; tab?: "overview" | "modules"; library?: unknown } = {},
) {
  const data: LibraryData = {
    schema: "credit-os-data/1",
    issuers: fixture.issuers,
    library: opts.library ?? fixture.slice,
  };
  return render(
    <SourceContext.Provider value={data}>
      <RunFrame
        issuer={opts.issuer ?? HALDEN}
        run={opts.run ?? "2026-09-30"}
        tab={opts.tab ?? "overview"}
      >
        <p>Page body</p>
        <div data-testid="figure" className={TRACE_HOST}>
          <TraceControl trace="net-leverage" label="Show sources for this figure" />
        </div>
        <div data-testid="plain">
          <TraceControl trace={null} label="Show sources for this figure" />
        </div>
      </RunFrame>
    </SourceContext.Provider>,
  );
}

const control = () => screen.getByRole("button", { name: "Show sources for this figure" });
const openDrawer = () => fireEvent.click(control());

describe("RunFrame header", () => {
  it("draws the Library link, the h1 name, the three badges and both actions as in the mock", () => {
    renderFrame();
    expect(screen.getByRole("link", { name: "Library" })).toHaveAttribute("href", "#/library/home");
    expect(screen.getByRole("heading", { level: 1, name: "Halden Aerostructures" })).toBeVisible();
    expect(screen.getByText("As of 30 Sep 2026")).toBeVisible();
    expect(screen.getByText("Full review")).toBeVisible();
    expect(screen.getByText("Finished")).toBeVisible();
    expect(screen.getByRole("link", { name: "Report history" })).toHaveAttribute(
      "href",
      "#/library/halden-aerostructures/history",
    );
    expect(screen.getByRole("link", { name: "New run" })).toHaveAttribute("href", "#/run/start");
    expect(screen.getByText("Page body")).toBeVisible();
  });
});

describe("RunFrame tabs", () => {
  const tabs = () => within(screen.getByRole("navigation", { name: "Run pages" }));

  it("draws five real links, the current page marked, with the delivered module count", () => {
    const slice = fresh();
    (slice.issuers[0]?.runs[0] as Run).head["forecastHref"] =
      "#/model/halden-aerostructures/2026-09-30/forecast";
    renderFrame({ library: slice });
    const hrefs = tabs()
      .getAllByRole("link")
      .map((a) => [a.textContent, a.getAttribute("href"), a.getAttribute("aria-current")]);
    expect(hrefs).toEqual([
      ["Overview", "#/library/halden-aerostructures/2026-09-30/overview", "page"],
      ["Changes", "#/library/halden-aerostructures/2026-09-30/changes", null],
      ["Modules13", "#/library/halden-aerostructures/2026-09-30/modules/business-profile", null],
      ["Forecast", "#/model/halden-aerostructures/2026-09-30/forecast", null],
      ["Evidence", "#/library/halden-aerostructures/2026-09-30/evidence/summary", null],
    ]);
  });

  it("marks Modules current on a module page", () => {
    renderFrame({ tab: "modules" });
    expect(tabs().getByRole("link", { name: /^Modules/ })).toHaveAttribute("aria-current", "page");
    expect(tabs().getByRole("link", { name: "Overview" })).not.toHaveAttribute("aria-current");
  });

  it("links the full run's Forecast tab to its model page when the slice has the address", () => {
    const slice = fresh();
    (slice.issuers[0]?.runs[0] as Run).head["forecastHref"] =
      "#/model/halden-aerostructures/2026-09-30/forecast";
    renderFrame({ library: slice });
    expect(tabs().getByRole("link", { name: "Forecast" })).toHaveAttribute(
      "href",
      "#/model/halden-aerostructures/2026-09-30/forecast",
    );
    expect(tabs().getByRole("link", { name: "Forecast" })).not.toHaveAttribute("aria-current");
    expect(screen.queryByText("No forecast for this run")).toBeNull();
  });

  it("draws Forecast as disabled text with its hint when the slice has no address", () => {
    const slice = fresh();
    (slice.issuers[0]?.runs[0] as Run).head["forecastHref"] = null;
    renderFrame({ library: slice });
    expect(tabs().queryByRole("link", { name: "Forecast" })).toBeNull();
    expect(tabs().getByText("Forecast")).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText("No forecast for this run")).toBeInTheDocument();
  });

  it("draws Modules as disabled text when the run has no first module", () => {
    const slice = fresh();
    const run = slice.issuers[0]?.runs[0] as Run;
    run.head["firstModule"] = null;
    (run.head["tabs"] as Json)["modulesCount"] = "0";
    run.modules = [];
    const evidence = run["evidence"] as {
      moduleFilter: unknown[];
      sources: { files: { readers: unknown }[] };
      trace: { rows: { id: string; module: string; moduleId: string | null }[] };
      gaps: { groups: unknown[] };
      jump: unknown[];
      record: { timings: Json };
      tabs: Json;
    };
    evidence.moduleFilter = [];
    evidence.gaps.groups = [];
    evidence.jump = [];
    evidence.record.timings["rows"] = [];
    evidence.record.timings["emptyText"] = "No module ran, so no module has a time.";
    evidence.tabs["gaps"] = "0";
    (run.overview as { limitations: { gapsLink: Json } }).limitations.gapsLink["label"] =
      "See the 0 gaps in Evidence";
    for (const row of evidence.trace.rows)
      Object.assign(row, { module: "Overview", moduleId: null });
    // a G- row is a gap of the run, and this run holds none: those rows take a T- id instead
    const rename = (id: string) => (id.startsWith("G-") ? `T-9${id.slice(2)}` : id);
    for (const row of evidence.trace.rows) row.id = rename(row.id);
    for (const trace of Object.values(run.traces)) {
      trace["evidenceItem"] = rename(String(trace["evidenceItem"]));
    }
    for (const file of evidence.sources.files) file.readers = { shown: [], more: null };
    run.overview = {
      ...(run.overview as Json),
      modules: {
        summary: "0 of 13 delivered",
        items: [{ title: "Nothing", lead: "No module ran.", state: "Not run", module: null }],
      },
    };
    run["changes"] = {
      kind: "none",
      title: "No earlier run to compare",
      text: "This run has none.",
    };
    renderFrame({ library: slice });
    expect(tabs().queryByRole("link", { name: /^Modules/ })).toBeNull();
    expect(tabs().getByText("Modules")).toHaveAttribute("aria-disabled", "true");
  });
});

describe("Show sources", () => {
  it("is an off switch named Show sources; the frame says so for the controls' stylesheet", () => {
    const { container } = renderFrame();
    const toggle = screen.getByRole("switch", { name: "Show sources" });
    expect(toggle).not.toBeChecked();
    expect(container.querySelector("[data-sources]")).toHaveAttribute("data-sources", "off");
    expect(control().className).not.toContain("opacity-0");
  });

  it("turns every control on at once and off again", () => {
    const { container } = renderFrame();
    fireEvent.click(screen.getByRole("switch", { name: "Show sources" }));
    expect(screen.getByRole("switch", { name: "Show sources" })).toBeChecked();
    expect(container.querySelector("[data-sources]")).toHaveAttribute("data-sources", "on");
    fireEvent.click(screen.getByRole("switch", { name: "Show sources" }));
    expect(container.querySelector("[data-sources]")).toHaveAttribute("data-sources", "off");
  });

  it("boxes a control on hover, keyboard focus and Show sources, by class", () => {
    renderFrame();
    expect(screen.getByTestId("figure")).toHaveClass("group/trace", "relative");
    expect(control().className).toMatch(/group-hover\/trace:border-border-control/);
    expect(control().className).toMatch(/focus-visible:border-border-control/);
    expect(control().className).toMatch(/in-data-\[sources=on\]:border-border-control/);
  });

  it("draws the missing-trace marker for a null trace and throws for a key the run does not hold", () => {
    renderFrame();
    expect(
      within(screen.getByTestId("plain")).getByRole("button", {
        name: "Show sources for this figure: no source recorded",
      }),
    ).toHaveAttribute("aria-disabled", "true");
    const slice = fresh();
    const runs = slice.issuers[0]?.runs as Run[];
    // The capped run's overview and changes point at no trace, so the slice stays valid without any.
    (runs[0] as Run)["overview"] = runs[2]?.["overview"];
    (runs[0] as Run)["changes"] = runs[2]?.["changes"];
    (runs[0] as Run)["modules"] = runs[2]?.["modules"];
    (runs[0] as Run)["evidence"] = runs[2]?.["evidence"];
    (runs[0] as Run).traces = {};
    expect(() => renderFrame({ library: slice })).toThrow(RangeError);
  });
});

describe("Trace drawer, keyboard", () => {
  it("draws the design focus ring on a branch's summary row", () => {
    renderFrame();
    openDrawer();
    const summary = screen.getAllByText(/^Result/)[0]?.closest("summary");
    expect(summary).toHaveClass(
      "focus-visible:ring-2",
      "focus-visible:ring-brand",
      "rounded-ds-xs",
    );
  });
});

function RunContextObserver({ onValue }: { onValue: (value: unknown) => void }) {
  const value = useContext(RunContext);
  useEffect(() => {
    onValue(value);
  }, [value, onValue]);
  return null;
}

describe("Trace drawer", () => {
  it("keeps the RunContext value stable when opening and closing the drawer", async () => {
    const observed: unknown[] = [];
    const onValue = (value: unknown) => {
      observed.push(value);
    };
    const data: LibraryData = {
      schema: "credit-os-data/1",
      issuers: fixture.issuers,
      library: fixture.slice,
    };
    render(
      <SourceContext.Provider value={data}>
        <RunFrame issuer={HALDEN} run="2026-09-30" tab="overview">
          <RunContextObserver onValue={onValue} />
          <div className={TRACE_HOST}>
            <TraceControl trace="net-leverage" label="Show sources for this figure" />
          </div>
        </RunFrame>
      </SourceContext.Provider>,
    );
    expect(observed).toHaveLength(1);
    const initial = observed[0];
    expect(initial).not.toBeNull();
    openDrawer();
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: "Sources for net leverage" })).toBeVisible();
    });
    expect(observed).toHaveLength(1);
    expect(observed[0]).toBe(initial);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(observed).toHaveLength(1);
    expect(observed[0]).toBe(initial);
  });

  it("is closed at rest and holds no audit text in the page", () => {
    const { container } = renderFrame();
    expect(screen.queryByRole("dialog")).toBeNull();
    for (const audit of [
      "T-0014",
      "C-0412",
      "C-0398",
      "annual-report-2026.pdf",
      "lender-presentation",
    ]) {
      expect(container.innerHTML).not.toContain(audit);
    }
    expect(within(screen.getByRole("navigation")).queryByText(/T-00/)).toBeNull();
  });

  it("opens on the control with the statement and the whole derivation, ids included", () => {
    renderFrame();
    openDrawer();
    const drawer = screen.getByRole("dialog", { name: "Sources for net leverage" });
    expect(within(drawer).getByRole("heading", { name: "Net leverage 4.6x" })).toBeVisible();
    expect(
      within(drawer).getByText(
        "Net debt of USD 2,236m against company-adjusted EBITDA of USD 486m for the year to 30 September 2026.",
      ),
    ).toBeVisible();
    for (const text of [
      "Result",
      "Net leverage 4.6x",
      "T-0014 · C-0412",
      "Formula",
      "Net debt ÷ EBITDA",
      "2,236 ÷ 486",
      "Input",
      "Net debt 2,236",
      "C-0398 · gross debt − cash",
      "Gross debt 2,398",
      "annual-report-2026.pdf · p. 112",
      "Cash 162",
      "annual-report-2026.pdf · p. 84",
      "EBITDA 486",
      "company-adjusted",
      "lender-presentation-nov-2026.pdf · p. 9",
    ]) {
      expect(within(drawer).getAllByText(text).length).toBeGreaterThan(0);
    }
  });

  it("draws the subtitle, the source excerpt and the qualification as in the mock", () => {
    renderFrame();
    openDrawer();
    const drawer = within(screen.getByRole("dialog"));
    expect(drawer.getByText("Capital structure · figure · as of 30 Sep 2026")).toBeVisible();
    expect(drawer.getByText("Source excerpt")).toBeVisible();
    expect(
      drawer.getByText(
        "“Adjusted EBITDA for the twelve months ended 30 September 2026 was USD 486 million (2025: USD 441 million).”",
      ),
    ).toBeVisible();
    expect(drawer.getAllByText("lender-presentation-nov-2026.pdf · p. 9").length).toBe(2);
    // §1.3 keeps the written qualification under Limitations.
    const limitations = within(drawer.getByRole("region", { name: "Limitations" }));
    expect(
      limitations.getByText(
        "EBITDA is on the company-adjusted basis. The reported figure is not established for this run.",
      ),
    ).toBeVisible();
  });

  it("draws neither block when the trace has no excerpt and no qualification", () => {
    const slice = fresh();
    const trace = (slice.issuers[0]?.runs[0] as Run).traces["net-leverage"] as Json;
    trace["excerpt"] = null;
    trace["qualification"] = null;
    renderFrame({ library: slice });
    openDrawer();
    expect(screen.queryByText("Source excerpt")).toBeNull();
    expect(screen.queryByRole("region", { name: "Limitations" })).toBeNull();
  });

  it("collapses and expands a branch with a click on its summary", () => {
    renderFrame();
    openDrawer();
    const drawer = screen.getByRole("dialog");
    const formula = within(drawer).getByText("Formula").closest("details");
    expect(formula?.open).toBe(true);
    fireEvent.click(formula?.querySelector("summary") as Element);
    expect(formula?.open).toBe(false);
    fireEvent.click(formula?.querySelector("summary") as Element);
    expect(formula?.open).toBe(true);
    expect(within(drawer).getAllByText("Source").length).toBe(3);
  });

  it.each([
    [
      "the header Close",
      () => fireEvent.click(screen.getAllByRole("button", { name: "Close" })[0] as HTMLElement),
    ],
    ["Escape", () => fireEvent.keyDown(document.activeElement as Element, { key: "Escape" })],
  ])("closes on %s and returns focus to the control", async (_, close) => {
    renderFrame();
    control().focus();
    openDrawer();
    await waitFor(() => {
      expect(screen.getByRole("dialog").contains(document.activeElement)).toBe(true);
    });
    // One close control: the footer holds the one forward action, Open in Evidence.
    expect(screen.getAllByRole("button", { name: "Close" })).toHaveLength(1);
    close();
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    await waitFor(() => {
      expect(control()).toHaveFocus();
    });
  });

  it("offers Open in Evidence, which goes to the figure's own item on the run's Evidence Trace page and closes the drawer", async () => {
    renderFrame();
    openDrawer();
    const link = screen.getByRole("link", { name: "Open in Evidence" });
    expect(link).toHaveAttribute(
      "href",
      "#/library/halden-aerostructures/2026-09-30/evidence/trace/T-0014",
    );
    fireEvent.click(link);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("draws n.a. for a tree value that is not recorded", () => {
    const slice = fresh();
    const tree = (slice.issuers[0]?.runs[0] as Run).traces["net-leverage"]?.derivation as Json & {
      children: Json[];
    };
    (tree.children[0] as Json)["value"] = null;
    renderFrame({ library: slice });
    openDrawer();
    expect(within(screen.getByRole("dialog")).getByText("n.a.")).toBeInTheDocument();
  });
});

describe("Trace drawer across runs", () => {
  const data: LibraryData = {
    schema: "credit-os-data/1",
    issuers: fixture.issuers,
    library: fixture.slice,
  };
  const frame = (run: string) => (
    <SourceContext.Provider value={data}>
      <RunFrame issuer={HALDEN} run={run} tab="overview">
        <div className={TRACE_HOST}>
          <TraceControl
            trace={run === "2026-09-30" ? "net-leverage" : null}
            label="Show sources for this figure"
          />
        </div>
      </RunFrame>
    </SourceContext.Provider>
  );

  it("is closed when the reader returns to a run after another one, not reopened (sweep review L1)", () => {
    const view = render(frame("2026-09-30"));
    openDrawer();
    expect(screen.getByRole("dialog", { name: "Sources for net leverage" })).toBeVisible();
    view.rerender(frame("2025-09-30"));
    expect(screen.queryByRole("dialog")).toBeNull();
    view.rerender(frame("2026-09-30"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("RunFrame details", () => {
  it("draws the tabs with the mock's 6px side padding", () => {
    renderFrame();
    expect(screen.getByRole("link", { name: "Overview" })).toHaveClass("px-1.5", "pb-2.5");
  });

  it("keeps Show sources on across frames for the session", () => {
    const first = renderFrame();
    fireEvent.click(screen.getByRole("switch", { name: "Show sources" }));
    first.unmount();
    renderFrame({ tab: "modules" });
    expect(screen.getByRole("switch", { name: "Show sources" })).toBeChecked();
    fireEvent.click(screen.getByRole("switch", { name: "Show sources" }));
    expect(screen.getByRole("switch", { name: "Show sources" })).not.toBeChecked();
  });

  it("lays the loading skeleton out as x.css: 24px stack, three separate 12px cards 16px apart, bordered items", () => {
    const { container } = renderFrame({ run: "2026-06-30" });
    const busy = container.querySelector("[aria-busy='true']");
    expect(busy).toHaveClass("gap-6");
    const row = busy?.querySelector(".grid") as HTMLElement;
    expect(row).toHaveClass("gap-4");
    for (const joined of ["overflow-hidden", "rounded-xl", "border"]) {
      expect(row).not.toHaveClass(joined);
    }
    expect(row.children).toHaveLength(3);
    for (const card of row.children) {
      expect(card).toHaveClass("rounded-xl", "border", "border-border-subtle", "bg-surface-card");
      expect(card.className).not.toMatch(/border-(t|l|hairline)/);
    }
    expect(busy?.querySelectorAll(".border.p-4")).toHaveLength(2);
  });
});

describe("RunFrame states", () => {
  it("draws the busy skeleton and no page body for a loading run, header and tabs kept", () => {
    const { container } = renderFrame({ run: "2026-06-30" });
    expect(container.querySelector("[aria-busy='true']")).not.toBeNull();
    expect(screen.queryByText("Page body")).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "Halden Aerostructures" })).toBeVisible();
    expect(screen.getByRole("navigation", { name: "Run pages" })).toBeVisible();
  });

  it.each([
    ["issuer", { issuer: "nobody" }, "No such issuer"],
    ["run", { run: "1999-01-01" }, "No such run"],
  ])("says which %s is missing, with a way back to the library", (_, opts, title) => {
    renderFrame(opts);
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
    expect(screen.getByRole("heading", { level: 2, name: title })).toBeVisible();
    expect(screen.getByRole("link", { name: "Back to the library" })).toHaveAttribute(
      "href",
      "#/library/home",
    );
    expect(screen.queryByText("Page body")).toBeNull();
    expect(document.body.textContent).not.toMatch(/Page not found|could not be read/);
  });

  it("says the library data is malformed instead of drawing a partial frame", () => {
    const slice = fresh();
    delete (slice.issuers[0] as Json)["runs"];
    renderFrame({ library: slice });
    expect(screen.getByText(/issuers\[0\]\.runs/)).toBeVisible();
    expect(screen.queryByText("Page body")).toBeNull();
  });
});
