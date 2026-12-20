import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AnalystMark } from "./AnalystMark";
import type { IssuerMark, RunMark } from "./api";

afterEach(cleanup);

const run = (over: Partial<RunMark> = {}): RunMark => ({
  kind: "recommendation",
  initials: "AA",
  name: "Analyst A",
  dashed: false,
  others: 0,
  latestRun: "P2",
  ...over,
});

const issuer = (over: Partial<IssuerMark> = {}): IssuerMark => ({
  kind: "recommendation",
  initials: "AB",
  name: "Analyst B",
  dashed: false,
  others: 0,
  has: true,
  needs: false,
  ...over,
});

describe("AnalystMark Order 1", () => {
  it("uses data-fill=filled for recommendation and data-fill=outline for note/reviewed", () => {
    const { rerender } = render(<AnalystMark mark={run({ differs: false })} />);
    const rec = screen.getByRole("img", { name: /Analyst A, Recommendation/u });
    expect(rec).toHaveAttribute("data-fill", "filled");
    expect(rec.querySelector("span")).toHaveClass("border-border-control", "bg-surface-inverse");
    expect(rec).toHaveAttribute("data-outline", "solid");
    expect(rec).toHaveTextContent("AA");
    expect(rec).not.toHaveAttribute("data-differs");
    expect(rec.querySelector("svg")).toBeNull();

    rerender(<AnalystMark mark={run({ kind: "note", initials: "AB", name: "Analyst B" })} />);
    expect(screen.getByRole("img", { name: /Analyst B, Note/u })).toHaveAttribute(
      "data-fill",
      "outline",
    );

    rerender(
      <AnalystMark mark={issuer({ kind: "reviewed", initials: "AA", name: "Analyst A" })} />,
    );
    expect(screen.getByRole("img", { name: /Analyst A, Reviewed/u })).toHaveAttribute(
      "data-fill",
      "outline",
    );
  });

  it("draws triangle, data-differs, and label text when differs is true", () => {
    render(<AnalystMark mark={issuer({ differs: true })} />);
    const mark = screen.getByRole("img", { name: /Analyst B, Recommendation/u });
    expect(mark).toHaveAttribute("data-fill", "filled");
    expect(mark).toHaveAttribute("data-differs", "true");
    const tri = mark.querySelector('[data-shape="triangle"]');
    expect(tri).not.toBeNull();
    expect(tri).toHaveAttribute("aria-hidden", "true");
    expect(mark.getAttribute("aria-label")).toContain("differs from the model");
    expect(mark.getAttribute("title")).toContain("differs from the model");
  });

  it("combines dashed, +n others, and triangle", () => {
    render(<AnalystMark mark={issuer({ dashed: true, others: 1, differs: true })} />);
    const mark = screen.getByRole("img", { name: /Analyst B, Recommendation/u });
    expect(mark).toHaveAttribute("data-outline", "dashed");
    expect(mark.querySelector("span")).toHaveClass("border-dashed", "border-border-control");
    expect(mark).toHaveAttribute("data-differs", "true");
    expect(mark).toHaveTextContent("AB+1");
    expect(within(mark).getByText("+1")).toBeVisible();
    expect(mark.querySelector('[data-shape="triangle"]')).not.toBeNull();
    const expected =
      "Analyst B, Recommendation, written on an earlier run, and 1 other analyst," +
      " differs from the model";
    expect(mark).toHaveAttribute("aria-label", expected);
    expect(mark).toHaveAttribute("title", expected);
  });

  it("omits triangle and data-differs when differs is absent and draws nothing for null", () => {
    const { container, rerender } = render(<AnalystMark mark={run()} />);
    const mark = screen.getByRole("img", { name: /Analyst A, Recommendation/u });
    expect(mark).not.toHaveAttribute("data-differs");
    expect(mark.querySelector('[data-shape="triangle"]')).toBeNull();
    expect(mark.getAttribute("aria-label")).not.toContain("differs from the model");
    rerender(<AnalystMark mark={issuer({ kind: null, initials: null, name: null })} />);
    expect(container).toBeEmptyDOMElement();
  });
});
