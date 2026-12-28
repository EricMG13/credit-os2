import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { SourcesAndUses } from "./ForecastCash";

const value = (exact: string) => ({ status: "value", exact, display: exact });
const row = (label: string, cells: unknown[]) => ({ label, band: "Cash", kind: "money", cells });
const columns = [{ label: "FY2026E", group: "Base case", start: "2026-01-01", end: "2026-12-31" }];
const model = {
  cashflow: {
    units: "EUR thousands",
    columns,
    rows: [
      row("Opening cash", [value("5000")]),
      row("Cash proxy (not issuer free cash flow)", [value("-3")]),
      row("Distributions", [value("0")]),
      row("Debt repayment", [value("0")]),
      row("Closing cash", [value("4997")]),
    ],
  },
};

// REPORTS-Q-016: one notation per figure; the Forecast grid draws thousands as millions.
it("draws a thousands-scale cash proxy in millions, as the Forecast grid does", () => {
  render(<SourcesAndUses model={model} group="Base case" caseName="Base case" />);
  fireEvent.click(screen.getByRole("button", { name: "Table" }));
  const cell = screen.getByRole("row", { name: /Cash proxy/ });
  expect(cell.textContent).not.toMatch(/thousand/i);
  expect(cell.textContent).toContain("<€1m");
  expect(within(cell).getByRole("cell")).toHaveAttribute("title", "-3 EUR thousands");
});
