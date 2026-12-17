import { act } from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as save from "../engines/saveFinalizedHtml";
import { SnapshotApp, type SnapshotAppProps } from "../SnapshotApp";
import type { AnalystState, SnapshotPayload } from "../types";
import { ChartPanel } from "./ChartPrimitives";
import { EditableMultiline } from "./EditableField";
import { makePayload } from "./payload.fixture";

const PRISTINE = "<!doctype html><html></html>";

function draw(change?: (payload: SnapshotPayload) => void, props?: Partial<SnapshotAppProps>) {
  const payload = makePayload();
  change?.(payload);
  return render(
    <SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml={PRISTINE} {...props} />,
  );
}

function must<T>(value: T | undefined): T {
  if (value === undefined) throw new Error("The fixture has no such item");
  return value;
}

const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const region = (name: string) => screen.getByRole("region", { name });
const drawer = () => screen.getByRole("dialog");
const thesisBox = () => screen.getByRole("textbox", { name: "Investment thesis" });

// The link changes the hash, and the panel follows the hashchange event: both arrive later.
async function goTo(name: RegExp, panel: string) {
  fireEvent.click(screen.getByRole("link", { name }));
  await screen.findByRole("region", { name: panel });
}

const saved = (extra: Partial<AnalystState>): AnalystState => ({
  schema: "credit-snapshot-analyst/1",
  initialMode: "reader",
  thesis: "Saved view",
  analystName: "A. Analyst",
  reviewDate: "2026-12-02",
  portfolios: { clo: { view: "Pass", confirmed: true } },
  inputs: {},
  evMultiple: null,
  equityValue: null,
  assumptions: {
    base: { deltas: {}, cashSweep: false },
    downside: { deltas: {}, cashSweep: false },
  },
  manualOverrides: {},
  ...extra,
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", window.location.pathname);
});

describe("brand and provenance", () => {
  it("draws Symbol B in the action colour with no wordmark or logo", () => {
    const { container } = draw();
    const mark = container.querySelector('svg[viewBox="0 0 1521 1515"]');
    expect(mark).toHaveClass("text-action");
    expect(mark?.querySelector("path")).toHaveAttribute("fill", "currentColor");
    expect(container.textContent).not.toMatch(/SSIM|State Street/);
    expect(container.querySelector("img")).toBeNull();
  });

  it("keeps run codes and file names off the Snapshot tab", () => {
    const { container } = draw();
    expect(container.textContent).not.toMatch(/20261201-101500-01|PATH-FULL|report\.pdf|a\.md/);
  });
});

describe("KPI strip", () => {
  const LABELS = [
    "Credit score",
    "Valuation",
    "LTM Adj. EBITDA",
    "LTM Net leverage",
    "LTM Interest cover",
    "Liquidity",
  ];

  it("draws six typographic tiles whose only graphic is the trace icon", () => {
    draw();
    const strip = region("Key figures");
    for (const label of LABELS) expect(within(strip).getByText(label)).toBeInTheDocument();
    expect(strip.querySelectorAll("svg")).toHaveLength(LABELS.length);
    expect(strip.querySelectorAll("button svg")).toHaveLength(LABELS.length);
    expect(strip.textContent).toContain("$412m");
  });

  it("shows the Valuation score alone and a missing figure as a dash", () => {
    draw();
    const strip = region("Key figures");
    expect(strip.textContent).not.toContain("Modest OW");
    expect(within(strip).getByTestId("kpi-valuation")).toHaveTextContent(/^2$/);
    expect(within(strip).getByTestId("kpi-liquidity")).toHaveTextContent(/^–$/);
  });

  it("prefers the live figures a later slice passes in", () => {
    const live = makePayload().kpis;
    draw(undefined, {
      liveKpis: { ...live, ltmNetLeverage: { ...live.ltmNetLeverage, display: "5.10x" } },
    });
    expect(screen.getByTestId("kpi-ltmNetLeverage")).toHaveTextContent("5.10x");
  });
});

describe("transaction summary", () => {
  it.each([
    ["no deal", null],
    ["a deal with no rows", { rows: [], traceId: "t.profile" }],
  ])("is absent for %s", (_, transaction) => {
    const { container } = draw((p) => (p.transaction = transaction));
    expect(container.textContent).not.toContain("Transaction summary");
  });

  const withDeal = (p: SnapshotPayload) => {
    p.transaction = {
      rows: [
        { key: "transaction|0", label: "Deal size", value: "500", analystSlot: false },
        { key: "new-issue|1", label: "Issue price", value: null, analystSlot: true },
      ],
      traceId: "t.profile",
    };
  };

  it("edits every transaction row in Edit mode and renders static text in Reader mode", () => {
    draw(withDeal);
    const card = region("Transaction summary");
    expect(within(card).getByLabelText("Deal size")).toHaveValue("500");
    fireEvent.change(within(card).getByLabelText("Deal size"), { target: { value: "650" } });
    fireEvent.change(within(card).getByLabelText("Issue price"), { target: { value: "99.5" } });
    expect(screen.getByRole("button", { name: "Reset text edits (2)" })).toBeInTheDocument();
    click("Reader");
    const readerCard = region("Transaction summary");
    expect(readerCard).toHaveTextContent("650");
    expect(readerCard).toHaveTextContent("99.5");
    expect(readerCard.textContent).not.toContain("analyst entry");
    expect(readerCard.querySelector("input, button")).toBeNull();
  });

  it("shows an empty analyst slot as a dash in Reader mode", () => {
    draw(withDeal, { initialAnalyst: saved({}) });
    expect(region("Transaction summary")).toHaveTextContent("Issue price–");
  });
});

describe("recommendations", () => {
  it("draws every reference portfolio as proposed", () => {
    draw();
    const strip = region("Portfolio recommendations");
    expect(within(strip).getByText("CLO")).toBeInTheDocument();
    expect(within(strip).getByText("Indexed HY")).toBeInTheDocument();
    expect(within(strip).getAllByText("Proposed")).toHaveLength(2);
    expect(strip.textContent).not.toContain("to review");
  });

  it("labels a contradiction and shows both figures in the trace drawer", () => {
    draw((p) => {
      p.recommendations.d666Review = {
        label: "proposed · to review",
        ran: true,
        contradictions: [{ factor: "Leverage", level: 2, figures: ["6.4x", "4.1x"] }],
      };
      p.sources.traceById = {
        ...p.sources.traceById,
        "t.portfolio": {
          ...must(p.sources.traceById["t.profile"]),
          state: "limitation",
          d666Figures: ["6.4x", "4.1x"],
        },
      };
    });
    expect(screen.getAllByText("Proposed · to review")).toHaveLength(2);
    click("Trace CLO (limitation)");
    expect(drawer()).toHaveTextContent("6.4x");
    expect(drawer()).toHaveTextContent("4.1x");
  });

  it("confirms an analyst view and drops the confirmation when the view changes", () => {
    draw();
    const view = screen.getByLabelText("Analyst view for CLO");
    fireEvent.change(view, { target: { value: "Strong UW" } });
    click("Confirm CLO");
    expect(screen.getByTestId("status-clo")).toHaveTextContent("Confirmed");
    fireEvent.change(view, { target: { value: "MW" } });
    expect(screen.getByTestId("status-clo")).toHaveTextContent("Proposed");
    fireEvent.change(view, { target: { value: "" } });
    click("Confirm CLO");
    click("Confirm CLO");
    expect(screen.getByTestId("status-clo")).toHaveTextContent("Proposed");
  });

  it("states holds, breaches and an unreadable portfolio, and will not confirm nothing", () => {
    draw((p) => {
      const [first, second] = p.recommendations.portfolios.map((item) => ({ ...item }));
      p.recommendations.portfolios = [
        { ...must(first), heldToMw: true, breachedLimits: ["CCC cap"], notReadLimits: ["WARF"] },
        {
          ...must(second),
          state: "unreadable",
          message: "Holdings could not be read",
          weight: null,
          proposedCode: null,
          proposedName: null,
        },
      ];
    });
    const strip = region("Portfolio recommendations");
    expect(strip).toHaveTextContent("Held to 3 · MW");
    expect(strip).toHaveTextContent("Limits breached: CCC cap");
    expect(strip).toHaveTextContent("Limits not read: WARF");
    expect(strip).toHaveTextContent("Holdings could not be read");
    expect(screen.getByRole("button", { name: "Confirm Indexed HY" })).toBeDisabled();
  });

  it("SW-5: marks Confirm buttons with snap-no-print in Edit mode", () => {
    draw();
    expect(screen.getByRole("button", { name: "Confirm CLO" })).toHaveClass("snap-no-print");
    expect(screen.getByRole("button", { name: "Confirm Indexed HY" })).toHaveClass("snap-no-print");
  });
});

describe("risk rubric", () => {
  it("draws all 17 factors, with a dash for an unscored one", () => {
    draw();
    const cells = within(region("Risk rubric")).getAllByRole("button");
    expect(cells).toHaveLength(17);
    expect(cells[0]).toHaveTextContent("Scale1");
    expect(cells[16]).toHaveTextContent("Policy–");
  });

  it("selects a factor, shows its basis and opens its trace", () => {
    draw();
    click("Scale factor: level 1");
    expect(drawer()).toHaveTextContent("Risk scorecard");
    expect(drawer()).toHaveTextContent("Not scored in this run");
    click("Close");
    expect(region("Risk rubric")).toHaveTextContent("Scale rationale");
    expect(screen.getByRole("button", { name: "Scale factor: level 1" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("renders static non-interactive tiles without basis in Reader mode", () => {
    draw();
    click("Scale factor: level 1");
    click("Close");
    click("Reader");
    const rubric = region("Risk rubric");
    expect(within(rubric).queryAllByRole("button")).toHaveLength(0);
    expect(rubric.querySelector("[aria-pressed]")).toBeNull();
    expect(rubric).not.toHaveTextContent("Scale rationale");
    expect(rubric).toHaveTextContent("Scale1");
    expect(within(rubric).getByText("Scale factor: level 1")).toHaveClass("sr-only");
    expect(within(rubric).getByText("Policy factor: not scored")).toHaveClass("sr-only");
    expect(within(rubric).getByText("Scale")).toHaveAttribute("aria-hidden", "true");
  });
});

describe("tabs and modes", () => {
  it("switches tabs through the hash and follows a hash change", async () => {
    draw();
    await goTo(/Model and forecast/, "Model and forecast");
    expect(window.location.hash).toBe("#model");
    expect(region("Model and forecast")).toHaveTextContent("Income statement");
    await goTo(/Valuation and matrix/, "Recommendation matrix");
    expect(region("Matrix rules")).toHaveTextContent("12 scored factors");
    await goTo(/Sources/, "Run and limitations");
    expect(region("Run and limitations")).toHaveTextContent("Market data was withheld");
    window.location.hash = "#snapshot";
    expect(await screen.findByRole("region", { name: "Key figures" })).toBeInTheDocument();
  });

  it("opens on the tab named in the hash and ignores an unknown one", () => {
    window.history.replaceState(null, "", "#valuation");
    draw().unmount();
    window.history.replaceState(null, "", "#nowhere");
    draw();
    expect(region("Key figures")).toBeInTheDocument();
  });

  it("hands each later slice its slot", () => {
    window.history.replaceState(null, "", "#model");
    draw(undefined, {
      renderModelTab: ({ mode }) => <p>model slot {mode}</p>,
      renderVisuals: () => <p>visuals slot</p>,
      editedModelCount: 3,
    });
    expect(screen.getByText("model slot edit")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Model and forecast/ })).toHaveTextContent("3 edited");
  });

  it.each([
    ["#snapshot", "renderVisuals"],
    ["#valuation", "renderValuationTab"],
    ["#sources", "renderSourcesTab"],
  ] as const)("draws the slot for %s", (hash, slot) => {
    window.history.replaceState(null, "", hash);
    draw(undefined, { [slot]: () => <p>filled slot</p> });
    expect(screen.getByText("filled slot")).toBeInTheDocument();
  });

  it("replaces every input with text in Reader mode", () => {
    const { container } = draw();
    fireEvent.change(thesisBox(), { target: { value: "Own it" } });
    fireEvent.change(screen.getByLabelText("Analyst name"), { target: { value: "B. Reader" } });
    fireEvent.change(screen.getByLabelText("Review date"), { target: { value: "2026-12-09" } });
    click("Reader");
    expect(container.querySelector("textarea, select, input")).toBeNull();
    expect(container.textContent).toContain("Own it");
    expect(container.textContent).toContain("B. Reader");
    expect(container.textContent).toContain("2026-12-09");
    click("Edit");
    expect(thesisBox()).toHaveValue("Own it");
  });

  it("opens a saved file in Reader mode with the analyst's entries", () => {
    const { container } = draw(undefined, { initialAnalyst: saved({}) });
    expect(container.querySelector("textarea")).toBeNull();
    expect(screen.getByText("Saved view")).toBeInTheDocument();
    expect(screen.getByTestId("status-clo")).toHaveTextContent("Confirmed");
    expect(region("Portfolio recommendations")).toHaveTextContent("Analyst view: Pass");
  });

  it("omits thesis and expands Catalysts to 12 cols when Reader thesis is blank", () => {
    draw(undefined, { initialAnalyst: saved({ thesis: "   " }) });
    expect(screen.queryByRole("region", { name: "Investment thesis" })).toBeNull();
    expect(screen.queryByText("No investment thesis recorded.")).toBeNull();
    expect(region("Catalysts and monitoring triggers").parentElement).toHaveClass("lg:col-span-12");
  });

  it("prints after settling into Reader mode across two animation frames", () => {
    vi.useFakeTimers();
    let wasReader = false;
    const print = vi.spyOn(window, "print").mockImplementation(() => {
      wasReader =
        screen.queryByRole("list", { name: "Trace key" }) === null &&
        region("Issuer profile").querySelector("input") === null;
    });
    draw();
    click("Print");
    expect(screen.queryByRole("list", { name: "Trace key" })).toBeNull();
    expect(region("Issuer profile").querySelector("input")).toBeNull();
    expect(print).not.toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(100);
    });
    expect(print).toHaveBeenCalledOnce();
    expect(wasReader).toBe(true);
    expect(screen.getByRole("list", { name: "Trace key" })).toBeInTheDocument();
  });
});

describe("trace drawer", () => {
  const open = () => {
    draw();
    click("Trace Credit score (source)");
  };

  it("shows the whole trace entry", () => {
    open();
    for (const text of [
      "Financial foundation",
      "Summary",
      "12",
      "Financial foundation written text",
      "Financial foundation basis line",
      "Net debt",
      "1895",
      "Cash–",
    ]) {
      expect(drawer()).toHaveTextContent(text);
    }
  });

  it("closes on Escape and on the backdrop", () => {
    open();
    fireEvent.keyDown(document, { key: "a" });
    expect(drawer()).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    click("Trace Credit score (source)");
    click("Dismiss trace");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("jumps to the trace on the Sources tab", async () => {
    open();
    click("View in Sources");
    await screen.findByRole("region", { name: "Selected trace" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(window.location.hash).toBe("#sources");
    expect(region("Selected trace")).toHaveTextContent("Financial foundation · Summary · line 12");
  });

  it("says when nothing is recorded for a figure", () => {
    draw((p) => (p.sources.traceById = {}));
    click("Trace Credit score (gap)");
    expect(drawer()).toHaveTextContent("No trace is recorded for this figure.");
  });

  it("SW-6: disambiguates duplicate operand labels without React key warnings", () => {
    const err = vi.spyOn(console, "error").mockImplementation(() => undefined);
    draw((p) => {
      const base = must(p.sources.traceById["t.kpi"]);
      p.sources.traceById = {
        ...p.sources.traceById,
        "t.kpi": {
          ...base,
          operands: [
            { label: "Bond", value: "100" },
            { label: "Bond", value: "200" },
          ],
        },
      };
    });
    click("Trace Credit score (source)");
    const logged = err.mock.calls.map((c) => String(c[0]));
    err.mockRestore();
    expect(logged.filter((m) => /same key/u.test(m))).toEqual([]);
  });
});

describe("Save HTML", () => {
  it("saves the pristine document with the analyst's state", () => {
    const download = vi.spyOn(save, "downloadFinalizedHtml").mockReturnValue("x.html");
    draw();
    fireEvent.change(thesisBox(), { target: { value: "Typed" } });
    click("Confirm CLO");
    click(/^Save HTML/);
    expect(download).toHaveBeenCalledWith(
      PRISTINE,
      expect.objectContaining({
        thesis: "Typed",
        reviewDate: "2026-12-01",
        portfolios: { clo: { view: null, confirmed: true } },
      }),
      "northbridge-energy",
      "2026-12-01",
    );
  });

  it("reports a failed save on the page and in the console", () => {
    vi.spyOn(save, "downloadFinalizedHtml").mockImplementation(() => {
      throw new Error("The document has no #root element");
    });
    const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
    draw();
    click(/^Save HTML/);
    expect(screen.getByRole("alert")).toHaveTextContent("The document has no #root element");
    expect(logged).toHaveBeenCalledWith("Credit Snapshot could not be saved", expect.any(Error));
  });
});

describe("profile and narrative", () => {
  it("draws the profile, credit summary, performance, catalysts and triggers", () => {
    const { container } = draw();
    const box = (n: string) => within(region("Issuer profile")).getByRole("textbox", { name: n });
    expect(box("Company")).toHaveValue("Northbridge Energy plc");
    expect(box("Shareholder 1")).toHaveValue("Holdco 60%");
    expect(box("Shareholder 2")).toHaveValue("Fund 40%");
    expect(box("Management")).toHaveValue("Adequate");
    expect(box("Sponsors")).toHaveValue("");
    expect(box("Fitch")).toHaveValue("");
    const editFields =
      "Strengths 1=Contracted revenue|Weaknesses 1=High capital spend|Weaknesses 2=|" +
      "Recent performance=Revenue rose in the quarter.|Event 1 date=|Event 1=Refinancing|" +
      "Event 1 relevance=Maturity|Trigger 1=Net leverage|Trigger 1 signal=Above 5.5x";
    for (const entry of editFields.split("|")) {
      const [label = "", expected = ""] = entry.split("=");
      expect(screen.getByRole("textbox", { name: label })).toHaveValue(expected);
    }
    expect(screen.getByRole("textbox", { name: "Event 1 date" })).toHaveClass("min-w-0");
    click("Reader");
    const rp = region("Issuer profile");
    expect(rp.querySelector("input")).toBeNull();
    expect(region("Credit summary").querySelector("textarea, button")).toBeNull();
    expect(region("Catalysts and monitoring triggers").querySelector("input, button")).toBeNull();
    const readerTerms =
      "Northbridge Energy plc|Holdco 60%|Fund 40%|Adequate|Sponsors–|Fitch–|" +
      "Contracted revenue|High capital spend|Revenue rose in the quarter.|" +
      "Refinancing|Maturity|Net leverage|Above 5.5x";
    for (const text of readerTerms.split("|")) expect(container.textContent).toContain(text);
  });

  it("ICS-10: edits catalysts, strengths, weaknesses and recent performance cleanly", () => {
    draw();
    const perf = screen.getByRole("textbox", { name: "Recent performance" });
    expect(perf).toHaveClass("overflow-hidden");
    Object.defineProperties(perf, {
      scrollHeight: { value: 64, configurable: true },
      offsetHeight: { value: 66, configurable: true },
      clientHeight: { value: 64, configurable: true },
    });
    const edits =
      "Event 1 date=Q2 2027|Event 1=Bond maturity|Event 1 relevance=|Trigger 1=EBITDA drop|" +
      "Trigger 1 signal=Below $350m|Strengths 1=Long contracts|Weaknesses 2=FX exposure|" +
      "Recent performance=Margins widened.";
    for (const entry of edits.split("|")) {
      const [name = "", value = ""] = entry.split("=");
      fireEvent.change(screen.getByRole("textbox", { name }), { target: { value } });
    }
    expect(perf.style.height).toBe("66px");
    click("Reset Strengths 1 to run value");
    expect(screen.getByRole("textbox", { name: "Strengths 1" })).toHaveValue("Contracted revenue");
    expect(screen.getByRole("button", { name: "Reset text edits (7)" })).toBeInTheDocument();
    click("Reader");
    const cat = region("Catalysts and monitoring triggers");
    const sum = region("Credit summary");
    for (const t of ["Q2 2027", "Bond maturity", "–", "EBITDA drop", "Below $350m"]) {
      expect(cat).toHaveTextContent(t);
    }
    for (const t of ["Contracted revenue", "FX exposure", "Margins widened."]) {
      expect(sum).toHaveTextContent(t);
    }
  });

  it("ICS-10: edits all profile terms and assessments, clears to dash, and resets", () => {
    draw((p) => {
      p.header.ratings.moodys = { value: null, traceId: "t.profile" };
    });
    const profile = region("Issuer profile");
    const box = (name: string) => within(profile).getByRole("textbox", { name });
    const set = (name: string, value: string) => {
      fireEvent.change(box(name), { target: { value } });
    };
    const labels = (
      "Company,Sector,Country,Sponsors,Shareholder 1,Shareholder 2," +
      "Moody's,S&P,Fitch,Issuer FIGI,Management"
    ).split(",");
    for (const label of labels) expect(box(label)).toBeInTheDocument();
    set("Company", "Northbridge Ltd");
    click("Reset Company to run value");
    expect(box("Company")).toHaveValue("Northbridge Energy plc");
    expect(within(profile).queryByRole("button", { name: /Reset Company/ })).toBeNull();
    set("S&P", "");
    set("Fitch", "BB-");
    set("Management", "Strong");
    set("Issuer FIGI", "   ");
    expect(within(profile).queryByRole("button", { name: /Reset Issuer FIGI/ })).toBeNull();
    click("Reader");
    const rp = region("Issuer profile");
    expect(rp.querySelector("input, button")).toBeNull();
    for (const item of "FitchBB-|ManagementStrong|Issuer FIGI–|Moody's–|S&P–".split("|")) {
      expect(rp).toHaveTextContent(item);
    }
  });

  it("says when there are no catalysts or triggers", () => {
    draw((p) => (p.narrative.catalysts = { events: [], triggers: [] }));
    expect(region("Catalysts and monitoring triggers")).toHaveTextContent("None recorded.");
  });
});

function installPrintMedia(initial: boolean) {
  const listeners = new Set<(event: MediaQueryListEvent) => void>();
  let matches = initial;
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: q === "print" && matches,
    media: q,
    addEventListener: (_: string, cb: (e: MediaQueryListEvent) => void) => listeners.add(cb),
    removeEventListener: (_: string, cb: (e: MediaQueryListEvent) => void) => listeners.delete(cb),
  }));
  return (next: boolean) => {
    matches = next;
    for (const cb of listeners) cb({ matches: next } as MediaQueryListEvent);
  };
}

describe("ICS-10 reader, print parity, disclosure and text reset", () => {
  it("omits blank Analyst view and blank sign-off fields in Reader mode", () => {
    draw();
    click("Reader");
    const strip = region("Portfolio recommendations");
    expect(strip).not.toHaveTextContent("Analyst view:");
    expect(within(strip).queryByText("Analyst name")).toBeNull();
    expect(within(strip).getByText("2026-12-01")).toBeInTheDocument();
    click("Edit");
    fireEvent.change(within(strip).getByLabelText("Review date"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Analyst view for CLO"), { target: { value: "Pass" } });
    click("Confirm CLO");
    click("Reader");
    expect(strip).toHaveTextContent("Analyst view: Pass");
    expect(strip.textContent.match(/Analyst view:/g)).toHaveLength(1);
    expect(within(strip).queryByText("Analyst name")).toBeNull();
    expect(within(strip).queryByText("Review date")).toBeNull();
  });

  it("hides Trace key, clears open trace on Reader/print, and forces ChartPanel figure", () => {
    vi.useFakeTimers();
    vi.spyOn(window, "print").mockImplementation(() => undefined);
    const fireMedia = installPrintMedia(false);
    const view = draw(undefined, {
      renderVisuals: () => (
        <ChartPanel title="Chart" traceId="t.profile" figure={<p>Fig</p>} table={<p>Tbl</p>} />
      ),
    });
    const chart = region("Chart");
    fireEvent.click(within(chart).getByRole("button", { name: "Table" }));
    expect(within(chart).getByText("Tbl")).toBeInTheDocument();
    click("Trace Chart (source)");
    fireEvent.click(screen.getByRole("button", { name: "Reader", hidden: true }));
    expect(screen.queryByRole("list", { name: "Trace key" })).toBeNull();
    expect(within(chart).queryByRole("group", { name: "View" })).toBeNull();
    expect(within(chart).getByText("Fig")).toBeInTheDocument();
    click("Edit");
    expect(screen.queryByRole("dialog")).toBeNull();
    for (const [enter, leave] of [
      [
        () => window.dispatchEvent(new Event("beforeprint")),
        () => window.dispatchEvent(new Event("afterprint")),
      ],
      [
        () => {
          fireMedia(true);
        },
        () => {
          fireMedia(false);
        },
      ],
    ] as const) {
      click("Trace Chart (source)");
      act(() => {
        enter();
      });
      expect(screen.queryByRole("list", { name: "Trace key" })).toBeNull();
      expect(within(chart).getByText("Fig")).toBeInTheDocument();
      act(() => {
        leave();
      });
      expect(screen.getByRole("list", { name: "Trace key" })).toBeInTheDocument();
      expect(screen.queryByRole("dialog")).toBeNull();
    }
    click("Trace Chart (source)");
    fireEvent.click(screen.getByRole("button", { name: "Print", hidden: true }));
    act(() => {
      vi.advanceTimersByTime(100);
    });
    expect(screen.queryByRole("dialog")).toBeNull();
    view.unmount();
    fireMedia(true);
    draw();
    expect(screen.queryByRole("list", { name: "Trace key" })).toBeNull();
    expect(region("Issuer profile").querySelector("input")).toBeNull();
  });

  it("scopes text reset to managed keys, preserves unmanaged keys, and shows disclosure", () => {
    vi.useFakeTimers();
    const download = vi.spyOn(save, "downloadFinalizedHtml").mockReturnValue("x.html");
    const base = saved({
      initialMode: "edit",
      thesis: "",
      analystName: "",
      reviewDate: "2026-12-01",
      portfolios: {},
      inputs: { "custom:unmanaged": "Keep unmanaged" },
    });
    const withTlb = (p: SnapshotPayload) => {
      p.capitalStructure.instruments = [
        JSON.parse(
          '{"id":"tlb","name":"Term Loan B","currency":"USD","couponMargin":"S+450",' +
            '"spreadBps":null,"maturity":"2030","outstanding":"500","structuringMultiple":null,' +
            '"multiple":null,"figi":null,"facilityRatings":null,"bid":null,"ask":null,' +
            '"proposedCode":null,"proposedName":null,"status":"Existing",' +
            '"evShareComparable":false,"traceId":"t.profile"}',
        ) as SnapshotPayload["capitalStructure"]["instruments"][number],
      ];
    };
    draw(withTlb, { initialAnalyst: base });
    expect(screen.queryByRole("button", { name: /Reset text edits/ })).toBeNull();
    const box = (n: string) => within(region("Issuer profile")).getByRole("textbox", { name: n });
    const bid = () => screen.getByLabelText("Bid Term Loan B");
    fireEvent.change(bid(), { target: { value: "99.5" } });
    fireEvent.change(box("Company"), { target: { value: "Edited Co" } });
    fireEvent.change(thesisBox(), { target: { value: "Keep thesis" } });
    click("Confirm CLO");
    const resetBtn = screen.getByRole("button", { name: "Reset text edits (2)" });
    expect(resetBtn).toHaveClass("snap-no-print");
    fireEvent.click(resetBtn);
    expect(screen.getByRole("button", { name: "Confirm reset?" })).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    click("Reset text edits (2)");
    click("Confirm reset?");
    expect(screen.queryByRole("button", { name: /Reset text edits/ })).toBeNull();
    expect(box("Company")).toHaveValue("Northbridge Energy plc");
    expect(bid()).toHaveValue("");
    expect(thesisBox()).toHaveValue("Keep thesis");
    expect(screen.getByTestId("status-clo")).toHaveTextContent("Confirmed");
    click(/^Save HTML/);
    expect(download).toHaveBeenCalledWith(
      PRISTINE,
      expect.objectContaining({ inputs: { "custom:unmanaged": "Keep unmanaged" } }),
      "northbridge-energy",
      "2026-12-01",
    );
    click("Reader");
    const disclosure = screen.getByTestId("reader-edits-disclosure");
    expect(disclosure).toHaveTextContent(
      "Contains analyst edits layered over the immutable run baseline.",
    );
    expect(disclosure).toHaveClass("text-xs", "text-pastel-amber-ink");
  });

  it("gates Reader disclosure on effective edits only", () => {
    const clean = saved({ thesis: "", analystName: "", reviewDate: "2026-12-01", portfolios: {} });
    for (const [patch, expected] of [
      [{ inputs: {} }, false],
      [{ inputs: { "custom:unmanaged": "" } }, false],
      [{ inputs: { "custom:unmanaged": "Custom" } }, true],
      [{ inputs: { "rubric:basis:Scale": "" } }, true],
      [{ inputs: { "rubric:basis:Scale": "Custom" } }, true],
      [{ inputs: { "bid:tlb": "" } }, true],
      [{ inputs: { "bid:tlb": "99.5" } }, true],
      [{ analystName: "A. Analyst" }, true],
      [{ reviewDate: "2026-12-09" }, true],
      [{ portfolios: { clo: { confirmed: true } as AnalystState["portfolios"][string] } }, true],
    ] as const) {
      const view = draw(undefined, { initialAnalyst: { ...clean, ...patch } });
      expect(screen.queryByTestId("reader-edits-disclosure") !== null).toBe(expected);
      view.unmount();
    }
  });
});

describe("F1-S5 print lifecycle, textarea height and empty summary lists", () => {
  const readerOnly = () => {
    expect(region("Issuer profile").querySelectorAll("input")).toHaveLength(0);
    expect(region("Credit summary").querySelectorAll("textarea")).toHaveLength(0);
    expect(screen.queryAllByRole("button", { name: /^Trace / })).toHaveLength(0);
  };

  it("SW-ICS10-02: stays in Reader on afterprint while print media still matches", () => {
    const fireMedia = installPrintMedia(false);
    draw();
    act(() => {
      fireMedia(true);
    });
    readerOnly();
    act(() => {
      window.dispatchEvent(new Event("afterprint"));
    });
    readerOnly();
  });

  it("SW-ICS10-02: the browser's print lifecycle cancels a queued Print frame", () => {
    const frames = new Map<number, FrameRequestCallback>();
    let last = 0;
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      last += 1;
      frames.set(last, cb);
      return last;
    });
    vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    const flush = () => {
      for (const [id, cb] of [...frames]) {
        frames.delete(id);
        cb(0);
      }
    };
    // No charts, so every queued frame is one of Print's two.
    draw(undefined, { renderVisuals: () => <p>Visuals</p> });
    frames.clear();
    click("Print");
    act(flush);
    expect(frames.size).toBe(1);
    expect(print).not.toHaveBeenCalled();
    act(() => {
      window.dispatchEvent(new Event("beforeprint"));
      window.dispatchEvent(new Event("afterprint"));
    });
    act(flush);
    expect(print).not.toHaveBeenCalled();
  });

  it("SW-ICS10-04: re-reads the textarea height on resize and disconnects on unmount", () => {
    let onResize: (() => void) | undefined;
    const stop = vi.fn();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(cb: () => void) {
          onResize = cb;
        }
        observe = vi.fn();
        disconnect = stop;
      },
    );
    let scroll = 64;
    vi.spyOn(Element.prototype, "scrollHeight", "get").mockImplementation(() => scroll);
    vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(64);
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(66);
    const view = render(
      <EditableMultiline
        label="Note"
        mode="edit"
        field={{ value: "Text", effective: "Text", overridden: false }}
        onChange={vi.fn()}
        onReset={vi.fn()}
      />,
    );
    const box = screen.getByRole("textbox", { name: "Note" });
    expect(box.style.height).toBe("66px");
    scroll = 112;
    act(() => {
      onResize?.();
    });
    expect(box.style.height).toBe("114px");
    view.unmount();
    expect(stop).toHaveBeenCalledOnce();
  });

  it("P3: draws a dash under an empty Strengths or Weaknesses list in Reader", () => {
    draw((p) => {
      p.narrative.creditSummary.strengths = [];
      p.narrative.creditSummary.weaknesses = [];
    });
    expect(region("Credit summary")).toHaveTextContent(/^Credit summaryStrengthsWeaknesses/);
    click("Reader");
    expect(region("Credit summary")).toHaveTextContent(
      /^Credit summaryStrengths–Weaknesses–Recent performance/,
    );
  });
});
