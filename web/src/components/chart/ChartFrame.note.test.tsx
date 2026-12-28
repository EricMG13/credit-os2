import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { ChartFrame } from "./ChartFrame";

const NOTE = "Maturities exclude the revolving facility; it is undrawn.";

it("G-8: a chart note is not drawn under the chart; its control opens it", () => {
  render(
    <ChartFrame title="Debt maturities" note={NOTE}>
      {() => <p>body</p>}
    </ChartFrame>,
  );
  const figure = screen.getByRole("figure");
  expect(figure.querySelector("figcaption")).toBeNull();
  expect(screen.queryByText(NOTE)).toBeNull();
  fireEvent.click(within(figure).getByRole("button", { name: /Sources/ }));
  expect(within(screen.getByRole("dialog")).getByText(NOTE)).toBeVisible();
});

it("G-8: a chart without a note draws no source control", () => {
  render(<ChartFrame title="Debt maturities">{() => <p>body</p>}</ChartFrame>);
  expect(screen.queryByRole("button", { name: /Sources/ })).toBeNull();
});
