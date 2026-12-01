import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { RunContext } from "./RunContext";
import { LibraryMetricTile as MetricTile } from "./MetricTile";

it("draws the year comparator, with the tone as a visible word and a shape on a tile that has one", () => {
  render(
    <RunContext.Provider value={{ traces: {}, open: () => undefined }}>
      <ul>
        <MetricTile
          metric={{
            label: "Leverage",
            value: { kind: "value", at: null, text: "4.4x" },
            note: "2024-12-31",
            trace: null,
            yearChange: {
              key: "leverage",
              change: "0.2",
              unit: "x",
              prior: "FY2023",
              current: "4.4",
              priorValue: "4.2",
            },
          }}
        />
        <MetricTile
          metric={{
            label: "Principal",
            value: { kind: "value", at: null, text: "9m" },
            note: "n",
            trace: null,
            yearChange: {
              key: "principal",
              change: "5",
              unit: "USD millions",
              prior: "FY2023",
              priorValue: "4",
            },
          }}
        />
        <MetricTile
          metric={{
            label: "Other",
            value: { kind: "value", at: null, text: "1x" },
            note: "n",
            trace: null,
          }}
        />
      </ul>
    </RunContext.Provider>,
  );
  const change = screen.getByText("+0.20x vs FY23"); // §1.1–1.2 display; current period is unstated.
  expect(change.textContent.split("worse").length).toBe(2);
  expect(change.querySelector(".sr-only")).toBeNull();
  expect(change.querySelector('[data-shape="diamond"]')).not.toBeNull();
  expect(change.querySelector("svg:not([data-shape])")).toHaveClass("text-worse-mark");
  const plain = screen.getByText("+125.0% vs FY23"); // §1.2 money growth, not the amount.
  expect(plain.textContent).not.toMatch(/better|worse|unchanged/);
  expect(plain.querySelector("[data-shape]")).toBeNull();
  expect(plain).toHaveTextContent("up"); // §1.5 neutral movement is labelled.
  expect(screen.getAllByText(/ vs /)).toHaveLength(2);
});
