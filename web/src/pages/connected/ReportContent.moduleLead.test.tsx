import { fireEvent, render, screen } from "@testing-library/react";
import { RunContext } from "@/pages/library/parts/RunContext";
import { FindingParagraph } from "./ReportContent";

function renderFinding(text: string, disclosure?: string) {
  render(
    <RunContext.Provider value={{ traces: {}, open: vi.fn() }}>
      <FindingParagraph
        block={{ line: 10, end: 12, type: "text", text }}
        trace={null}
        href="#evidence"
        disclosure={disclosure}
      />
    </RunContext.Provider>,
  );
}

it("discloses the exact written paragraph behind its authored lead", () => {
  renderFinding(
    "- Lead: Cash remains at USD 165 million\n  Cash remains at USD 165 million at year end.\n  Basis: statement.txt, page 2",
    "Liquidity",
  );
  const disclosure = screen.getByText("Cash remains at USD 165 million");
  const statement = screen.getByText("Cash remains at USD 165 million at year end.");
  expect(statement).not.toBeVisible();
  fireEvent.click(disclosure);
  expect(statement).toBeVisible();
  expect(screen.queryByText(/statement.txt/)).toBeNull();
});

it("uses the module's section title for an older paragraph", () => {
  renderFinding("The standby facility does not replenish itself.", "Liquidity");
  const text = screen.getByText("The standby facility does not replenish itself.");
  expect(text).not.toBeVisible();
  fireEvent.click(screen.getByText("Liquidity", { selector: "summary" }));
  expect(text).toBeVisible();
});

it("continues to show plain prose to callers outside the fixed layout", () => {
  renderFinding("Cash remains available.");
  expect(screen.getByText("Cash remains available.")).toBeVisible();
});
