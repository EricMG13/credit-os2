import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { RunContext } from "./RunContext";
import { LibraryMetricTile as MetricTile } from "./MetricTile";

it("draws the year comparator as a badge named with its tone on a tile that has one", () => {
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
  // G-7, C-S3-5: each change is one DeltaBadge; the tone is its tint and its name, no drawn word or shape.
  const change = screen.getByRole("img", { name: "rose 0.20x compared with FY23, worse" }); // §1.1–1.2 display; current period is unstated.
  expect(change).toHaveAttribute("data-tone", "worse");
  expect(change.textContent).toBe("+0.20x vs FY23");
  expect(change.querySelector("[data-shape]")).toBeNull();
  const plain = screen.getByRole("img", { name: "rose 125.0% compared with FY23" }); // §1.2 money growth, not the amount.
  expect(plain).toHaveAttribute("data-tone", "none");
  expect(plain.textContent).not.toMatch(/better|worse|unchanged/);
  expect(plain.querySelector('[data-arrow="up"]')).not.toBeNull(); // §1.5 neutral movement is labelled.
  expect(screen.getAllByText(/ vs /)).toHaveLength(2);
});
