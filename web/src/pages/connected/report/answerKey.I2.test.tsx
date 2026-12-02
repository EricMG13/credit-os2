// Answer key S3, coordinator item C-S2-I2 (lead-less prose, C-O20 and C-S2-18 revised): in a
// module section, a paragraph with no `Lead:` line is drawn in full, never behind a control named
// by its section heading; "Read more" appears only on a paragraph with a `Lead:` line, whose lead
// is always visible (G-4). The implementer does not edit this file.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunContext } from "../../library/parts/RunContext";
import { FindingParagraph } from "../ReportContent";

afterEach(cleanup);

const block = (text: string) => ({ type: "text" as const, line: 12, end: 13, text });

const draw = (text: string) =>
  render(
    <RunContext.Provider value={{ traces: {}, open: vi.fn() }}>
      <FindingParagraph block={block(text)} trace={null} href="#evidence" disclosure="Liquidity" />
    </RunContext.Provider>,
  );

describe("C-S2-I2 a lead-less paragraph in a module section", () => {
  it("is drawn in full without a click", () => {
    draw("Cash covers two years of maturities.");
    expect(screen.getByText("Cash covers two years of maturities.")).toBeVisible();
  });

  it("sits behind no control named by its section heading", () => {
    const { container } = draw("Cash covers two years of maturities.");
    expect(container.querySelector("details")).toBeNull();
    expect(screen.queryByText("Liquidity")).toBeNull();
    expect(screen.queryByRole("button", { name: /Liquidity/ })).toBeNull();
  });

  it("has no Read more", () => {
    draw("Cash covers two years of maturities.");
    expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  });
});

describe("C-S2-I2 a paragraph with a Lead line", () => {
  const led = "Lead: Liquidity holds\nCash covers two years of maturities.";

  it("shows its lead, and Read more opens the paragraph", () => {
    draw(led);
    expect(screen.getByText("Liquidity holds")).toBeVisible();
    expect(screen.queryByText("Cash covers two years of maturities.")).not.toBeVisible();
    const more = screen.getByRole("button", { name: "Read more" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(more);
    expect(more).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Cash covers two years of maturities.")).toBeVisible();
  });
});
