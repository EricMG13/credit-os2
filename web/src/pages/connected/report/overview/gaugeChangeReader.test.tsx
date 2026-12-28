// C-S2-T: one change rule for the Overview strip and the module page's tiles.
import { readFileSync } from "node:fs";
import path from "node:path";
import { createElement, Fragment } from "react";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { foundationGauges } from "../leads/foundation/Gauges";
import { leadProps, markdownHandoff } from "../leads/lead.fixture";
import { OverviewCreditGauges } from "./OverviewCreditGauges";
import { rowProps } from "./rows.fixture";

const proof = readFileSync(
  path.resolve(import.meta.dirname, "../../../../../../proof/handoffs/CP-1.md"),
  "utf8",
);
const earlier = (period: string) => markdownHandoff("CP-1", proof.replaceAll("FY2023", period));

function tileOf(label: string) {
  const parent = screen.getByText(label).closest(".grid > *");
  if (!(parent instanceof HTMLElement)) throw new Error(`No tile for ${label}`);
  return parent;
}
const badges = (tile: HTMLElement) =>
  within(tile).queryAllByText(/\bvs\b|YoY|year on year|compared with/);

afterEach(cleanup);

describe("the change on a credit gauge", () => {
  it("is drawn on both pages for periods one year apart", () => {
    const entry = earlier("FY2023");
    render(<OverviewCreditGauges {...rowProps([entry])} />);
    const onOverview = badges(tileOf("Gross leverage")).map((node) => node.textContent);
    cleanup();
    render(createElement(Fragment, null, foundationGauges(leadProps(entry)).content));
    const onModule = badges(tileOf("Total leverage")).map((node) => node.textContent);
    expect(onModule).not.toEqual([]);
    expect(onOverview).toEqual(onModule);
  });

  it.each(["FY2022", "H1 2024"])("is drawn on neither page for a prior of %s", (period) => {
    const entry = earlier(period);
    render(<OverviewCreditGauges {...rowProps([entry])} />);
    for (const label of ["Gross leverage", "Net leverage", "Interest cover", "Liquidity"])
      expect(badges(tileOf(label))).toEqual([]);
    cleanup();
    render(createElement(Fragment, null, foundationGauges(leadProps(entry)).content));
    for (const label of ["Total leverage", "Net leverage", "Interest cover", "Cash"])
      expect(badges(tileOf(label))).toEqual([]);
  });

  it("compares dated periods only where their ends are a year apart", () => {
    const dated = (prior: string, latest: string) =>
      markdownHandoff(
        "CP-1",
        proof
          .replaceAll("| FY2023 |", `| FY2023 / ${prior} |`)
          .replaceAll("| FY2024 |", `| FY2024 / ${latest} |`),
      );
    const drawn = (entry: ReturnType<typeof dated>) => {
      render(<OverviewCreditGauges {...rowProps([entry])} />);
      const overview = badges(tileOf("Gross leverage")).length;
      cleanup();
      render(createElement(Fragment, null, foundationGauges(leadProps(entry)).content));
      const module = badges(tileOf("Total leverage")).length;
      cleanup();
      return [overview, module];
    };
    expect(drawn(dated("2023-09-30", "2024-12-31"))).toEqual([0, 0]);
    const [overview, module] = drawn(dated("2023-09-30", "2024-09-30"));
    expect(overview).toBeGreaterThan(0);
    expect(module).toBeGreaterThan(0);
  });

  it("reads a prior written with its x like the module page", () => {
    const entry = markdownHandoff(
      "CP-1",
      proof.replace("| gross leverage | FY2023 | 3.75 |", "| gross leverage | FY2023 | 3.75x |"),
    );
    render(<OverviewCreditGauges {...rowProps([entry])} />);
    const onOverview = badges(tileOf("Gross leverage")).map((node) => node.textContent);
    cleanup();
    render(createElement(Fragment, null, foundationGauges(leadProps(entry)).content));
    const onModule = badges(tileOf("Total leverage")).map((node) => node.textContent);
    expect(onModule).not.toEqual([]);
    expect(onOverview).toEqual(onModule);
  });
});
