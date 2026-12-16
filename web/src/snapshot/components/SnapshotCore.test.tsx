import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as save from "../engines/saveFinalizedHtml";
import { SnapshotApp, type SnapshotAppProps } from "../SnapshotApp";
import type { AnalystState, SnapshotPayload } from "../types";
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
        { key: "size", label: "Deal size", value: "500", analystSlot: false },
        { key: "oid", label: "Issue price", value: null, analystSlot: true },
      ],
      traceId: "t.profile",
    };
  };

  it("offers an input for an analyst slot and keeps the entry in Reader mode", () => {
    draw(withDeal);
    const card = region("Transaction summary");
    expect(within(card).getByText("500")).toBeInTheDocument();
    fireEvent.change(within(card).getByLabelText("Issue price"), { target: { value: "99.5" } });
    click("Reader");
    expect(region("Transaction summary")).toHaveTextContent("99.5 · analyst entry");
    expect(region("Transaction summary").querySelector("input")).toBeNull();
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

  it("says so when a saved file has no thesis", () => {
    draw(undefined, { initialAnalyst: saved({ thesis: "" }) });
    expect(screen.getByText("No investment thesis recorded.")).toBeInTheDocument();
  });

  it("prints through the browser", () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    draw();
    click("Print");
    expect(print).toHaveBeenCalledOnce();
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
    for (const text of [
      "Northbridge Energy plc",
      "Holdco 60%",
      "Fund 40%",
      "Adequate",
      "Contracted revenue",
      "High capital spend",
      "Revenue rose in the quarter.",
      "Refinancing",
      "Net leverage",
      "Above 5.5x",
    ]) {
      expect(container.textContent).toContain(text);
    }
    expect(within(region("Issuer profile")).getByRole("textbox", { name: "Fitch" })).toHaveValue(
      "",
    );
    expect(region("Issuer profile")).toHaveTextContent("Sponsors–");
  });

  it("G-M3: makes absent corporate ratings and issuer FIGI editable in Edit mode and shows entered value or dash in Reader mode", () => {
    draw((p) => {
      p.header.ratings.moodys = { value: null, traceId: "t.profile" };
      p.header.ratings.sp = { value: null, traceId: "t.profile" };
    });
    const profile = region("Issuer profile");
    for (const label of ["Moody's", "S&P", "Fitch", "Issuer FIGI"]) {
      expect(within(profile).getByRole("textbox", { name: label })).toBeInTheDocument();
    }
    expect(within(profile).queryByRole("textbox", { name: "Sponsors" })).toBeNull();
    fireEvent.change(within(profile).getByRole("textbox", { name: "Fitch" }), {
      target: { value: "BB-" },
    });
    fireEvent.change(within(profile).getByRole("textbox", { name: "Issuer FIGI" }), {
      target: { value: "   " },
    });
    click("Reader");
    const readerProfile = region("Issuer profile");
    expect(readerProfile.querySelector("input")).toBeNull();
    expect(readerProfile).toHaveTextContent("FitchBB-");
    expect(readerProfile).toHaveTextContent("Issuer FIGI–");
    expect(readerProfile).toHaveTextContent("Moody's–");
    expect(readerProfile).toHaveTextContent("S&P–");
  });

  it("says when there are no catalysts or triggers", () => {
    draw((p) => (p.narrative.catalysts = { events: [], triggers: [] }));
    expect(region("Catalysts and monitoring triggers")).toHaveTextContent("None recorded.");
  });
});
