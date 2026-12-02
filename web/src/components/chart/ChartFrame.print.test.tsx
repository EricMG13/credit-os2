import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ChartFrame } from "./ChartFrame";
import { ChartPrintContext } from "./ChartPrintContext";

const NOTE = "USD millions; yield type, quote date, source.";

it("G-8: in print the note stays under the chart, as there is no pane to read it in", () => {
  render(
    <ChartPrintContext.Provider value>
      <ChartFrame title="Debt maturities" note={NOTE}>
        {() => <p>body</p>}
      </ChartFrame>
    </ChartPrintContext.Provider>,
  );
  expect(screen.getByText(NOTE)).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});
