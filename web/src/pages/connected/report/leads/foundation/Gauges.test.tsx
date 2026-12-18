// Expected values are worked by hand from proof/handoffs/CP-1.md (Northbridge): total debt / EBITDA 3.75 -> 2.80
// is -0.95x, net 3.00 -> 2.25 is -0.75x, cover 3.20 -> 4.00 is +0.80x, cash 300 -> 275 is -8.3%.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { renderModulePage } from "../../answerKey.fixture";
import type { OutputEntry } from "../../../publishedReport";
import { leadProps } from "../lead.fixture";
import { proofHandoff } from "../proof.fixture";
import { entry, section, table } from "../../overview/rows.fixture";
import { foundationGaugeReading, foundationGauges } from "./Gauges";
import { entryOfKind, heldKinds } from "./periodKind";

afterEach(cleanup);

function strip() {
  return render(foundationGauges(leadProps(proofHandoff("CP-1"))).content);
}

function tileOf(label: string): HTMLElement {
  const tile = screen.getByText(label).closest<HTMLElement>("div.bg-surface-card");
  if (!tile) throw new Error(`no tile for ${label}`);
  return tile;
}

it.each([
  ["Total leverage", "2.80x", "–0.95x YoY", "better", "down"],
  ["Net leverage", "2.25x", "–0.75x YoY", "better", "down"],
  ["Interest cover", "4.00x", "+0.80x YoY", "better", "up"],
  ["Cash", "$275m", "–8.3% YoY", "none", "down"],
])("%s draws %s in its FY24 tile with the badge %s", (label, value, badge, tone, arrow) => {
  strip();
  const tile = tileOf(label);
  expect(tile).toHaveTextContent(value);
  expect(tile).toHaveTextContent("FY24");
  const root = screen.getByText(badge).closest<HTMLElement>("[data-tone]");
  expect(root).toHaveAttribute("data-tone", tone);
  expect(root?.querySelector("[data-arrow]")).toHaveAttribute("data-arrow", arrow);
  expect(tile.contains(root)).toBe(true);
});

it("tints the sourced foundation gauge alone", () => {
  const handoff = proofHandoff("CP-1");
  handoff.output.sha256 = "a".repeat(64);
  renderModulePage("CP-1", "Financial foundation", handoff);
  const leverage = tileOf("Total leverage");
  const source = within(leverage).getByRole("button", { name: /^Sources/ });
  fireEvent.click(source);
  expect([...document.querySelectorAll('[data-trace-item]:has([aria-expanded="true"])')]).toEqual([
    leverage,
  ]);
});

it("draws no retired wording and no tint", () => {
  const { container } = strip();
  expect(container.textContent).not.toMatch(/up, better|down, worse|Warm|Hot/);
});

it("marks by the desk's bands where the report carries them", () => {
  const props = leadProps(proofHandoff("CP-1"));
  const creditBands = { leverage: [2, 2.5], cover: [5, 4.5] };
  render(foundationGauges({ ...props, snapshot: { ...props.snapshot, creditBands } }).content);
  const band = (label: string) =>
    tileOf(label).querySelector("[data-temperature]")?.getAttribute("data-band");
  expect(band("Total leverage")).toBe("2.5x and above: hot band");
  expect(band("Interest cover")).toBe("below 4.5x: hot band");
});

const sp = (s: string) => s.split("|");
const sec = (heading: string, line: number, headers: string, rows: string[]) =>
  section(heading, line, table(line + 1, sp(headers), rows.map(sp)));

describe("Credit Gauges period-kind routing and interim 9M isolation (C-06)", () => {
  const mixedAlsnShape = (includeFyCash: boolean): OutputEntry => {
    const covRows = [
      "gross leverage|LTM Q3-2026|2.60|x|Reported",
      "net leverage|LTM Q3-2026|2.10|x|Reported",
      "interest cover|LTM Q3-2026|6.20|x|Reported",
      ...(includeFyCash ? ["cash|FY2025|580|US$m|BS"] : []),
      "cash|9M-26|497|US$m|BS",
    ];
    const liqRows = includeFyCash
      ? ["FY2024|400|150|US$m|BS", "FY2025|580|150|US$m|BS", "9M-26|497|150|US$m|BS"]
      : ["9M-26|497|150|US$m|BS"];
    return entry(
      "CP-1",
      [],
      [
        sec("Coverage data", 10, "Field|Period|Value|Unit|Basis", covRows),
        sec(
          "Chart data: liquidity",
          20,
          "Period|Cash|Undrawn committed facilities|Reporting unit|Basis and limitation",
          liqRows,
        ),
        sec("T4.10 KPI dashboard", 30, "KPI Category|Metric Name|FY2024|FY2025|9M 2026", [
          "Margin|EBITDA margin|34.0%|35.5%|36.0%",
        ]),
      ],
    );
  };

  it("picks the richest reported period kind first (LTM over partial FY), keeps 9M cash out of FY, and routes 9M to interim Quarter", () => {
    renderModulePage("CP-1", "Financial foundation", mixedAlsnShape(true));
    const chip = (name: string) => screen.getByRole("radio", { name });

    expect(chip("LTM")).toHaveAttribute("aria-checked", "true");
    expect(chip("FY")).toHaveAttribute("aria-checked", "false");
    expect(chip("Quarter")).toHaveAttribute("aria-checked", "false");

    const gauges = () => screen.getByRole("region", { name: "Credit gauges" }).textContent;
    expect(gauges()).toContain("2.60x");
    expect(gauges()).toContain("LTM Q3-26");
    expect(gauges()).not.toContain("$497m");

    fireEvent.click(chip("FY"));
    expect(gauges()).toContain("$580m");
    expect(gauges()).toContain("FY25");
    expect(gauges()).not.toContain("9M-26");
    expect(gauges()).not.toContain("$497m");
    const marginsFy = screen.getByRole("region", { name: "Margins and KPIs" }).textContent;
    expect(marginsFy).toContain("35.5%");
    expect(marginsFy).toContain("+150bps YoY");
    expect(marginsFy).not.toContain("36.0%");

    fireEvent.click(chip("Quarter"));
    expect(gauges()).toContain("$497m");
    expect(gauges()).toContain("9M-26");
    const marginsQ = screen.getByRole("region", { name: "Margins and KPIs" }).textContent;
    expect(marginsQ).toContain("36.0%");
    expect(marginsQ).toContain("9M-26");
  });

  it("when FY has leverage and cover but only 9M supplies Cash, keeps FY active without mis-bucketing 9M Cash into FY", () => {
    const partialCashEntry = entry(
      "CP-1",
      [],
      [
        sec("Coverage data", 10, "Field|Period|Value|Unit|Basis", [
          "gross leverage|FY2024|2.40|x|Reported",
          "gross leverage|FY2025|2.15|x|Reported",
          "net leverage|FY2024|2.00|x|Reported",
          "net leverage|FY2025|1.75|x|Reported",
          "interest cover|FY2024|5.10|x|Reported",
          "interest cover|FY2025|5.80|x|Reported",
          "cash|9M-26|497|US$m|BS",
        ]),
        sec(
          "Chart data: liquidity",
          20,
          "Period|Cash|Undrawn committed facilities|Reporting unit|Basis and limitation",
          ["9M-26|497|150|US$m|BS"],
        ),
      ],
    );

    renderModulePage("CP-1", "Financial foundation", partialCashEntry);
    const chip = (name: string) => screen.getByRole("radio", { name });
    expect(chip("FY")).toHaveAttribute("aria-checked", "true");

    const gauges = () => screen.getByRole("region", { name: "Credit gauges" }).textContent;
    expect(gauges()).toContain("2.15x");
    expect(gauges()).not.toContain("$497m");
    expect(gauges()).not.toContain("9M-26");

    fireEvent.click(chip("Quarter"));
    expect(gauges()).toContain("$497m");
    expect(gauges()).toContain("9M-26");
  });

  it("heldKinds and entryOfKind keep FY and 9M isolated even when only Coverage data supplies 9M", () => {
    const onlyCoverageNineM = entry(
      "CP-1",
      [],
      [
        sec("Coverage data", 10, "Field|Period|Value|Unit|Basis", [
          "cash|FY2025|580|US$m|BS",
          "cash|9M-26|497|US$m|BS",
        ]),
      ],
    );
    expect(heldKinds(onlyCoverageNineM)).toEqual(["FY", "Quarter"]);
    const fyOnly = entryOfKind(onlyCoverageNineM, "FY");
    expect(foundationGaugeReading(fyOnly, "cash").latest?.period).toBe("FY2025");
    const qOnly = entryOfKind(onlyCoverageNineM, "Quarter");
    expect(foundationGaugeReading(qOnly, "cash").latest?.period).toBe("9M-26");
  });
});

it("U15-03 gives one collected gauge the row and keeps zero distinct across period kinds", () => {
  const sparse = entry(
    "CP-1",
    [],
    [
      sec("Coverage data", 10, "Field|Period|Value|Unit|Basis", [
        "cash|FY2024 / 2024-09-30|0|US$m|Reported basis",
        "net leverage|FY2024 / 2024-09-30|Not supplied: cash unavailable.|x|Reported basis",
        "cash|9M-26|497|US$m|BS",
      ]),
    ],
  );
  renderModulePage("CP-1", "Financial foundation", sparse);
  const gauges = () => within(screen.getByRole("region", { name: "Credit gauges" }));
  const fy = screen.getByRole("radio", { name: "FY" });
  const quarter = screen.getByRole("radio", { name: "Quarter" });
  expect(fy).toHaveAttribute("aria-checked", "true");
  expect(gauges().getByText("$0m", { exact: true })).toBeVisible();
  expect(gauges().getByText("FY24 · Reported", { exact: true })).toBeVisible();
  expect(gauges().queryByText("Net leverage", { exact: true })).toBeNull();
  expect(gauges().queryByText("$497m", { exact: true })).toBeNull();
  const cash = tileOf("Cash");
  expect
    .soft(cash.parentElement, "the sole Cash tile must not occupy one of four tracks")
    .not.toHaveClass("grid-cols-4");

  fireEvent.click(quarter);
  expect(quarter).toHaveAttribute("aria-checked", "true");
  expect(gauges().getByText("$497m", { exact: true })).toBeVisible();
  expect(gauges().getByText("9M-26", { exact: true })).toBeVisible();
  expect(gauges().queryByText("$0m", { exact: true })).toBeNull();
});
