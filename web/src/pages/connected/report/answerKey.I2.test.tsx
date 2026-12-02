// Answer key S3, coordinator item C-S2-I2 (lead-less prose, C-O20 and C-S2-18 revised): in a
// module section, a paragraph with no `Lead:` line is drawn in full, never behind a control named
// by its section heading; "Read more" appears only on a paragraph with a `Lead:` line, whose lead
// is always visible (G-4). The implementer does not edit this file.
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

describe("C-S2-I2 a paragraph with a Lead line", () => {
  const led = "Lead: Liquidity holds\nCash covers two years of maturities.";

  it("shows its lead, and Read more opens the paragraph", () => {
    draw(led);
    expect(screen.getByText("Liquidity holds")).toBeVisible();
    expect(screen.queryByText("Cash covers two years of maturities.")).not.toBeVisible();
    const more = screen.getByRole("button", { name: "Read more" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(more);
    expect(more).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Cash covers two years of maturities.")).toBeVisible();
  });
});

// C-S3-13: on the module page, a Contrary evidence paragraph with a Lead line (proof CP-5) has its
// own Read more, beside the Key findings one; it opens that paragraph and no other.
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

  it("shows the lead, and its own Read more opens the paragraph", () => {
    page();
    expect(screen.getByText(LEAD)).toBeVisible();
    const panelOf = (button: HTMLElement) =>
      document.getElementById(button.getAttribute("aria-controls") ?? "");
    // Open each Read more in turn; the paragraph's own control is the one whose panel holds it.
    const own = screen.getAllByRole("button", { name: "Read more" }).find((button) => {
      fireEvent.click(button);
      const holds = panelOf(button)?.textContent.includes(BODY) ?? false;
      if (!holds) fireEvent.click(button);
      return holds;
    });
    expect(own, "a Read more whose panel holds the Contrary evidence paragraph").toBeDefined();
    expect(own).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(BODY)).toBeVisible();
  });
});
