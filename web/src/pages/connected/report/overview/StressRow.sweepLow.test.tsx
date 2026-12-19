import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { StressRow } from "./StressRow";
import { entry, rowProps, section, table } from "./rows.fixture";

afterEach(cleanup);

const scenarios = section(
  "T2DS.1 Scenarios",
  95,
  table(
    96,
    ["Scenario ID", "Name", "EBITDA decline s", "Cash-interest increase k", "Anchor"],
    [
      ["s00", "Control", "0", "0", "As reported"],
      ["s01", "Cost shock", "0.1 (10%)", "0", ""],
    ],
  ),
);

// REPORTS-Q-004: money units are drawn as symbols on reader pages (money-unit-symbols ruling).
it("draws the Downside panel measure with the money symbol, as the module page does", () => {
  const downside = entry(
    "CP-2A",
    [],
    [
      scenarios,
      section(
        "T2DS.4 Stressed flows and metrics",
        105,
        table(
          106,
          ["Metric", "s00", "s01", "Source"],
          [["Stressed FCF (USD millions)", "10.00", "5.00", "F"]],
        ),
      ),
    ],
  );
  render(<StressRow {...rowProps([downside])} />);
  const tile = screen.getByRole("region", { name: "Downside scenarios" });
  const texts = [...tile.querySelectorAll("text")].map((t) => t.textContent);
  expect(texts.join("|")).toContain("Stressed FCF ($m)");
  expect(texts.join("|")).not.toContain("USD millions");
  const readings = [...tile.querySelectorAll("[aria-label]")]
    .map((n) => n.getAttribute("aria-label") ?? "")
    .join(" ");
  expect(readings).not.toContain("USD millions");
});
