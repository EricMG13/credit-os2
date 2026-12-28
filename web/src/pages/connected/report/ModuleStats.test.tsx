import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { CatalogueRun, OutputEntry } from "../publishedReport";
import { ModuleStats } from "./ModuleStats";

afterEach(cleanup);

const entry: OutputEntry = {
  selected: true,
  output: { id: "r/CP-1.md", module: "CP-1", label: "a", href: "", sha256: "a".repeat(64) },
  sections: [
    {
      heading: "Chart data: leverage",
      level: 3,
      line: 40,
      blocks: [
        {
          type: "table",
          line: 41,
          headers: ["Period", "Total debt / EBITDA", "Net debt / EBITDA"],
          rows: [{ line: 43, cells: ["FY2024", "6.53", "4.88"] }],
        },
      ],
    },
  ],
};

const catalogue = {
  id: "r",
  metrics: {
    leverage: {
      value: "6.53",
      unit: "x",
      period: "FY2024",
      prior: { value: "6.27", period: "FY2023" },
      change: "0.26",
    },
    net_leverage: {
      value: "4.88",
      unit: "x",
      period: "FY2024",
      prior: { value: "5.38", period: "FY2023" },
      change: "-0.50",
    },
  },
} as unknown as CatalogueRun;

const badge = (name: string) => {
  render(<ModuleStats entry={entry} catalogue={catalogue} folder="r" />);
  return within(screen.getByLabelText("Headline figures")).getByRole("img", { name });
};

// G-7: the change is one badge; its tone is its tint and its accessible name, no drawn word and no two-point mark.
it("draws a worse change as a worse badge", () => {
  const worse = badge("rose 0.26x, worse"); // G-7, C-S3-5: name carries direction and tone
  expect(worse).toHaveAttribute("data-tone", "worse");
  expect(worse.textContent).toBe("+0.26x");
});

it("draws a better change as a better badge", () => {
  const better = badge("fell 0.50x, better"); // G-7, C-S3-5
  expect(better).toHaveAttribute("data-tone", "better");
  expect(better.textContent).toBe("-0.50x");
});

it("draws no two-point mark and no better or worse word beside the figures", () => {
  render(<ModuleStats entry={entry} catalogue={catalogue} folder="r" />);
  const strip = screen.getByLabelText("Headline figures");
  expect(strip.querySelector("svg[role=img]")).toBeNull();
  expect(strip.textContent).not.toMatch(/better|worse/u);
});

it("retains the headline value and source when the comparison omits the prior figure", () => {
  const leverage = { ...catalogue.metrics.leverage, prior: { value: " ", period: "FY2023" } };
  render(
    <ModuleStats
      entry={entry}
      catalogue={{ ...catalogue, metrics: { ...catalogue.metrics, leverage } }}
      folder="r"
    />,
  );
  const card = screen.getByText("Gross leverage").closest("dt")?.parentElement;
  expect(card).toHaveTextContent("6.53x");
  expect(card).not.toHaveTextContent(/FY2023|0.26|worse/u);
  expect(card?.querySelector("[role=img]")).toBeNull(); // G-7: no badge without a prior
  expect(card?.querySelectorAll("a,button")).toHaveLength(1);
});

it.each(["+0.3", "(0.3)", "+1.2pp", "n/a"])(
  "draws no badge and no 'unchanged' for the unreadable change %s (G-7, L-1)",
  (change) => {
    const leverage = { ...catalogue.metrics.leverage, change };
    render(
      <ModuleStats
        entry={entry}
        catalogue={{ ...catalogue, metrics: { ...catalogue.metrics, leverage } }}
        folder="r"
      />,
    );
    const card = screen.getByText("Gross leverage").closest("dt")?.parentElement;
    expect(card?.querySelector("[role=img]")).toBeNull();
    expect(card).not.toHaveTextContent(/unchanged|better|worse/u);
  },
);
