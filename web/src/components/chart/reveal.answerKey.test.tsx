import { render, screen } from "@testing-library/react";
import { ScatterPlot } from "./ScatterPlot";
import { TrendChart } from "./TrendChart";
import { WaterfallChart } from "./WaterfallChart";

const cases = [
  {
    name: "TrendChart",
    title: "Leverage",
    chart: (
      <TrendChart
        title="Leverage"
        periods={["FY21", "FY22"]}
        series={[
          { name: "Net debt", values: [10, 12] },
          { name: "Gross debt", values: [5, 6] },
        ]}
        table={[
          { name: "Net debt", cells: ["10.0", "12.0"] },
          { name: "Gross debt", cells: ["5.0", "6.0"] },
        ]}
      />
    ),
  },
  {
    name: "WaterfallChart",
    title: "From EBITDA to free cash flow",
    chart: (
      <WaterfallChart
        title="From EBITDA to free cash flow"
        steps={[
          { label: "EBITDA", kind: "total", from: 0, to: 5080, text: "5,080" },
          { label: "Interest", kind: "down", from: 5080, to: 3520, text: "-1,560" },
        ]}
        yTicks={[
          { value: 0, label: "0" },
          { value: 6000, label: "6,000" },
        ]}
        legend={{ total: "Total", down: "Cash out (minus)", up: "Cash in (plus)" }}
        table={{
          head: ["FY26, USD millions", "Base case", "Downside case"],
          rows: [
            { label: "EBITDA as defined", cells: ["5,080", "4,120"] },
            { label: "Cash interest", cells: ["-1,560", "-1,790"] },
          ],
        }}
      />
    ),
  },
  {
    name: "ScatterPlot",
    title: "Leverage and margin against holdings",
    chart: (
      <ScatterPlot
        title="Leverage and margin against holdings"
        x={{
          title: "Net leverage",
          short: "net leverage",
          ticks: [
            { value: 2, label: "2x" },
            { value: 8, label: "8x" },
          ],
        }}
        y={{
          title: "EBITDA margin",
          short: "EBITDA margin",
          ticks: [
            { value: 0, label: "0" },
            { value: 60, label: "60%" },
          ],
        }}
        othersName="Other holdings"
        points={[
          { name: "TransDigm", x: 5.9, y: 53.1, xText: "5.9x", yText: "53.1%", emphasis: true },
          { name: "Holding A", x: 3.1, y: 22, xText: "3.1x", yText: "22%" },
        ]}
        table={{
          head: ["Issuer", "Net leverage", "EBITDA margin"],
          rows: [
            { label: "TransDigm", cells: ["5.9x", "53.1%"] },
            { label: "Holding A", cells: ["3.1x", "22%"] },
          ],
        }}
      />
    ),
  },
];

it.each(cases)(
  "$name wraps its plot without wrapping its title or legend",
  ({ name, title, chart }) => {
    const { container } = render(chart);
    const plot = container.querySelector("svg.recharts-surface");
    const heading = screen.getByRole("heading", { name: title });
    const legend = screen.getByRole("list", { name: "Legend" });
    const reveal = "[data-reveal-figure]";

    expect(plot, `${name} renders a plot SVG`).toBeInTheDocument();
    expect(heading.closest(reveal), `${name} title stays outside the reveal`).toBeNull();
    expect(legend.closest(reveal), `${name} legend stays outside the reveal`).toBeNull();
    expect(
      plot?.parentElement?.closest(reveal) ?? null,
      `${name} plot SVG should be inside [data-reveal-figure]`,
    ).not.toBeNull();
  },
);
