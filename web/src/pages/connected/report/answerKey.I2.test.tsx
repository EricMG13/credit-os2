// Controller answer key re-keyed under docs/rulings/2026-12-08-shaped-credit-narrative.md (amends
// D-34 & G-4): both lead-less paragraphs and Lead-line paragraphs draw their body visibly open
// without a zero-line "Read more" collapse or <details> summary; long supporting bodies clamp at 3
// lines with an inline More/Less toggle (aria-expanded). The implementer does not edit this file.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunContext } from "../../library/parts/RunContext";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { FindingParagraph } from "../ReportContent";
import type { ReportView } from "../reportView";
import { fixtureEntry } from "./leads/markdown.fixture";
import { Modules } from "./Modules";

afterEach(cleanup);

const block = (text: string) => ({ type: "text" as const, line: 12, end: 13, text });

const draw = (text: string) =>
  render(
    <RunContext.Provider value={{ traces: {}, open: vi.fn() }}>
      <FindingParagraph block={block(text)} trace={null} href="#evidence" disclosure="Liquidity" />
    </RunContext.Provider>,
  );

describe("C-S2-I2 a lead-less paragraph in a module section", () => {
  it("is drawn in full without a click", () => {
    draw("Cash covers two years of maturities.");
    expect(screen.getByText("Cash covers two years of maturities.")).toBeVisible();
  });

  it("sits behind no control named by its section heading", () => {
    const { container } = draw("Cash covers two years of maturities.");
    expect(container.querySelector("details")).toBeNull();
    expect(screen.queryByText("Liquidity")).toBeNull();
    expect(screen.queryByRole("button", { name: /Liquidity/ })).toBeNull();
  });

  it("has no Read more", () => {
    draw("Cash covers two years of maturities.");
    expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  });
});

describe("C-S2-I2 a paragraph with a Lead line (2026-12-08 ruling: open shaped narrative)", () => {
  const led = "Lead: Liquidity holds\nCash covers two years of maturities.";

  it("shows both its lead and short supporting body openly with no Read more collapse", () => {
    draw(led);
    expect(screen.getByText("Liquidity holds")).toBeVisible();
    expect(screen.getByText("Cash covers two years of maturities.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  });

  it("applies the 3-line visual clamp toggle (More/Less) when the supporting body is long", () => {
    const longBody =
      "Cash balances and undrawn revolving commitments together cover more than twenty-four months of scheduled debt service, interest expense, and maintenance capital expenditures even under a severe downturn scenario with compressed operating margins and higher working capital outflows across all segments.";
    draw(`Lead: Liquidity holds\n${longBody}`);
    expect(screen.getByText("Liquidity holds")).toBeVisible();
    expect(screen.getByText(longBody)).toBeVisible();
    const more = screen.getByRole("button", { name: "More" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(more);
    expect(screen.getByRole("button", { name: "Less" })).toHaveAttribute("aria-expanded", "true");
  });
});

// C-S3-13 (updated under 2026-12-08 ruling): CP-5 Contrary evidence with a Lead line renders both
// its lead and short supporting body visibly open on the module page without requiring a click.
describe("C-S3-13 CP-5 Contrary evidence with a Lead line", () => {
  const CP5 = path.resolve(
    path.dirname(fileURLToPath(import.meta.url)),
    "../../../../../proof/handoffs/CP-5.md",
  );
  const LEAD = "A USD 1,250 million refinancing would change the view";
  const BODY = "Nothing supplied contradicts the view; a USD 1,250 million refinancing would.";

  const page = () => {
    const entry = fixtureEntry("CP-5", CP5);
    const view = {
      entries: [entry],
      modules: [{ id: "CP-5", name: "Evidence validation", state: "Delivered", outputs: [entry] }],
      catalogue: undefined,
      lead: undefined,
      models: [],
    } as unknown as ReportView;
    const run = {
      folder: "r",
      issuer: "Issuer",
      asOf: "2026-10-31",
      pathway: null,
    } as PublishedRun;
    render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-5" />);
  };

  it("shows both the lead and the short supporting body openly without Read more", () => {
    page();
    expect(screen.getByText(LEAD)).toBeVisible();
    expect(screen.getByText(BODY)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  });
});
