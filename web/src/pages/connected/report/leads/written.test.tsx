import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { DownsideLead } from "./cp2a";
import { Modules } from "../Modules";
import { leadProps, tableSection } from "./lead.fixture";

afterEach(cleanup);

/** A covenants handoff with its published headroom chart. */
const covenants = () =>
  entry(
    "CP-4",
    [{ title: "Covenant headroom", table: 5, label: 0, threshold: 1, current: 2 }],
    [
      tableSection(
        "Chart data: covenant headroom",
        table(
          5,
          ["Test", "Threshold", "Current", "Reporting unit", "Basis and limitation"],
          [["Net leverage", "5.0", "4.2", "x", "Synthetic."]],
        ),
      ),
    ],
  );

// Review 3, P7: a lead draws only its own module's other charts.
it.each([["CP-2A", DownsideLead]])("%s draws no chart of another module's handoff", (_, Lead) => {
  render(<Lead {...leadProps(covenants())} />);
  expect(screen.queryByRole("region", { name: "Covenant headroom" })).toBeNull();
  expect(document.body.textContent).not.toMatch(/Net leverage/);
});

// D-49: a section no slot uses is under Records.
it("places its own module's chart no slot uses under Records", () => {
  const own = covenants();
  own.output.module = "CP-2A";
  const view = {
    entries: [own],
    modules: [{ id: "CP-2A", name: "Downside", state: "Delivered", outputs: [own] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  render(
    <Modules
      view={view as never}
      run={{ folder: "run", issuer: "I", asOf: "2024-09-30" } as never}
      snapshot={{ chips: {} } as never}
    />,
  );
  const records = () => within(screen.getByRole("region", { name: "Statements and records" }));
  expect(screen.queryByRole("region", { name: "Covenant headroom" })).toBeNull();
  fireEvent.click(records().getByRole("button", { name: "Show records" }));
  const chart = within(records().getByRole("region", { name: "Covenant headroom" }));
  expect(chart.getByRole("row", { name: /Net leverage 5\.0 4\.2 Synthetic\./ })).toBeVisible();
  expect(screen.getByRole("region", { name: "Statements and records" })).toHaveTextContent(
    "Reporting unit: x",
  );
});
