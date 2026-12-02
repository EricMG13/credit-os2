import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { MetricTile } from "./MetricTile";

afterEach(cleanup);

it("draws nothing when the value is missing", () => {
  const { container } = render(
    <MetricTile label="Adjusted EBITDA" value={null} period="FY24" source={null} />,
  );
  expect(container.firstChild).toBeNull();
});

it("draws the leverage tile with its change badge and no invented words", () => {
  const { container } = render(
    <MetricTile
      label="Total leverage"
      value="2.80x"
      period="FY24"
      basis={null}
      delta={{
        text: "–0.95x YoY",
        sign: -1,
        tone: "better",
        label: "fell 0.95x year on year, better",
      }}
      source={<button type="button">src</button>}
    />,
  );
  expect(screen.getByText("Total leverage")).toBeInTheDocument();
  expect(screen.getByText("2.80x")).toBeInTheDocument();
  expect(screen.getByText("FY24")).toBeInTheDocument();
  expect(screen.getByText("–0.95x YoY")).toBeInTheDocument();
  expect(screen.queryByText(/Better/)).toBeNull();
  expect(screen.queryByText(/from 3\.75x/)).toBeNull();
  expect(screen.queryByText(/Synthetic/)).toBeNull();
  expect(container.querySelector('[data-tone="better"]')).not.toBeNull();
});

it("joins the period and basis in the caption", () => {
  render(<MetricTile label="Revenue" value="2,250" period="FY24" basis="Reported" source={null} />);
  expect(screen.getByText("FY24 · Reported")).toBeInTheDocument();
});

it("draws a pro forma figure", () => {
  render(
    <MetricTile
      label="Total leverage"
      value="6.57x"
      period="FY24"
      proForma="PF 6.02x"
      source={null}
    />,
  );
  expect(screen.getByText(/PF 6\.02x/)).toBeInTheDocument();
});

it("marks a warm temperature on the value without words or a tinted tile", () => {
  const { container } = render(
    <MetricTile
      label="Gross leverage"
      value="6.57x"
      period="FY24"
      temperature={{ level: "warm", band: "5.5x–7.0x warm band" }}
      source={null}
    />,
  );
  const mark = container.querySelector('[data-temperature="warm"]');
  expect(mark).not.toBeNull();
  expect(mark).toHaveAttribute("aria-label", expect.stringMatching(/^warm/));
  expect(mark).toHaveAttribute("data-band", "5.5x–7.0x warm band");
  expect(screen.queryByText(/warm/i)).toBeNull();
  expect(container.firstElementChild?.className ?? "").not.toMatch(/bg-pastel/);
  expect(container.firstElementChild?.className ?? "").not.toMatch(/pastel-.*-fill/);
});

it("draws no temperature mark when none is given", () => {
  const { container } = render(
    <MetricTile label="Revenue" value="2,250" period="FY24" temperature={null} source={null} />,
  );
  expect(container.querySelector("[data-temperature]")).toBeNull();
});

it("draws no change badge when no delta is given", () => {
  const { container } = render(
    <MetricTile label="Revenue" value="2,250" period="FY24" delta={null} source={null} />,
  );
  expect(container.querySelector("[data-tone]")).toBeNull();
});

it("links the tile to its module", () => {
  const { container } = render(
    <MetricTile label="Revenue" value="2,250" period="FY24" href="#modules/CP-1" source={null} />,
  );
  expect(container.querySelector('a[href="#modules/CP-1"]')).not.toBeNull();
});
