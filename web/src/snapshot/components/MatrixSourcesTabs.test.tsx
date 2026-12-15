import { readFileSync } from "node:fs";
import path from "node:path";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as save from "../engines/saveFinalizedHtml";
import { SnapshotApp } from "../SnapshotApp";
import type { SnapshotPayload } from "../types";
import { makePayload } from "./payload.fixture";

const PRISTINE = "<!doctype html><html></html>";

function draw(hash: string, change?: (payload: SnapshotPayload) => void) {
  window.history.replaceState(null, "", hash);
  const payload = makePayload();
  change?.(payload);
  return render(<SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml={PRISTINE} />);
}

const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const region = (name: string) => screen.getByRole("region", { name });

afterEach(() => {
  vi.restoreAllMocks();
  window.history.replaceState(null, "", window.location.pathname);
});

describe("Valuation and matrix tab", () => {
  it("draws the 5x5 matrix, marks the run's row and previews a cell", () => {
    draw("#valuation");
    const matrix = region("Recommendation matrix");
    expect(within(matrix).getAllByRole("button")).toHaveLength(25);
    expect(within(matrix).getByText("Stressed")).toBeInTheDocument();
    expect(within(matrix).getByText("Fair").closest("tr")).toHaveClass("bg-surface-selected");
    fireEvent.click(
      within(matrix).getByRole("button", { name: "Weak, valuation 5: 5 · Strong UW" }),
    );
    expect(matrix).toHaveTextContent("Preview: Weak with valuation 5 gives 5 · Strong UW");
    click("Reset preview");
    expect(matrix).not.toHaveTextContent("Preview:");
  });

  it("states the methodology rules", () => {
    draw("#valuation");
    const rules = region("Matrix rules");
    expect(rules).toHaveTextContent("12 scored factors");
    expect(rules).toHaveTextContent("Liquidity");
    expect(rules).toHaveTextContent("at least 4");
    expect(rules).toHaveTextContent("100, 40, -40, -100");
    expect(rules).toHaveTextContent("5 names");
  });

  it("draws each portfolio's limits, medians, holds and price floors", () => {
    draw("#valuation", (p) => {
      const [first] = p.recommendations.portfolios;
      if (first === undefined) throw new Error("no portfolio");
      p.recommendations.portfolios = [
        {
          ...first,
          heldToMw: true,
          breachedLimits: ["CCC cap"],
          medians: [
            {
              assetType: "Bond",
              bucket: "B",
              median: "250",
              names: 3,
              measure: "Z",
              underFive: true,
            },
          ],
          ratingLimits: [{ parameter: "CCC", outcomes: [{ bucket: "B", outcome: "Within" }] }],
          priceFloors: [{ parameter: "Loans", floor: "90" }],
        },
      ];
    });
    const limits = region("Portfolio reference limits");
    for (const text of ["Held to 3 · MW", "CCC cap", "< 5 names", "Within", "Loans", "90"]) {
      expect(limits).toHaveTextContent(text);
    }
  });

  it("lists the 17 factors and opens a factor's trace", () => {
    draw("#valuation");
    const rubric = region("Risk rubric factors");
    expect(within(rubric).getAllByRole("row")).toHaveLength(23);
    fireEvent.click(within(rubric).getByRole("button", { name: "Trace Scale factor (gap)" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("Not scored in this run");
  });
});

describe("Sources tab", () => {
  it("draws the run, digests and limitations", () => {
    draw("#sources");
    const run = region("Run and limitations");
    expect(run).toHaveTextContent("20261201-101500-01");
    expect(run).toHaveTextContent("PATH-FULL");
    expect(run).toHaveTextContent("Market data was withheld");
    const digests = region("Recorded files");
    expect(digests).toHaveTextContent("a.md");
    expect(digests).toHaveTextContent("abc");
    expect(digests).toHaveTextContent("report.pdf");
    expect(digests).toHaveTextContent("def");
  });

  it("filters the register by text and by kind", () => {
    draw("#sources");
    const register = region("Provenance register");
    const rows = () => within(register).queryAllByRole("row").length - 1;
    expect(rows()).toBeGreaterThanOrEqual(3);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the register" }), {
      target: { value: "BETA" },
    });
    expect(register).toHaveTextContent("Beta");
    expect(register).not.toHaveTextContent("Alpha text");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the register" }), {
      target: { value: "" },
    });
    click("gap");
    expect(register).toHaveTextContent("Gamma");
    expect(register).not.toHaveTextContent("Alpha text");
    click("All");
    expect(register).toHaveTextContent("Alpha text");
  });

  it("highlights the trace chosen in the drawer until cleared", () => {
    draw("#valuation");
    fireEvent.click(
      screen.getAllByRole("button", { name: /Trace Scale factor/ })[0] as HTMLElement,
    );
    click(/View in Sources/);
    const callout = screen.getByRole("region", { name: "Selected trace" });
    expect(callout).toHaveTextContent("Risk scorecard");
    click("Clear highlight");
    expect(screen.queryByRole("region", { name: "Selected trace" })).toBeNull();
  });
});

describe("Sources tab fixes", () => {
  it("searches the register by block and row, and shows the location", () => {
    draw("#sources");
    const register = region("Provenance register");
    const search = screen.getByRole("searchbox", { name: "Search the register" });
    fireEvent.change(search, { target: { value: "capital structure" } });
    expect(register).toHaveTextContent("Beta");
    expect(register).toHaveTextContent("Capital structure · Net debt · FY25");
    expect(register).not.toHaveTextContent("Alpha text");
    fireEvent.change(search, { target: { value: "company" } });
    expect(register).toHaveTextContent("Alpha text");
    expect(register).not.toHaveTextContent("Beta");
    fireEvent.change(search, { target: { value: "ccc333" } });
    expect(register).toHaveTextContent("Gamma");
  });

  it("offers a basis filter", () => {
    draw("#sources");
    click("basis");
    const register = region("Provenance register");
    expect(register).toHaveTextContent("Delta");
    expect(register).not.toHaveTextContent("Alpha text");
  });

  it("pages past 100 rows and pins the highlighted trace on page 1", () => {
    draw("#valuation", (p) => {
      const filler = Array.from({ length: 120 }, (_, i) => ({
        kind: "copied",
        module: `Filler ${String(i)}`,
        section: "S",
        written: `w${String(i)}`,
      }));
      p.sources.register = [...p.sources.register, ...filler];
    });
    fireEvent.click(
      screen.getAllByRole("button", { name: /Trace Scale factor/ })[0] as HTMLElement,
    );
    click(/View in Sources/);
    const register = region("Provenance register");
    const marked = () =>
      within(register)
        .getAllByRole("row")
        .filter((row) => row.className.includes("bg-surface-selected"));
    expect(within(register).getAllByRole("row").length).toBe(101);
    expect(marked()).toHaveLength(1);
    click(/^Show all \d+ rows$/);
    expect(within(register).getAllByRole("row").length).toBeGreaterThan(120);
    expect(marked()).toHaveLength(1);
  });

  it("marks print-hidden controls", () => {
    draw("#sources");
    expect(
      screen.getByRole("searchbox", { name: "Search the register" }).parentElement,
    ).toHaveClass("snap-no-print");
  });
});

describe("Valuation tab details", () => {
  it("draws assessments and not-read limits, and marks the active valuation column", () => {
    draw("#valuation", (p) => {
      const [first] = p.recommendations.portfolios;
      if (first === undefined) throw new Error("no portfolio");
      p.recommendations.portfolios = [{ ...first, notReadLimits: ["CCC cap"] }];
    });
    const rubric = region("Risk rubric factors");
    for (const text of ["Business risk", "Aggressive", "Liquidity view"]) {
      expect(rubric).toHaveTextContent(text);
    }
    expect(region("Portfolio reference limits")).toHaveTextContent("Limits not read: CCC cap");
    const matrix = region("Recommendation matrix");
    const valuation = Number(makePayload().kpis.valuation.value);
    expect(within(matrix).getByText(`Valuation ${String(valuation)}`)).toHaveClass(
      "bg-surface-subtle",
    );
    const cell = within(matrix)
      .getByRole("button", { name: new RegExp(`^Fair, valuation ${String(valuation)}:`) })
      .closest("td");
    expect(cell).not.toHaveClass("bg-surface-subtle");
  });

  it("lists conflicting figures in the review of conflicting figures", () => {
    draw("#sources", (p) => {
      p.recommendations.d666Review = {
        label: "proposed · to review",
        ran: true,
        contradictions: [{ factor: "Leverage", level: 2, figures: ["6.4x", "4.1x"] }],
      };
    });
    const run = region("Run and limitations");
    expect(run).toHaveTextContent("Leverage");
    expect(run).toHaveTextContent("6.4x");
    expect(run).toHaveTextContent("4.1x");
  });
});

describe("Save HTML, polish and print", () => {
  it("marks unsaved edits and clears the mark after a save", () => {
    const download = vi
      .spyOn(save, "downloadFinalizedHtml")
      .mockImplementation(() => "report.html");
    draw("#snapshot");
    const button = () => screen.getByRole("button", { name: /Save HTML/ });
    expect(button()).not.toHaveTextContent("Unsaved");
    fireEvent.change(screen.getByRole("textbox", { name: "Investment thesis" }), {
      target: { value: "Own it" },
    });
    expect(button()).toHaveTextContent("Unsaved");
    fireEvent.click(button());
    expect(download).toHaveBeenCalledWith(
      PRISTINE,
      expect.objectContaining({ thesis: "Own it" }),
      "northbridge-energy",
      "2026-12-01",
    );
    expect(button()).not.toHaveTextContent("Unsaved");
  });

  it("returns focus to the opener when the drawer closes", () => {
    draw("#snapshot");
    const opener = screen.getByRole("button", { name: "Trace Credit score (source)" });
    opener.focus();
    fireEvent.click(opener);
    click("Close");
    expect(opener).toHaveFocus();
  });

  it("draws the Valuation tile as the score alone, no unproposed label, amber review", () => {
    draw("#snapshot", (p) => {
      const [first, second] = p.recommendations.portfolios;
      if (first === undefined || second === undefined) throw new Error("no portfolio");
      p.recommendations.portfolios = [
        { ...first },
        { ...second, proposedCode: null, proposedName: null },
      ];
      p.recommendations.d666Review = {
        label: "proposed · to review",
        ran: true,
        contradictions: [{ factor: "Leverage", level: 2, figures: ["6.4x", "4.1x"] }],
      };
    });
    expect(screen.getByTestId("kpi-valuation").parentElement).not.toHaveTextContent(
      "Against rating median",
    );
    expect(screen.getByTestId("status-hy")).toHaveTextContent(/^–$/);
    expect(screen.getByTestId("status-clo")).toHaveClass("text-pastel-amber-ink");
  });

  it("keeps the unit beside a bare number", () => {
    draw("#snapshot", (p) => {
      p.kpis = {
        ...p.kpis,
        ltmNetLeverage: { ...p.kpis.ltmNetLeverage, display: "4.6", unit: "x" },
      };
    });
    expect(screen.getByTestId("kpi-ltmNetLeverage").parentElement).toHaveTextContent("4.6x");
  });

  it("hides interactive controls in print without a colour literal", () => {
    const css = readFileSync(path.join(import.meta.dirname, "..", "snapshot.css"), "utf8");
    expect(css).toContain("@media print");
    expect(css).toContain(".snap-no-print");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });

  it("SW-6: disambiguates duplicate contradictions and limitations without React key warnings", () => {
    const err = vi.spyOn(console, "error").mockImplementation(() => undefined);
    draw("#sources", (p) => {
      p.recommendations.d666Review = {
        label: "proposed · to review",
        ran: true,
        contradictions: [
          { factor: "Leverage", level: 2, figures: ["6.4x", "4.1x"] },
          { factor: "Leverage", level: 2, figures: ["5.0x", "3.9x"] },
        ],
      };
      p.sources.limitations = ["Same limitation", "Same limitation"];
    });
    const logged = err.mock.calls.map((c) => String(c[0]));
    err.mockRestore();
    expect(logged.filter((m) => /same key/u.test(m))).toEqual([]);
  });
});
