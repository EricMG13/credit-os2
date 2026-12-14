import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useFigureTrace } from "@/pages/connected/libraryRows/figureTrace";
import {
  evidenceHref,
  evidenceToken,
  type CatalogueRun,
  type OutputEntry,
  type Snapshot,
} from "@/pages/connected/publishedReport";
import type { Trace } from "../slice";
import { TraceCitations } from "./TraceCitations";
import { TraceDrawer } from "./TraceDrawer";
import {
  basisDocumentsDerivation,
  localTrace,
  TraceClaim,
  TraceSourcePassage,
  traceState,
  withoutBasis,
  type SourcedTrace,
  type TraceCitation,
} from "./TraceParts";

afterEach(cleanup);

function renderDrawer(
  trace: SourcedTrace,
  {
    cleanSheet = false,
    evidenceHref = "#evidence/run~sha-12",
    citations,
  }: {
    cleanSheet?: boolean;
    evidenceHref?: string;
    citations?: readonly TraceCitation[];
  } = {},
) {
  const onClose = vi.fn();
  render(
    <TraceCitations.Provider value={citations ? () => [...citations] : null}>
      <TraceDrawer
        trace={trace}
        evidenceHref={evidenceHref}
        isOpen
        cleanSheet={cleanSheet}
        onClose={onClose}
      />
    </TraceCitations.Provider>,
  );
  return { onClose, dialog: within(screen.getByRole("dialog")) };
}

describe("W-08 TraceDrawer recorded field deduplication", () => {
  it("removes duplicate identical (label, value) pairs and Unit/Reporting unit aliases with identical values while preserving order", () => {
    const trace = localTrace("Gross leverage", {
      recorded: [
        { label: "Period", value: "LTM Q3 2026" },
        { label: "Written figure", value: "3.31" },
        { label: "Reporting unit", value: "x" },
        { label: "Period", value: "LTM Q3 2026" },
        { label: "Value", value: "3.31" },
        { label: "Unit", value: "x" },
        { label: "Field", value: "gross leverage" },
        { label: "Field", value: "gross leverage" },
      ],
    });
    render(<TraceClaim trace={trace} />);
    const dl = screen.getByRole("region", { name: "Findings" }).querySelector("dl");
    expect(dl).not.toBeNull();
    const terms = [...(dl?.querySelectorAll("dt") ?? [])].map((dt) => dt.textContent);
    const defs = [...(dl?.querySelectorAll("dd") ?? [])].map((dd) => dd.textContent);
    expect(terms).toEqual(["Period", "Written figure", "Reporting unit", "Field"]);
    expect(defs).toEqual(["LTM Q3 2026", "3.31", "x", "gross leverage"]);
  });

  it("keeps genuinely distinct values when Unit and Reporting unit or exact labels differ in value", () => {
    const trace = localTrace("Mixed units", {
      recorded: [
        { label: "Reporting unit", value: "USD millions" },
        { label: "Unit", value: "%" },
        { label: "Written figure", value: "4.880" },
        { label: "Value", value: "4.88" },
      ],
    });
    render(<TraceClaim trace={trace} />);
    const dl = screen.getByRole("region", { name: "Findings" }).querySelector("dl");
    const terms = [...(dl?.querySelectorAll("dt") ?? [])].map((dt) => dt.textContent);
    const defs = [...(dl?.querySelectorAll("dd") ?? [])].map((dd) => dd.textContent);
    expect(terms).toEqual(["Reporting unit", "Unit", "Written figure", "Value"]);
    expect(defs).toEqual(["USD millions", "%", "4.880", "4.88"]);
  });
});

describe("W-08 TraceDrawer derived/calculated figures without direct passage citations", () => {
  const derivedTrace = (over: Partial<SourcedTrace> = {}): SourcedTrace => ({
    title: "Sources for Gross leverage",
    heading: "Gross leverage",
    subtitle: "Financial foundation · Source table row 25",
    statement: "",
    derivation: {
      label: "Evidence retained with this item",
      value: "",
      note: null,
      children: [
        { label: "Basis", value: "Calculation K67; reported EBITDA.", note: null, children: [] },
        {
          label: "Gross leverage",
          value: "3.31",
          note: "K67 · Operation: 3999 / 1208 · Source: T4.4, T4.6",
          children: [
            { label: "Total debt", value: "3999", note: "T4.6 row D1", children: [] },
            { label: "EBITDA", value: "1208", note: "T4.4 row I9", children: [] },
          ],
        },
      ],
    },
    excerpt: null,
    qualification: null,
    evidenceItem: "case/CP-1.md~sha-25",
    citations: [],
    notes: {
      basis: ["Calculation K67; reported EBITDA."],
      recorded: [
        { label: "Period", value: "LTM Q3 2026" },
        { label: "Written figure", value: "3.31" },
        { label: "Reporting unit", value: "x" },
      ],
    },
    ...over,
  });

  it.each([false, true])(
    "renders informative derived-figure note with Evidence link instead of missing-passage gap (cleanSheet=%s)",
    (cleanSheet) => {
      const { dialog, onClose } = renderDrawer(derivedTrace(), {
        cleanSheet,
        evidenceHref: "/report/alsn#evidence/alsn%2FCP-1.md~sha-25",
      });
      expect(dialog.queryByText("No source passage was recorded for this item.")).toBeNull();
      expect(
        dialog.getByText(
          /Derived figure — inspect the calculation inputs above or open the upstream source table in Evidence\./,
        ),
      ).toBeVisible();
      const upstreamLink = dialog.getByRole("link", { name: /upstream/i });
      expect(upstreamLink).toHaveAttribute("href", "/report/alsn#evidence/alsn%2FCP-1.md~sha-25");
      expect(dialog.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
        "href",
        "/report/alsn#evidence/alsn%2FCP-1.md~sha-25",
      );
      expect(screen.getByRole("dialog").querySelector(".gap-hatch")).toBeNull();
      fireEvent.click(upstreamLink);
      expect(onClose).toHaveBeenCalledTimes(1);
    },
  );

  it("renders informative derived-figure note when Basis documents a calculation formula and evidenceHref is present", () => {
    const formulaOnlyTrace: Trace = {
      title: "Sources for Net leverage",
      heading: "Net leverage",
      subtitle: "Financial foundation · Source table row 26",
      statement: "",
      derivation: {
        label: "Evidence retained with this item",
        value: "",
        note: null,
        children: [
          {
            label: "Basis",
            value: "Calculated from T4.4 EBITDA and T4.6 net debt",
            note: null,
            children: [],
          },
        ],
      },
      excerpt: null,
      qualification: null,
      evidenceItem: "case/CP-1.md~sha-26",
    };
    const { dialog } = renderDrawer(formulaOnlyTrace, {
      cleanSheet: true,
      evidenceHref: "#evidence/alsn~sha-26",
      citations: [],
    });
    expect(dialog.queryByText("No source passage was recorded for this item.")).toBeNull();
    expect(
      dialog.queryByText("Direct table value — no separate formula steps recorded."),
    ).toBeNull();
    expect(
      dialog.getByText(
        /Derived figure — inspect the calculation inputs above or open the upstream source table in Evidence\./,
      ),
    ).toBeVisible();
    expect(dialog.getByRole("link", { name: /upstream/i })).toHaveAttribute(
      "href",
      "#evidence/alsn~sha-26",
    );
  });

  it("keeps 'No source passage was recorded for this item.' when derivation has only bare Table source / Handoff line pointers and plain filing basis", () => {
    const barePointerTrace: SourcedTrace = {
      title: "Sources for Debt",
      heading: "Debt",
      subtitle: "Financial foundation · Handoff line 12",
      statement: "Total debt was 3999.",
      derivation: {
        label: "Evidence retained with this item",
        value: "",
        note: null,
        children: [
          { label: "Basis", value: "FY2024 reported, USD m", note: null, children: [] },
          {
            label: "Table source",
            value: "",
            note: null,
            children: [
              {
                label: "no page",
                value: "",
                note: "the row cites no page or register",
                children: [],
              },
            ],
          },
          { label: "Handoff line 12", value: "", note: null, children: [] },
        ],
      },
      excerpt: null,
      qualification: null,
      evidenceItem: "case/CP-1.md~sha-12",
      citations: [],
    };
    renderDrawer(barePointerTrace, { cleanSheet: false, evidenceHref: "#e" });
    expect(screen.getByText("No source passage was recorded for this item.")).toBeVisible();
  });

  it("does not drop 'No source passage was recorded' in TraceSourcePassage when only non-calculation basis exists without evidenceHref", () => {
    render(
      <TraceSourcePassage
        trace={derivedTrace({
          derivation: {
            label: "Evidence retained with this item",
            value: "",
            note: null,
            children: [
              { label: "Basis", value: "FY2024 reported, USD m", note: null, children: [] },
            ],
          },
          notes: { basis: ["FY2024 reported, USD m"] },
        })}
      />,
    );
    expect(screen.getByText("No source passage was recorded for this item.")).toBeVisible();
  });

  it("preserves accurate traceState classification on derived figures", () => {
    expect(traceState(derivedTrace())).toEqual({ state: "note", count: 1 });
    expect(traceState(derivedTrace({ notes: { gaps: ["Denominator not split"] } }))).toEqual({
      state: "gap",
      count: 1,
    });
    expect(traceState(derivedTrace({ notes: { limitations: ["Unaudited Q3 basis"] } }))).toEqual({
      state: "limitation",
      count: 1,
    });
    expect(
      traceState(
        derivedTrace({
          derivation: { label: "Evidence", value: "", note: null, children: [] },
          notes: { references: ["10-K p. 71"] },
        }),
      ),
    ).toEqual({ state: "source", count: 1 });
  });

  it.each([
    ["Calculation K67; reported EBITDA.", true],
    ["Calculation K68; adjusted EBITDA.", true],
    ["Calculated from T4.4 EBITDA and T4.6 net debt", true],
    ["Calculated 93 long-term principal plus 487 short-term maturities", true],
    ["Net debt / EBITDA", true],
    ["Total debt minus cash", true],
    ["Revenue − COGS", true],
    ["3,999 / 1,208", true],
    ["Closing EBITDA (F1)", true],
    ["Interim basis not disclosed; Calculation K68", true],
    ["FY2024 reported, USD m", false],
    ["Original filing page 2 (Q1)", false],
    ["FY2024 - reported", false],
    ["Reported; not calculated from interim statements", false],
    ["No formula disclosed", false],
    ["No separate formula or calculation recorded", false],
    ["Not derived from audited statements", false],
    ["FY2023 / 2024 annual report", false],
    ["2023 / 2024 annual report", false],
    ["Term Loan B + Revolver", false],
  ])("classifies basisDocumentsDerivation(%j) as %s", (basis, expected) => {
    expect(basisDocumentsDerivation(localTrace("Metric", { basis: [basis] }))).toBe(expected);
  });

  it("PROBE_1_ADDBACK_DETAILS: keeps 'No source passage was recorded for this item.' on non-derived traces with flat detail nodes", () => {
    const traceAddBack: SourcedTrace = {
      title: "Sources for Restructuring add-back",
      heading: "Restructuring add-back",
      subtitle: "Earnings quality · Source table row 15",
      statement: "",
      derivation: {
        label: "Evidence retained with this item",
        value: "",
        note: null,
        children: [
          {
            label: "Achievability assessment",
            value: "Challenged; unresolved 15",
            note: null,
            children: [],
          },
          { label: "Basis", value: "Annual report p. 51", note: null, children: [] },
        ],
      },
      excerpt: null,
      qualification: null,
      evidenceItem: "case/CP-3B.md~sha-15",
      citations: [],
    };
    const { dialog } = renderDrawer(traceAddBack, {
      cleanSheet: true,
      evidenceHref: "/report/alsn#evidence/alsn%2FCP-3B.md~sha-15",
    });
    expect(dialog.getByText("No source passage was recorded for this item.")).toBeVisible();
    expect(dialog.queryByText(/Derived figure — inspect the calculation inputs above/)).toBeNull();
  });

  it("PROBE_2_JOINED_BASKET: recursively strips nested Basis / MISSING_BASIS / no-page nodes and preserves missing-passage gap", () => {
    const traceJoinedBasket: SourcedTrace = {
      title: "Sources for General debt basket",
      heading: "General debt basket",
      subtitle: "Legal & covenants · Source table row 22",
      statement: "",
      derivation: {
        label: "Evidence retained with this item",
        value: "",
        note: null,
        children: [
          { label: "Basis", value: "Credit agreement §7.02", note: null, children: [] },
          {
            label: "Capacity and usage, capacity register",
            value: "",
            note: null,
            children: [
              { label: "Basis", value: "Credit agreement summary", note: null, children: [] },
              {
                label: "Basis was not recorded for this item",
                value: null,
                note: null,
                children: [],
              },
              {
                label: "no page",
                value: "",
                note: "the row cites no page or register",
                children: [],
              },
            ],
          },
        ],
      },
      excerpt: null,
      qualification: null,
      evidenceItem: "case/CP-4.md~sha-22",
      citations: [],
    };
    expect(withoutBasis(traceJoinedBasket.derivation).children).toEqual([]);
    const { dialog } = renderDrawer(traceJoinedBasket, {
      cleanSheet: true,
      evidenceHref: "/report/alsn#evidence/alsn%2FCP-4.md~sha-22",
    });
    expect(dialog.getByText("No source passage was recorded for this item.")).toBeVisible();
    expect(dialog.queryByText(/Derived figure — inspect the calculation inputs above/)).toBeNull();
  });

  it("still detects genuine calculation trees with nested operand children even when note is null", () => {
    const operandTreeTrace = derivedTrace({
      derivation: {
        label: "Evidence retained with this item",
        value: "",
        note: null,
        children: [
          {
            label: "Net leverage",
            value: "2.48x",
            note: null,
            children: [
              { label: "Net debt", value: "3000", note: null, children: [] },
              { label: "EBITDA", value: "1208", note: null, children: [] },
            ],
          },
        ],
      },
      notes: undefined,
    });
    const { dialog } = renderDrawer(operandTreeTrace, {
      cleanSheet: true,
      evidenceHref: "/report/alsn#evidence/alsn%2FCP-1.md~sha-25",
    });
    expect(dialog.queryByText("No source passage was recorded for this item.")).toBeNull();
    expect(
      dialog.getByText(
        /Derived figure — inspect the calculation inputs above or open the upstream source table in Evidence\./,
      ),
    ).toBeVisible();
  });

  it("PROBE_3_QUALIFIED_DERIVED_BASIS: classifies qualified calculation basis routed into notes.limitations as derived", () => {
    const qualifiedDerived: SourcedTrace = {
      title: "Sources for Adjusted leverage",
      heading: "Adjusted leverage",
      subtitle: "Financial foundation · Source table row 28",
      statement: "",
      derivation: {
        label: "Evidence retained with this item",
        value: "",
        note: null,
        children: [
          { label: "Basis", value: "Calculation K68; adjusted EBITDA.", note: null, children: [] },
        ],
      },
      excerpt: null,
      qualification: null,
      evidenceItem: "case/CP-1.md~sha-28",
      citations: [],
      notes: {
        basis: [],
        limitations: ["Calculation K68; adjusted EBITDA."],
        basisSeparated: true,
      },
    };
    expect(basisDocumentsDerivation(qualifiedDerived)).toBe(true);
    const { dialog } = renderDrawer(qualifiedDerived, {
      cleanSheet: true,
      evidenceHref: "/report/alsn#evidence/alsn%2FCP-1.md~sha-28",
    });
    expect(dialog.queryByText("No source passage was recorded for this item.")).toBeNull();
    expect(
      dialog.queryByText("Direct table value — no separate formula steps recorded."),
    ).toBeNull();
    expect(
      dialog.getByText(
        /Derived figure — inspect the calculation inputs above or open the upstream source table in Evidence\./,
      ),
    ).toBeVisible();

    cleanup();
    const withoutNotes: SourcedTrace = { ...qualifiedDerived, notes: undefined };
    const cleanOnly = renderDrawer(withoutNotes, {
      cleanSheet: true,
      evidenceHref: "/report/alsn#evidence/alsn%2FCP-1.md~sha-28",
    });
    expect(
      cleanOnly.dialog.queryByText("Direct table value — no separate formula steps recorded."),
    ).toBeNull();
    expect(
      cleanOnly.dialog.getByText(
        "Derived figure — formula steps follow the calculation basis recorded above.",
      ),
    ).toBeVisible();
  });
});

describe("useFigureTrace exit focus timing", () => {
  function figureFixture(folder: string, shaChar: string) {
    const sha = shaChar.repeat(64);
    const entry: OutputEntry = {
      selected: true,
      output: {
        id: `${folder}/CP-1.md`,
        module: "CP-1",
        label: "Foundation",
        href: "CP-1.md",
        sha256: sha,
      },
      sections: [
        {
          heading: "Findings",
          level: 2,
          line: 1,
          blocks: [{ type: "text", line: 4, end: 4, text: "Net leverage is 3.25x." }],
        },
      ],
    };
    const catalogue: CatalogueRun = {
      id: folder,
      name: "Acme",
      issuer: "Acme",
      title: "Full credit assessment",
      date: "2025-03-31",
      period: "FY24",
      metrics: { net_leverage: { value: "3.25", unit: "x", period: "FY24" } },
    };
    const snapshot: Snapshot = {
      catalogue: { real: [catalogue] },
      workspace: {
        runs: {
          acme: {
            folder,
            issuer: "Acme",
            title: "Full credit assessment",
            period: "FY24",
            asOf: null,
            pathway: null,
            modules: { "CP-1": { outputs: [entry.output.id], default: entry.output.id } },
            evidence: {
              sources: [],
              unused: [],
              unrecorded: [],
              noSourcesModules: [],
              handoffs: [],
              zip: null,
              downloads: [],
              record: { hashes: [], instructions: [], calls: [], cap: null },
            },
          },
        },
        outputs: { [entry.output.id]: entry.output },
        handoffs: { [sha]: entry.sections },
        models: [],
      },
      chips: {},
    };
    return { catalogue, snapshot, href: evidenceHref(folder, evidenceToken(entry, 4)) };
  }

  function holdExit(dialog: HTMLElement) {
    const modal = dialog.parentElement;
    const overlay = modal?.parentElement;
    if (!modal || !overlay) throw new Error("Expected modal and overlay");
    let finish!: () => void;
    const promise = new Promise<void>((resolve) => {
      finish = resolve;
    });
    for (const el of [modal, overlay]) {
      Object.defineProperty(el, "getAnimations", {
        value: () => [{ playState: "running", finished: promise }],
      });
    }
    return () =>
      act(async () => {
        finish();
        await promise;
      });
  }

  it("waits until TraceDrawer onDismissed after exit instead of focusing trigger at exit start", async () => {
    const { catalogue, snapshot, href } = figureFixture("run-fig", "b");
    const load = vi.fn(() => Promise.resolve(snapshot));
    function RowFigure() {
      const { notes, request, triggerRef } = useFigureTrace(catalogue, load);
      return (
        <>
          <button
            type="button"
            ref={triggerRef}
            onClick={() => {
              void request("net_leverage", "Net leverage", { href });
            }}
          >
            Figure source
          </button>
          {notes}
        </>
      );
    }
    render(<RowFigure />);
    const trigger = screen.getByRole("button", { name: "Figure source" });
    const focusSpy = vi.spyOn(trigger, "focus");
    act(() => {
      trigger.focus();
    });
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "Sources for Findings" });
    const release = holdExit(dialog);
    focusSpy.mockClear();
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    // Flush effects at exit start: trigger must NOT regain focus while the drawer is still sliding out.
    await act(async () => {
      await Promise.resolve();
    });
    expect(dialog).toBeInTheDocument();
    expect(focusSpy).not.toHaveBeenCalled();

    await release();
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("cancels pending onDismissed focusRaf when request() starts a new trace lookup", async () => {
    const { catalogue, snapshot, href } = figureFixture("run-fig-cancel", "c");
    let resolvePending!: (value: Snapshot) => void;
    const load = vi
      .fn<() => Promise<Snapshot>>()
      .mockResolvedValueOnce(snapshot)
      .mockImplementationOnce(
        () =>
          new Promise<Snapshot>((resolve) => {
            resolvePending = resolve;
          }),
      );
    function RowFigure() {
      const { notes, request, triggerRef } = useFigureTrace(catalogue, load);
      return (
        <>
          <button
            type="button"
            ref={triggerRef}
            onClick={() => {
              void request("net_leverage", "Net leverage", { href });
            }}
          >
            Figure A
          </button>
          <button
            type="button"
            onClick={() => {
              void request("ebitda", "EBITDA");
            }}
          >
            Figure B
          </button>
          {notes}
        </>
      );
    }
    render(<RowFigure />);
    const triggerA = screen.getByRole("button", { name: "Figure A" });
    const triggerB = screen.getByRole("button", { name: "Figure B" });
    const focusSpyA = vi.spyOn(triggerA, "focus");
    fireEvent.click(triggerA);
    const dialog = await screen.findByRole("dialog", { name: "Sources for Findings" });
    const release = holdExit(dialog);
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await release();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(document.body);
    focusSpyA.mockClear();
    fireEvent.click(triggerB);
    expect(screen.getByRole("status")).toHaveTextContent("Loading sources for EBITDA…");
    await act(
      () =>
        new Promise<void>((resolve) => {
          requestAnimationFrame(() => {
            requestAnimationFrame(() => {
              resolve();
            });
          });
        }),
    );
    expect(focusSpyA).not.toHaveBeenCalled();
    await act(async () => {
      resolvePending(snapshot);
      await Promise.resolve();
    });
  });
});
