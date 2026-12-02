import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HeadlineFigures } from "./HeadlineFigures";
import type { CatalogueRun } from "./publishedReport";

const run = (metrics: CatalogueRun["metrics"]): CatalogueRun => ({
  id: "r",
  name: "r",
  issuer: "A",
  title: "",
  date: "2025-01-01",
  sector: "",
  period: "",
  metrics,
});

describe("headline year comparator", () => {
  it("draws sign, words and colour for each metric", () => {
    render(
      <HeadlineFigures
        catalogue={run({
          net_leverage: {
            value: "4.4",
            unit: "x",
            period: "FY2024",
            prior: { value: "4.2", period: "FY2023" },
            change: "0.2",
          },
          coverage: {
            value: "4.00",
            unit: "x",
            period: "FY2024",
            prior: { value: "4.50", period: "FY2023" },
            change: "-0.50",
          },
          cash: {
            value: "275",
            unit: "USD millions",
            period: "FY2024",
            prior: { value: "300", period: "FY2023" },
            change: "-25",
          },
          revenue: {
            value: "100",
            unit: "USD millions",
            period: "FY2024",
            prior: { value: "100", period: "FY2023" },
            change: "0",
          },
          leverage: { value: "5.0", unit: "x", period: "FY2024" },
        })}
      />,
    );
    // §1.1–1.2: YearChange gets only the prior period from this host, never guesses YoY.
    // G-7, C-S3-5: each change is a DeltaBadge named in words.
    const lev = screen.getByRole("img", { name: "rose 0.20x compared with FY23, worse" });
    expect(lev).toHaveAttribute("data-tone", "worse");
    expect(lev.textContent).toBe("+0.20x vs FY23");
    const cov = screen.getByRole("img", { name: "fell 0.50x compared with FY23, worse" });
    expect(cov).toHaveAttribute("data-tone", "worse");
    const cash = screen.getByRole("img", { name: "fell 8.3% compared with FY23" });
    expect(cash).toHaveAttribute("data-tone", "none");
    expect(cash.querySelector('[data-arrow="down"]')).not.toBeNull();
    expect(cash.querySelector("[data-shape]")).toBeNull();
    const flat = screen.getByRole("img", { name: "was unchanged, 0.0% compared with FY23" });
    expect(flat).toHaveAttribute("data-tone", "flat");
    expect(screen.getAllByText(/ vs /)).toHaveLength(4);
  });

  it("marks each tone with a visible word and a shape, once, never sr-only", () => {
    const metric = (change: string) => ({
      value: "4.4",
      unit: "x",
      period: "FY2024",
      prior: { value: "4.2", period: "FY2023" },
      change,
    });
    render(
      <HeadlineFigures
        catalogue={run({
          net_leverage: metric("0.2"),
          coverage: metric("0.2"),
          revenue: { ...metric("0"), unit: "USD millions" },
        })}
      />,
    );
    // G-7, C-S3-5: each change is one badge; the tone is its tint and its accessible name, never a drawn word or shape.
    const lev = screen.getByRole("img", { name: "rose 0.20x compared with FY23, worse" });
    const cov = screen.getByRole("img", { name: "rose 0.20x compared with FY23, better" });
    expect(lev).toHaveAttribute("data-tone", "worse");
    expect(cov).toHaveAttribute("data-tone", "better");
    for (const el of [lev, cov]) {
      expect(el.textContent).toBe("+0.20x vs FY23");
      expect(el.querySelector("[data-shape]")).toBeNull();
      expect(el.querySelector('[data-arrow="up"]')).not.toBeNull();
    }
    const flat = screen.getByRole("img", { name: "was unchanged, 0.0% compared with FY23" });
    expect(flat).toHaveAttribute("data-tone", "flat");
  });
});

describe("revenue and cash cards", () => {
  const figures = (change: string) => ({
    value: "2,250",
    unit: "USD millions",
    period: "FY2024",
    prior: { value: "2,100", period: "FY2023" },
    change,
  });

  it("judges revenue higher-is-better and leaves cash without a word or shape", () => {
    render(
      <HeadlineFigures
        catalogue={run({
          revenue: figures("150"),
          cash: { ...figures("-25"), value: "275" },
        })}
      />,
    );
    expect(screen.getByText("Revenue")).toBeVisible();
    expect(screen.getByText("$2,250m")).toBeVisible();
    // §1.2 displays money changes as growth. G-7: a badge, its tone in its name only.
    const revenue = screen.getByRole("img", { name: "rose 7.1% compared with FY23, better" });
    expect(revenue).toHaveAttribute("data-tone", "better");
    expect(revenue.textContent).toBe("+7.1% vs FY23");
    const cash = screen.getByRole("img", { name: "fell 1.2% compared with FY23" });
    expect(cash).toHaveAttribute("data-tone", "none");
    expect(cash.querySelector("[data-shape]")).toBeNull();
  });

  it("lists the cards in the owner's order", () => {
    render(
      <HeadlineFigures
        catalogue={run({
          cash: figures("1"),
          adjusted_ebitda: figures("1"),
          revenue: figures("1"),
        })}
      />,
    );
    // A figure the catalogue lacks keeps its place as a stated gap (C3-020) instead of dropping out.
    expect(screen.getAllByRole("term").map((el) => el.textContent)).toEqual([
      "Net leverage",
      "Gross leverage",
      "Interest coverage",
      "Revenue",
      "Adjusted EBITDA",
      "Cash",
    ]);
  });
});

it("draws no Undrawn facilities card even when the catalogue carries the figure", () => {
  render(
    <HeadlineFigures
      catalogue={run({
        net_leverage: { value: "4.4", unit: "x", period: "FY2024" },
        undrawn: { value: "100", unit: "USD millions", period: "FY2024" },
      })}
    />,
  );
  expect(screen.getByText("Net leverage")).toBeVisible();
  expect(screen.queryByText("Undrawn facilities")).toBeNull();
});

it("does not render YearChange for whitespace-only prior and renders neutral YearChange for negative net_leverage", () => {
  render(
    <HeadlineFigures
      catalogue={run({
        leverage: {
          value: "3.0",
          unit: "x",
          period: "FY2026",
          prior: { value: "  ", period: "FY2025" },
          change: "0.5",
        },
        net_leverage: {
          value: "-1.36",
          unit: "x",
          period: "FY2026",
          prior: { value: "-0.50", period: "FY2025" },
          change: "-0.86",
        },
      })}
    />,
  );
  // G-7, C-S3-5: the change is a badge named in words; no better or worse word and no shape for an unjudged change
  expect(screen.getAllByText(/vs FY25/)).toHaveLength(1);
  const netLevChange = screen.getByRole("img", { name: "fell 0.86x compared with FY25" });
  expect(netLevChange).toHaveAttribute("data-tone", "none");
  expect(netLevChange.textContent).not.toMatch(/better|worse/);
  expect(netLevChange.querySelector("[data-shape]")).toBeNull();
});
