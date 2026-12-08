import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import { FindingParagraph } from "./ReportContent";

afterEach(cleanup);

function renderFinding(text: string, disclosure?: string, clamp?: boolean | 2 | 3) {
  return render(
    <RunContext.Provider value={{ traces: {}, open: vi.fn() }}>
      <FindingParagraph
        block={{ line: 10, end: 12, type: "text", text }}
        trace={null}
        href="#evidence"
        disclosure={disclosure}
        clamp={clamp}
      />
    </RunContext.Provider>,
  );
}

it("draws both the authored lead and supporting paragraph openly with no Read more", () => {
  renderFinding(
    "- Lead: Cash remains at USD 165 million\n  Cash remains at USD 165 million at year end.\n  Basis: statement.txt, page 2",
    "Liquidity",
  );
  expect(screen.getByText("Cash remains at USD 165 million")).toBeVisible();
  expect(screen.getByText("Cash remains at USD 165 million at year end.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  expect(screen.queryByText(/statement.txt/)).toBeNull();
});

it("never clamps long supporting prose when clamp is false", () => {
  const longBody =
    "Cash balances and undrawn revolving commitments together cover more than twenty-four months of scheduled debt service, interest expense, and maintenance capital expenditures even under a severe downturn scenario with compressed operating margins across every segment.";
  renderFinding(`Lead: Liquidity holds\n${longBody}`, "Liquidity", false);
  expect(screen.getByText("Liquidity holds")).toBeVisible();
  expect(screen.getByText(longBody)).toBeVisible();
  expect(screen.queryByRole("button", { name: "More" })).toBeNull();
});

it("draws an older paragraph in full, not behind its section title", () => {
  renderFinding("The standby facility does not replenish itself.", "Liquidity");
  const text = screen.getByText("The standby facility does not replenish itself.");
  expect(text).toBeVisible(); // C-S2-I2
  expect(text.closest("details")).toBeNull(); // C-S2-I2
  expect(screen.queryByText("Liquidity")).toBeNull(); // C-S2-I2
});

it("continues to show plain prose to callers outside the fixed layout", () => {
  renderFinding("Cash remains available.");
  expect(screen.getByText("Cash remains available.")).toBeVisible();
});
it("keeps a figure written only in the lead visible without a disclosure", () => {
  renderFinding("Lead: Net leverage rose to 5.0x.\nLiquidity remains adequate.");
  expect(screen.getByText("Net leverage rose to 5.0x.")).toBeVisible();
  expect(screen.getByText("Liquidity remains adequate.")).toBeVisible();
});

it("keeps the lead when its only following line is a basis", () => {
  renderFinding("Lead: Net leverage rose to 5.0x.\nBasis: statement.txt, page 2");
  expect(screen.getByText("Net leverage rose to 5.0x.")).toBeVisible();
  expect(screen.queryByText(/statement.txt/)).toBeNull();
});
