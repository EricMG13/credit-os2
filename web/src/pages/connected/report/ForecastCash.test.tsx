import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { SourcesAndUses } from "./ForecastCash";

const columnsFor = (labels: string[], group = "Base case") =>
  labels.map((label) => ({
    label,
    group,
    start: `${label.slice(2, 6)}-01-01`,
    end: `${label.slice(2, 6)}-12-31`,
  }));
const columns = columnsFor(["FY2025E", "FY2026E"]);
const value = (exact: string) => ({ status: "value", exact, display: exact });
const na = (reason: string) => ({ status: "na", display: "n.a.", reason });
const row = (label: string, cells: unknown[]) => ({ label, band: "Cash", kind: "money", cells });
const model = (rows: unknown[], cols = columns, units = "USD millions") => ({
  cashflow: { units, columns: cols, rows },
});

const cash = [
  row("Opening cash", [value("100"), value("162")]),
  row("Cash proxy (not issuer free cash flow)", [value("132"), value("80")]),
  row("Distributions", [value("20"), value("0")]),
  row("Debt repayment", [value("50"), value("40")]),
  row("Closing cash", [value("162"), value("202")]),
];

const view = (input: unknown = model(cash), group = "Base case") => (
  <SourcesAndUses model={input} group={group} caseName={group} />
);
const bar = (name: string) => screen.getByRole("img").querySelector(`[data-label="${name}"]`);

it("opens on the latest year and walks from opening to published closing cash", () => {
  render(view());
  expect(screen.getByRole("button", { name: "FY26E" })).toHaveAttribute("aria-pressed", "true");
  expect(bar("Opening cash")).toHaveAttribute("data-to", "162");
  expect(bar("Cash proxy (not issuer free cash flow)")).toHaveAttribute("data-to", "242");
  expect(bar("Distributions")).toHaveAttribute("data-to", "242");
  expect(bar("Debt repayment")).toHaveAttribute("data-from", "242");
  expect(bar("Debt repayment")).toHaveAttribute("data-to", "202");
  expect(bar("Closing cash")).toHaveAttribute("data-to", "202");
  expect(within(screen.getByRole("img")).getByText("$0m")).toBeVisible();
  expect(within(screen.getByRole("img")).getByText("−$40m")).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "FY25E" }));
  expect(bar("Opening cash")).toHaveAttribute("data-to", "100");
  expect(bar("Debt repayment")).toHaveAttribute("data-to", "162");
});

it("reads only the selected case, including one found in the other grid", () => {
  const reference = model(cash);
  const stress = model(
    [
      row("Opening cash", [value("100")]),
      row("Cash proxy (not issuer free cash flow)", [value("-20")]),
      row("Distributions", [value("0")]),
      row("Debt repayment", [value("50")]),
      row("Closing cash", [value("30")]),
    ],
    columnsFor(["FY2025E"], "Downside case"),
  );
  render(view({ cashflow: { ...reference.cashflow, other: stress.cashflow } }, "Downside case"));
  expect(bar("Cash proxy (not issuer free cash flow)")).toHaveAttribute("data-to", "80");
  expect(bar("Closing cash")).toHaveAttribute("data-to", "30");
  expect(screen.queryByRole("button", { name: "FY26E" })).toBeNull();
});

it("breaks the walk at a missing or reversed payment and keeps the published closing balance", () => {
  render(
    view(
      model([
        ...cash.slice(0, 2),
        row("Distributions", [value("20"), na("Distribution schedule unavailable")]),
        row("Debt repayment", [value("50"), value("-40")]),
        cash[4],
      ]),
    ),
  );
  expect(bar("Cash proxy (not issuer free cash flow)")).toHaveAttribute("data-to", "242");
  expect(bar("Distributions")).toBeNull();
  expect(bar("Debt repayment")).toBeNull();
  expect(bar("Closing cash")).toHaveAttribute("data-to", "202");
  fireEvent.click(screen.getByRole("button", { name: "Table" }));
  expect(screen.getByRole("cell", { name: /Distribution schedule unavailable/u })).toBeVisible();
  expect(
    screen.getByRole("cell", { name: /negative payment has no stated movement direction/u }),
  ).toHaveTextContent("($40m)");
});

it("separates the stated end balance when the exact cash movements do not reconcile", () => {
  render(view(model([...cash.slice(0, 4), row("Closing cash", [value("162"), value("202.01")])])));
  expect(screen.getByRole("img")).toHaveAccessibleName(/Movements do not tie to closing cash/u);
  expect(bar("Debt repayment")).toHaveAttribute("data-to", "202");
  expect(bar("Closing cash")).toHaveAttribute("data-to", "202.01");
});

it("excludes ambiguous or absent fiscal years without taking a different case's cash", () => {
  const first = { label: "FY2025E", group: "Base case", start: "2025-01-01", end: "2025-12-31" };
  const same = { ...first, start: "2025-04-01" };
  const { rerender } = render(
    view(model([row("Closing cash", [value("2"), value("3")])], [first, same])),
  );
  expect(
    screen.getByText("The model publishes more than one column for this case and year."),
  ).toBeVisible();
  expect(screen.queryByRole("img")).toBeNull();
  rerender(view(model(cash), "Upside case"));
  expect(screen.getByText("The model publishes no forecast year for this case.")).toBeVisible();
  expect(screen.queryByRole("img")).toBeNull();
});

it("scopes the chart trace and each table trace to the same exact year and case", () => {
  render(
    <SourcesAndUses
      model={model(cash)}
      group="Base case"
      caseName="Base case"
      source={(name, selection) => <output aria-label={name}>{JSON.stringify(selection)}</output>}
    />,
  );
  const chart = screen.getByLabelText("Sources and uses", { selector: "output" });
  expect(chart).toHaveTextContent('"period":"FY2026E"');
  expect(chart).toHaveTextContent('"rawGroup":"Base case"');
  expect(chart).toHaveTextContent('"periodStart":"2026-01-01"');
  expect(chart).toHaveTextContent('"periodEnd":"2026-12-31"');
  expect(chart).toHaveTextContent(
    '"rows":["Opening cash","Cash proxy (not issuer free cash flow)","Distributions","Debt repayment","Closing cash"]',
  );
  fireEvent.click(screen.getByRole("button", { name: "Table" }));
  expect(screen.queryByLabelText("Sources and uses", { selector: "output" })).toBeNull();
  const repayment = within(screen.getByRole("row", { name: /^Debt repayment/u }));
  expect(repayment.getByLabelText("Debt repayment")).toHaveTextContent('"period":"FY2026E"');
  expect(repayment.getByRole("cell", { name: "($40m)" })).toHaveAttribute(
    "title",
    "40 USD millions",
  );
  expect(screen.queryByRole("img")).toBeNull();
});
