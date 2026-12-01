import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { CreditGaugeStrip } from "@/components/metric/CreditGaugeStrip";
import { CapitalTimeline } from "@/components/timeline/CapitalTimeline";
import { AssumptionHeatGrid } from "./AssumptionHeatGrid";
import { PartDonut } from "./PartDonut";
import { StressBars } from "./StressBars";

afterEach(cleanup);

test("only draws proportional arcs for a whole and keeps the supplied figures", () => {
  const parts = [
    { name: "Services", amount: 0.1, display: "€0.10m", color: "red" },
    { name: "Products", amount: 0.2, display: "€0.20m", color: "blue" },
  ];
  const { container, rerender } = render(
    <PartDonut parts={parts} total={0.3} display="€0.30m" centerLabel="Sales" />,
  );
  const arcs = container.querySelectorAll("circle");
  expect(arcs).toHaveLength(2);
  expect(Number(arcs[1]?.getAttribute("stroke-dashoffset"))).toBeCloseTo(-100 / 3);
  rerender(<PartDonut parts={parts} total={0.4} display="€0.40m" centerLabel="Sales" />);
  expect(container.querySelector("circle")).toBeNull();
  expect(screen.getByText("€0.20m")).toBeVisible();
});

test("keeps a missing metric untinted and distinguishes it from measured zero", () => {
  render(
    <CreditGaugeStrip
      gauges={[
        { label: "Interest cover", value: null, temperature: "hot" },
        { label: "Net leverage", value: "0.00x", temperature: "none" },
      ]}
    />,
  );
  expect(screen.getByText("Interest cover").parentElement).toHaveAttribute(
    "data-temperature",
    "none",
  );
  expect(screen.getByText("–")).toBeVisible();
  expect(screen.getByText("0.00x")).toBeVisible();
  expect(screen.queryByText("Hot")).toBeNull();
});

test("retains table alignment and skips blank cells in heat comparisons", () => {
  render(
    <AssumptionHeatGrid
      basis="Base"
      periods={["FY26E", "FY27E", "FY28E", "FY29E"]}
      rows={[
        {
          name: "Cash tax rate",
          cells: [
            { value: 18, display: "18.0%" },
            { value: null, display: "–" },
            { value: 0, display: "0.0%" },
          ],
        },
      ]}
    />,
  );
  const cells = screen.getAllByRole("cell");
  expect(cells).toHaveLength(4);
  expect(cells[0]).toHaveAttribute("data-heat", "high");
  expect(cells[1]).not.toHaveAttribute("data-heat");
  expect(cells[2]).toHaveAttribute("data-heat", "low");
  expect(cells[3]).toHaveTextContent("–");
});

test("renders independently scaled reference lines and preserves missing stress figures", () => {
  const { container } = render(
    <StressBars
      maximum={10}
      thresholds={[
        { label: "Watch 6x", position: 6, tone: "warm" },
        { label: "Test 8x", position: 8, tone: "hot" },
        { label: "Beyond scale", position: 12, tone: "hot" },
      ]}
      rows={[
        { name: "Downside", display: "–", position: null, tone: "neutral", description: "Missing" },
      ]}
    />,
  );
  expect(container.querySelector('[style="left: 60%;"]')).toBeInTheDocument();
  expect(container.querySelector('[style="left: 80%;"]')).toBeInTheDocument();
  expect(container.querySelector('[style*="width:"]')).toBeNull();
  expect(screen.queryByText("Beyond scale")).toBeNull();
  expect(screen.getByText("–")).toBeVisible();
});

test("places events within the time window and keeps the written event list", () => {
  const { container } = render(
    <CapitalTimeline
      start={{ date: "2024-01-01", label: "Jan-24" }}
      end={{ date: "2026-01-01", label: "Jan-26" }}
      earlier="2019 · Incorporation"
      events={[
        {
          date: "2024-01-01",
          dateLabel: "Jan-24",
          name: "Issue",
          display: "$100m",
          amount: 100,
          kind: "Financing",
        },
        {
          date: "2027-01-01",
          dateLabel: "Jan-27",
          name: "Redemption",
          display: "$100m",
          amount: 100,
          kind: "Financing",
        },
      ]}
    />,
  );
  expect(container.querySelector('[title="Issue"]')).toHaveStyle({ left: "0%" });
  expect(container.querySelector('[title="Redemption"]')).toBeNull();
  expect(screen.getByText("Redemption")).toBeVisible();
});
