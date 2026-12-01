import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { FigureMark } from "./FigureMark";

afterEach(cleanup);

const lev = {
  value: "2.25",
  unit: "x",
  period: "FY2024",
  prior: { value: "3.00", period: "FY2023" },
  change: "-0.75",
};

it("draws the value in mono with its period, and the change from the prior value with its direction word", () => {
  const { container } = render(
    <FigureMark name="Net leverage" metricKey="net_leverage" figure={lev} />,
  );
  expect(screen.getAllByText("2.25x")[0]).toHaveClass("font-mono", "tabular-nums");
  expect(screen.getByText("FY24")).toBeVisible(); // §1.1–1.2 reader notation.
  expect(screen.getByText("(0.75x) YoY")).toBeVisible(); // §1.2 grid negatives.
  expect(screen.getByText("better")).toBeVisible();
  expect(screen.getByText("from 3.00x in FY23")).toBeVisible();
  // No bar: a bar on each row's own scale would look comparable across rows.
  expect(container.querySelector("svg:not([aria-hidden])")).toBeNull();
  expect(screen.queryByRole("img")).toBeNull();
});

it("states a missing prior period and draws no mark", () => {
  render(
    <FigureMark
      name="Interest cover"
      metricKey="coverage"
      figure={{ value: "4.19", unit: "x", period: "FY2025" }}
    />,
  );
  expect(screen.getByText("4.19x")).toBeVisible();
  expect(screen.getByText("No prior period stated")).toBeVisible();
  expect(screen.queryByRole("img")).toBeNull();
});

it("writes an empty prior as the empty text it is, never as zero", () => {
  render(
    <FigureMark
      name="Net leverage"
      metricKey="net_leverage"
      figure={{ value: "2", unit: "x", prior: { value: "", period: "FY2023" }, change: "2" }}
    />,
  );
  expect(screen.getByText("No prior period stated")).toBeVisible();
  expect(screen.queryByText(/from /)).toBeNull();
});

it("names worse in words, not by colour alone", () => {
  render(
    <FigureMark
      name="Net leverage"
      metricKey="net_leverage"
      figure={{ value: "4.0", unit: "x", prior: { value: "3.0", period: "FY2023" }, change: "1.0" }}
    />,
  );
  expect(screen.getByText("worse")).toBeVisible();
  expect(screen.getByText("+1.00x vs FY23")).toBeVisible(); // §1.2: no current period to establish YoY.
});

it("draws a direction for a measure the owner's table gives none, without better or worse", () => {
  render(
    <FigureMark
      name="Cash"
      metricKey="cash"
      figure={{
        value: "100",
        unit: "US$m",
        prior: { value: "80", period: "FY2023" },
        change: "20",
      }}
    />,
  );
  expect(screen.queryByText("better")).toBeNull();
  expect(screen.queryByText("worse")).toBeNull();
  expect(screen.getByText("+25.0% vs FY23")).toBeVisible(); // §1.2: money changes show growth.
  expect(screen.getByText("up")).toBeVisible(); // §1.5: grey mark plus a direction word.
});

it("says a figure the catalogue does not quote is not shown here, never zero or 'not supplied'", () => {
  render(<FigureMark name="Interest cover" metricKey="coverage" figure={undefined} />);
  expect(screen.getByText("–")).toBeInTheDocument(); // §1.2: missing figure.
  expect(screen.getByText("Not shown here")).toBeVisible();
  expect(screen.queryByText("0")).toBeNull();
  expect(screen.queryByText("Not supplied")).toBeNull();
});

it("qualifies interest cover read as reported EBITDA over cash interest on debt", () => {
  render(
    <FigureMark
      name="Interest cover"
      metricKey="coverage"
      figure={{
        value: "4.19",
        unit: "x",
        basis: "LTM reported EBITDA over LTM cash interest for debt 776; calculation C34",
      }}
    />,
  );
  expect(screen.getByText("Reported EBITDA / cash interest on debt")).toBeInTheDocument();
});

it("places the figure's single trace control beside it", () => {
  render(
    <FigureMark
      name="Net leverage"
      metricKey="net_leverage"
      figure={lev}
      trace={<button>trace</button>}
    />,
  );
  expect(screen.getByRole("button", { name: "trace" })).toBeVisible();
});

it("shows the qualified label in the cell on a wide screen when the header does not carry it", () => {
  const figure = {
    value: "4.19",
    unit: "x",
    basis: "LTM reported EBITDA over LTM cash interest for debt 776; calculation C34",
  };
  const { container, rerender } = render(
    <FigureMark name="Interest cover" metricKey="coverage" figure={figure} />,
  );
  expect(screen.getByText("Reported EBITDA / cash interest on debt")).toHaveClass("lg:sr-only");
  rerender(<FigureMark name="Interest cover" metricKey="coverage" figure={figure} showLabel />);
  expect(screen.getByText("Reported EBITDA / cash interest on debt")).not.toHaveClass("lg:sr-only");
  expect(container.textContent).toContain("4.19x");
});

it("names a figure on the heading the catalogue states it under when that is not the plain name", () => {
  render(
    <FigureMark
      name="Net leverage"
      metricKey="net_leverage"
      figure={{ ...lev, label: "Net debt / adjusted EBITDA" }}
      showLabel
    />,
  );
  expect(screen.getByText("Net debt / adjusted EBITDA")).toBeVisible();
  expect(screen.queryByText("Net leverage")).toBeNull();
});

const worse = {
  value: "4.0",
  unit: "x",
  period: "FY2025",
  prior: { value: "3.0", period: "FY2024" },
  change: "1.0",
};

it("marks a better cell and a worse cell via data-tone CSS classes with zero inline styles", () => {
  const { container, rerender } = render(
    <FigureMark name="Net leverage" metricKey="net_leverage" figure={lev} />,
  );
  const better = container.querySelector("[data-tone]") as HTMLElement;
  expect(better).toHaveAttribute("data-tone", "better");
  expect(better).toHaveClass("cs-figure-cell");
  expect(better.getAttribute("style") ?? "").toBe("");
  rerender(<FigureMark name="Net leverage" metricKey="net_leverage" figure={worse} />);
  const bad = container.querySelector("[data-tone]") as HTMLElement;
  expect(bad).toHaveAttribute("data-tone", "worse");
  expect(bad).toHaveClass("cs-figure-cell");
  expect(bad.getAttribute("style") ?? "").toBe("");
});

it("puts the mark colour on the glyphs only: the words and figures stay in ink", () => {
  const { container } = render(
    <FigureMark name="Net leverage" metricKey="net_leverage" figure={lev} />,
  );
  expect(screen.getByText("better").parentElement).toHaveClass("**:data-shape:text-better-mark");
  expect(screen.getByText("better")).not.toHaveClass("text-better-mark");
  expect(screen.getByText("2.25x")).toHaveClass("text-text-primary");
  expect(container.querySelector("svg:not([data-shape])")).toHaveClass("text-better-mark");
});

it("never tints a cash cell, whatever its change, and draws a grey arrow", () => {
  const { container } = render(
    <FigureMark
      name="Cash"
      metricKey="cash"
      figure={{
        value: "100",
        unit: "US$m",
        prior: { value: "80", period: "FY2023" },
        change: "20",
      }}
    />,
  );
  const cell = container.querySelector("[data-tone]") as HTMLElement;
  expect(cell).toHaveAttribute("data-tone", "none");
  expect(cell.getAttribute("style") ?? "").toBe("");
  for (const word of ["scale-better", "scale-worse", "better-mark", "worse-mark"])
    expect(cell.outerHTML).not.toContain(word);
  expect(container.querySelector("svg:not([data-shape])")).toHaveClass("text-text-secondary");
});

it("leaves the gap cell and a cell with no prior untinted", () => {
  const { container, rerender } = render(
    <FigureMark name="Interest cover" metricKey="coverage" figure={undefined} />,
  );
  expect((container.querySelector("[data-tone]") as HTMLElement).getAttribute("style") ?? "").toBe(
    "",
  );
  rerender(
    <FigureMark
      name="Interest cover"
      metricKey="coverage"
      figure={{ value: "4.19", unit: "x", period: "FY2025" }}
    />,
  );
  expect((container.querySelector("[data-tone]") as HTMLElement).getAttribute("style") ?? "").toBe(
    "",
  );
});

it("draws at most two content lines under the head, and no tertiary text or grey mark on a tint", () => {
  const { container, rerender } = render(
    <FigureMark
      name="Net leverage"
      metricKey="net_leverage"
      figure={lev}
      trace={<button>t</button>}
    />,
  );
  expect(container.querySelectorAll("[data-line]")).toHaveLength(2);
  expect(container.querySelector(".text-text-tertiary")).toBeNull();
  expect(container.querySelector(".bg-chart-3")).toBeNull();
  rerender(<FigureMark name="Net leverage" metricKey="net_leverage" figure={undefined} />);
  expect(container.querySelectorAll("[data-line]")).toHaveLength(2);
  rerender(
    <FigureMark
      name="Interest cover"
      metricKey="coverage"
      figure={{ value: "4.19", unit: "x", period: "FY2025" }}
    />,
  );
  expect(container.querySelectorAll("[data-line]")).toHaveLength(2);
});

it("draws no arrow and no tint for a change that is not a number", () => {
  const { container } = render(
    <FigureMark name="Net leverage" metricKey="net_leverage" figure={{ ...lev, change: "n/a" }} />,
  );
  expect(container.querySelector("svg:not([data-shape])")).toBeNull();
  const cell = container.querySelector("[data-tone]") as HTMLElement;
  expect(cell.getAttribute("style") ?? "").toBe("");
});

it("keeps the trace button adjacent inside the figure line rather than stranded in a corner", () => {
  const { container } = render(
    <FigureMark
      name="Net leverage"
      metricKey="net_leverage"
      figure={lev}
      trace={<button type="button">trace</button>}
    />,
  );
  const figureLine = container.querySelector('[data-line="figure"]');
  expect(figureLine).not.toBeNull();
  expect(figureLine?.contains(screen.getByRole("button", { name: "trace" }))).toBe(true);
});

it("renders explicit $0m cash with neutral data-metric='cash' and zero inline style", () => {
  const { container } = render(
    <FigureMark
      name="Liquidity (cash)"
      metricKey="cash"
      figure={{ value: 0, unit: "US$m", period: "FY2025" }}
    />,
  );
  expect(screen.getByText("$0m")).toBeVisible();
  const cell = container.querySelector("[data-tone]") as HTMLElement;
  expect(cell).toHaveAttribute("data-metric", "cash");
  expect(cell).toHaveAttribute("data-tone", "none");
  expect(cell.getAttribute("style") ?? "").toBe("");
});

it("renders negative net_leverage with neutral data-tone='none' and no better or worse words", () => {
  const { container } = render(
    <FigureMark
      name="Net leverage"
      metricKey="net_leverage"
      figure={{
        value: "-1.36",
        unit: "x",
        period: "FY2026",
        prior: { value: "-0.50", period: "FY2025" },
        change: "-0.86",
      }}
    />,
  );
  const cell = container.querySelector("[data-tone]") as HTMLElement;
  expect(cell).toHaveAttribute("data-tone", "none");
  expect(screen.queryByText("better")).toBeNull();
  expect(screen.queryByText("worse")).toBeNull();
});
