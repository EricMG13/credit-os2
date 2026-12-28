import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { splitClaim } from "./narrativeModel";
import { ShapedNarrative } from "./ShapedNarrative";

afterEach(cleanup);

describe("ShapedNarrative", () => {
  it("promotes an explicit lead above the body, renders .cs-narrative-body, and converts module codes", () => {
    const { container } = render(
      <ShapedNarrative
        lead="Margin resilience underpins CP-1 trends"
        body="EBITDA margin held at **36.2%** on pricing discipline in CP-2."
        evidenceHref="#evidence/run-1~hash-1"
      />,
    );

    expect(
      screen.getByText("Margin resilience underpins Financial foundation trends"),
    ).toBeVisible();
    const body = container.querySelector("p.cs-narrative-body");
    expect(body).not.toBeNull();
    expect(body?.textContent).toBe(
      "EBITDA margin held at 36.2% on pricing discipline in Fundamental credit.",
    );
    expect(body?.querySelector("strong")?.textContent).toBe("36.2%");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shapes bold-clause and multi-sentence paragraphs without dropping words", () => {
    const { rerender } = render(
      <ShapedNarrative
        body="**Net leverage**—rose to 2.90x after the acquisition."
        evidenceHref="#evidence/run-1~hash-2"
      />,
    );
    expect(screen.getByText("Net leverage—")).toBeVisible();
    expect(screen.getByText("rose to 2.90x after the acquisition.")).toBeVisible();

    rerender(
      <ShapedNarrative
        body="Revenue grew 6.4% to $3,225m in FY25. Cash conversion remained strong at 84% across core segments."
        evidenceHref="#evidence/run-1~hash-3"
      />,
    );
    expect(screen.getByText("Revenue grew 6.4% to $3,225m in FY25.")).toBeVisible();
    expect(
      screen.getByText("Cash conversion remained strong at 84% across core segments."),
    ).toBeVisible();
  });

  it("evaluates containsReference before splitClaim so cited text never leaks", () => {
    const cases = [
      "**Key claim:** See annual_report.pdf p. 44 for full debt schedule.",
      "Covenant headroom tightened (CP-4-GAP-01). Further notes follow.",
      `Verified against digest ${"a".repeat(64)} in the source filing.`,
      "Retained from prior run 20261208-001144-01 without changes.",
      "Leverage per T4.18 is 4.2x.",
      "Leverage per **T4.18** is 4.2x.",
      "June debt is known; T4.9 retains the missing ratios.",
      "Cover is thin [see T2DS.6].",
      "Calculated C05 from carrying debt 24880.",
      "Calculated `C05` from carrying debt 24880.",
      "CP-PARSE failed to parse the debt table.",
    ];

    for (const citedBody of cases) {
      const { container } = render(
        <ShapedNarrative
          lead="Clean headline should stay hidden when body cites a source"
          body={citedBody}
          evidenceHref="#evidence/cited-1"
        />,
      );
      const link = screen.getByRole("link", { name: /Read this passage in Evidence/i });
      expect(link).toHaveAttribute("href", "#evidence/cited-1");
      expect(container.textContent).not.toContain("annual_report.pdf");
      expect(container.textContent).not.toContain("CP-4-GAP-01");
      expect(container.textContent).not.toContain("a".repeat(32));
      expect(container.textContent).not.toContain("20261208-001144-01");
      expect(container.textContent).not.toContain("T4.18");
      expect(container.textContent).not.toContain("T4.9");
      expect(container.textContent).not.toContain("T2DS.6");
      expect(container.textContent).not.toContain("C05");
      expect(container.textContent).not.toContain("CP-PARSE");
      expect(container.textContent).not.toContain("Clean headline should stay hidden");
      cleanup();
    }
  });

  it("strips inline markers before splitClaim and links citation-only bodies to Evidence", () => {
    const { container, rerender } = render(
      <ShapedNarrative
        lead="Cover [E1] outlook"
        body="Cover is thin [E3] and falling."
        evidenceHref="#evidence/inline-1"
      />,
    );
    expect(screen.getByText("Cover outlook")).toBeVisible();
    expect(screen.getByText("Cover is thin and falling.")).toBeVisible();
    expect(container.textContent).not.toMatch(/\[E\d+\]/);

    rerender(
      <ShapedNarrative
        body="**Cover:** is thin 【12†L5-L9】 and falling."
        evidenceHref="#evidence/inline-2"
      />,
    );
    expect(screen.getByText("Cover:")).toBeVisible();
    expect(screen.getByText("is thin and falling.")).toBeVisible();
    expect(container.textContent).not.toContain("12†L5-L9");

    rerender(
      <ShapedNarrative lead="Clean lead" body="[E3]" evidenceHref="#evidence/inline-only" />,
    );
    expect(screen.getByRole("link", { name: /Read this passage in Evidence/i })).toHaveAttribute(
      "href",
      "#evidence/inline-only",
    );
    expect(container.textContent).not.toContain("Clean lead");
    expect(container.textContent).not.toContain("[E3]");
  });

  it("drops a cited lead while keeping clean body, and falls back to Evidence link when empty", () => {
    const { container, rerender } = render(
      <ShapedNarrative
        lead="See indenture_2033.pdf clause 4.09"
        body="Total debt remained flat at $2,400m."
        evidenceHref="#evidence/lead-cited"
      />,
    );
    expect(container.textContent).not.toContain("indenture_2033.pdf");
    expect(screen.getByText("Total debt remained flat at $2,400m.")).toBeVisible();

    for (const badLead of [
      "Coverage per T4.18",
      "Calculated C05 from debt",
      "CP-PARSE coverage check",
    ]) {
      rerender(
        <ShapedNarrative
          lead={badLead}
          body="Cover holds at 3.1x."
          evidenceHref="#evidence/lead-unread-id"
        />,
      );
      expect(container.textContent).not.toContain(badLead);
      expect(screen.getByText("Cover holds at 3.1x.")).toBeVisible();
    }

    rerender(
      <ShapedNarrative body="   " lead="See credit_agreement.pdf" evidenceHref="#evidence/empty" />,
    );
    expect(screen.getByRole("link", { name: /Read this passage in Evidence/i })).toHaveAttribute(
      "href",
      "#evidence/empty",
    );

    rerender(
      <ShapedNarrative body="" lead="Clean standalone lead" evidenceHref="#evidence/lead-only" />,
    );
    expect(screen.getByText("Clean standalone lead")).toBeVisible();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("applies 3-line and 2-line clamp guardrails in jsdom fallback and toggles More / Less", () => {
    const body230 = `${"Revenue and cash flow remained resilient across core industrial end markets. ".repeat(3)}Steady pricing supported margins.`;
    const { container, rerender } = render(
      <ShapedNarrative lead="Long body guardrail" body={body230} evidenceHref="#evidence/long-3" />,
    );

    const p3 = container.querySelector("p.cs-narrative-body");
    expect(p3).toHaveClass("line-clamp-3");
    const more = screen.getByRole("button", { name: "More" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    expect(more).toHaveClass("inline-flex", "min-h-8", "items-center");

    fireEvent.click(more);
    expect(p3).not.toHaveClass("line-clamp-3");
    const less = screen.getByRole("button", { name: "Less" });
    expect(less).toHaveAttribute("aria-expanded", "true");

    fireEvent.click(less);
    expect(p3).toHaveClass("line-clamp-3");

    const body165 =
      "Aftermarket revenue expanded cleanly across North America and Europe while capital spending moderated from prior year peak levels across all primary manufacturing sites.";
    rerender(
      <ShapedNarrative
        lead="Two-line preview"
        body={body165}
        clamp={2}
        evidenceHref="#evidence/long-2"
      />,
    );
    const p2 = container.querySelector("p.cs-narrative-body");
    expect(p2).toHaveClass("line-clamp-2");
    expect(screen.getByRole("button", { name: "More" })).toHaveAttribute("aria-expanded", "false");
  });

  it("detects layout overflow via element height + ResizeObserver and preserves Less when expanded", () => {
    const origClient = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight");
    const origScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollHeight");
    let expandedHeight = false;
    Object.defineProperty(HTMLElement.prototype, "clientHeight", {
      configurable: true,
      get() {
        return expandedHeight ? 144 : 72;
      },
    });
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", {
      configurable: true,
      get() {
        return 144;
      },
    });

    try {
      const { container } = render(
        <ShapedNarrative
          lead="Measured overflow"
          body="Short plain length that overflows in narrow layout."
          evidenceHref="#evidence/layout-overflow"
        />,
      );
      const p = container.querySelector("p.cs-narrative-body");
      expect(p).toHaveClass("line-clamp-3");
      const more = screen.getByRole("button", { name: "More" });
      expandedHeight = true;
      fireEvent.click(more);
      expect(p).not.toHaveClass("line-clamp-3");
      expect(screen.getByRole("button", { name: "Less" })).toHaveAttribute("aria-expanded", "true");
    } finally {
      if (origClient) Object.defineProperty(HTMLElement.prototype, "clientHeight", origClient);
      else delete (HTMLElement.prototype as { clientHeight?: number }).clientHeight;
      if (origScroll) Object.defineProperty(HTMLElement.prototype, "scrollHeight", origScroll);
      else delete (HTMLElement.prototype as { scrollHeight?: number }).scrollHeight;
    }
  });

  it("renders an already-clamped short body without changing classes while measuring", () => {
    const add = vi.spyOn(DOMTokenList.prototype, "add");
    try {
      const { container } = render(
        <ShapedNarrative
          lead="Short finding"
          body="Liquidity covered the next maturity."
          evidenceHref="#evidence/short-body"
        />,
      );
      expect(container.querySelector("p.cs-narrative-body")).toHaveClass(
        "line-clamp-3",
        "print:line-clamp-none",
      );
      expect(add).not.toHaveBeenCalledWith("line-clamp-3");
      expect(screen.queryByRole("button", { name: "More" })).toBeNull();
    } finally {
      add.mockRestore();
    }
  });

  it("never clamps or renders More/Less when clamp is false", () => {
    const veryLong = "Credit quality held steady across every operating division. ".repeat(12);
    const { container } = render(
      <ShapedNarrative
        lead="Open call"
        body={veryLong}
        clamp={false}
        evidenceHref="#evidence/unclamped"
      />,
    );
    const p = container.querySelector("p.cs-narrative-body");
    expect(p).not.toHaveClass("line-clamp-2");
    expect(p).not.toHaveClass("line-clamp-3");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("keeps quoted single-letter initials and backticked inline code spans intact in splitClaim", () => {
    const quoted = '"J. Smith guided to 2.4x leverage." Management reiterated FY26 targets.';
    expect(splitClaim(quoted)).toEqual({
      headline: '"J. Smith guided to 2.4x leverage."',
      body: "Management reiterated FY26 targets.",
      source: "sentence",
    });

    const coded = "Field `net. Income` rose 14% YoY. Margin expanded 120 bps on mix.";
    expect(splitClaim(coded)).toEqual({
      headline: "Field `net. Income` rose 14% YoY.",
      body: "Margin expanded 120 bps on mix.",
      source: "sentence",
    });
  });
  it("keeps a negative figure's sign in the body after an opening bold label", () => {
    for (const [raw, figure] of [
      ["**Free cash flow** -$45m in FY25 after working capital outflows.", "-$45m"],
      ["**EBITDA margin** -120bps versus the prior year on mix.", "-120bps"],
      ["**Free cash flow** \u2013$45m in FY25 after working capital outflows.", "\u2013$45m"],
      ["**Free cash flow** -(45)m in FY25 after working capital outflows.", "-(45)m"],
    ] as const) {
      const split = splitClaim(raw);
      expect(split.source).toBe("bold");
      expect(split.headline).toBe(raw.slice(0, raw.indexOf("**", 2) + 2).replaceAll("**", ""));
      expect(split.body.startsWith(figure)).toBe(true);
    }
    expect(splitClaim("**Free cash flow** - improved on lower capex through FY25.")).toEqual({
      headline: "Free cash flow",
      body: "improved on lower capex through FY25.",
      source: "bold",
    });
  });
});
