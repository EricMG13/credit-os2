import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, expect, it } from "vitest";
import { BentoCard, BentoGrid, useBentoExpanded } from "./Bento";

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
      <BentoCard size="chart" title="Yield against maturity" expandable>
        <div id="module-slot-yield-against-maturity">
          <section className="cs-report-tile">
            <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
              <div className="flex min-w-48 flex-1 flex-col gap-1">
                <h3>Yield against maturity</h3>
              </div>
              <div className="ml-auto flex flex-none items-center gap-2">
                <button type="button">Figure</button>
                <button type="button">View source</button>
              </div>
            </div>
            <p>Yield scatter</p>
          </section>
        </div>
      </BentoCard>
      <BentoCard size="list" title="Floating-rate debt">
        <h3>Floating-rate debt</h3>
      </BentoCard>
    </BentoGrid>,
  );
  const chart = screen.getByRole("region", { name: "Yield against maturity" });
  const list = screen.getByRole("region", { name: "Floating-rate debt" });
  for (const card of [chart, list]) {
    expect(card).toHaveClass("p-4");
    expect(card).not.toHaveClass("pt-11");
  }
  expect(chart).toHaveAttribute("data-bento-expandable");
  expect(list).not.toHaveAttribute("data-bento-expandable");
  const expand = screen.getByRole("button", { name: "Expand Yield against maturity" });
  expect(expand).toHaveClass("top-4", "right-4");
  const css = readFileSync(
    path.resolve(import.meta.dirname, "../../styles/clean-sheet-report.css"),
    "utf8",
  );
  const titleWrap = screen.getByRole("heading", { name: "Yield against maturity" }).parentElement;
  const headerRow = titleWrap?.parentElement;
  const controlsWrap = headerRow?.lastElementChild;
  if (!titleWrap || !headerRow || !controlsWrap) throw new Error("Missing expandable header parts");
  const clearance = css.match(/^\[data-bento-expandable\][^{]+(?=\{\s*@apply pr-10;)/m)?.[0];
  expect(clearance).toBeDefined();
  expect([...container.querySelectorAll(clearance ?? "")]).toEqual([headerRow]);
  const rules = css.match(/^\[data-bento-expandable\][^{]+\{(?![^{}]*@apply)[^{}]+\}/gm) ?? [];
  const style = document.createElement("style");
  style.textContent = `.min-w-48 { min-width: 12rem; }\n${rules.join("\n")}`;
  container.appendChild(style);
  const titleStyle = getComputedStyle(titleWrap);
  const controlsStyle = getComputedStyle(controlsWrap);
  expect([titleStyle.minWidth, titleStyle.maxWidth]).toEqual(["0", "100%"]);
  expect([controlsStyle.minWidth, controlsStyle.flexWrap]).toEqual(["0", "wrap"]);
  const basis = css.match(/^\[data-bento-expandable\][^{]+(?=\{\s*flex-basis: min\(12rem)/m)?.[0];
  expect(basis ? [...container.querySelectorAll(basis)] : []).toEqual([titleWrap]);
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

function ExpandedReadout() {
  return <span data-testid="bento-expanded">{String(useBentoExpanded())}</span>;
}

it("provides BentoExpandedContext to chart card children and defaults to false outside", () => {
  render(
    <>
      <ExpandedReadout />
      <BentoGrid>
        <BentoCard size="chart" title="Leverage path" expandable>
          <ExpandedReadout />
        </BentoCard>
        <BentoCard size="metric" title="Net leverage" expandable>
          <ExpandedReadout />
        </BentoCard>
      </BentoGrid>
    </>,
  );
  const readouts = screen.getAllByTestId("bento-expanded");
  expect(readouts.map((el) => el.textContent)).toEqual(["false", "false", "false"]);
  fireEvent.click(screen.getByRole("button", { name: "Expand Leverage path" }));
  expect(readouts.map((el) => el.textContent)).toEqual(["false", "true", "false"]);
  fireEvent.click(screen.getByRole("button", { name: "Collapse Leverage path" }));
  expect(readouts.map((el) => el.textContent)).toEqual(["false", "false", "false"]);
});
