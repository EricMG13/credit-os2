import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, expect, it } from "vitest";
import { BentoCard, BentoGrid } from "./Bento";

afterEach(cleanup);

it("aligns bento cards to the start of each row so short cards do not stretch", () => {
  const { container, rerender } = render(
    <BentoGrid>
      <BentoCard size="metric" title="Leverage">
        2.90x
      </BentoCard>
    </BentoGrid>,
  );
  expect(container.firstElementChild).toHaveClass("grid", "grid-cols-12", "items-start");

  rerender(
    <BentoGrid label="Module figures" density="terminal">
      <BentoCard size="chart" title="Coverage" rows={4}>
        chart
      </BentoCard>
    </BentoGrid>,
  );
  expect(screen.getByRole("region", { name: "Module figures" })).toHaveClass(
    "grid",
    "grid-cols-12",
    "items-start",
  );
});

it("keeps chart headers level and reserves the corner only for expandable cards", () => {
  const { container } = render(
    <BentoGrid>
      <BentoCard size="chart" title="Rate sensitivity" expandable>
        <div id="module-slot-rate-sensitivity">
          <section className="cs-report-tile">
            <div>
              <h3>Rate sensitivity</h3>
              <button type="button">Figure</button>
              <button type="button">Table</button>
              <button type="button">View source</button>
            </div>
            <p>Rate ladder</p>
          </section>
        </div>
      </BentoCard>
      <BentoCard size="list" title="Floating-rate debt">
        <h3>Floating-rate debt</h3>
      </BentoCard>
    </BentoGrid>,
  );

  const chart = screen.getByRole("region", { name: "Rate sensitivity" });
  const list = screen.getByRole("region", { name: "Floating-rate debt" });
  for (const card of [chart, list]) {
    expect(card).toHaveClass("p-4");
    expect(card).not.toHaveClass("pt-11");
  }
  expect(chart).toHaveAttribute("data-bento-expandable");
  expect(list).not.toHaveAttribute("data-bento-expandable");
  expect(screen.getByRole("button", { name: "Expand Rate sensitivity" })).toHaveClass(
    "top-4",
    "right-4",
  );
  const css = readFileSync(
    path.resolve(import.meta.dirname, "../../styles/clean-sheet-report.css"),
    "utf8",
  );
  const clearance = css.match(/^\[data-bento-expandable\][^{]+(?=\{\s*@apply pr-10;)/m)?.[0];
  expect(clearance).toBeDefined();
  expect([...container.querySelectorAll(clearance ?? "")]).toEqual([
    screen.getByRole("heading", { name: "Rate sensitivity" }).parentElement,
  ]);
});

it("pairs list, chart and explicit six-column cards at the desktop breakpoint", () => {
  render(
    <BentoGrid>
      <BentoCard size="list" title="Refinancing paths">
        Paths
      </BentoCard>
      <BentoCard size="chart" title="Refinancing dates" expandable>
        Dates
      </BentoCard>
      <BentoCard size="table" span={6} title="Portfolio limits">
        Limits
      </BentoCard>
    </BentoGrid>,
  );

  for (const name of ["Refinancing paths", "Refinancing dates", "Portfolio limits"]) {
    const card = screen.getByRole("region", { name });
    expect(card).toHaveClass("col-span-12", "lg:col-span-6");
    expect(card).not.toHaveClass("col-span-8", "md:col-span-8", "min-[1280px]:col-span-6");
  }
  const chart = screen.getByRole("region", { name: "Refinancing dates" });
  fireEvent.click(screen.getByRole("button", { name: "Expand Refinancing dates" }));
  expect(chart).toHaveClass("col-span-12");
  expect(chart).not.toHaveClass("lg:col-span-6");
  fireEvent.click(screen.getByRole("button", { name: "Collapse Refinancing dates" }));
  expect(chart).toHaveClass("lg:col-span-6");
});
