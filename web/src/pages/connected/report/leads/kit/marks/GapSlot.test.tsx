import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { GapPattern } from "./GapPattern";
import { GapSlot } from "./GapSlot";

afterEach(cleanup);

describe("GapPattern and GapSlot", () => {
  it("renders the diagonal hatch pattern with the given id and geometry", () => {
    const { container } = render(
      <svg>
        <defs>
          <GapPattern id="gap-test" />
        </defs>
      </svg>,
    );
    const pattern = container.querySelector("pattern#gap-test");
    expect(pattern).not.toBeNull();
    expect(pattern).toHaveAttribute("width", "6");
    expect(pattern).toHaveAttribute("height", "6");
    expect(pattern).toHaveAttribute("patternUnits", "userSpaceOnUse");
    expect(pattern).toHaveAttribute("patternTransform", "rotate(45)");
    expect(pattern?.querySelector("rect")).not.toBeNull();
    expect(pattern?.querySelector("line")).not.toBeNull();
  });

  it("fills standalone GapSlot marks with url(#...) referencing the rendered pattern id", () => {
    const { container } = render(
      <svg>
        <GapSlot x={0} y={0} width={80} height={24} reason="Not stated" />
      </svg>,
    );
    const pattern = container.querySelector("pattern");
    const rect = container.querySelector("g[data-gap] > rect");
    expect(pattern).not.toBeNull();
    expect(rect).not.toBeNull();
    const id = pattern?.getAttribute("id");
    expect(id).toBeTruthy();
    expect(rect).toHaveAttribute("fill", `url(#${id ?? ""})`);
  });

  it("keeps GapSlot and GapPattern free of report-shell imports", () => {
    const files = ["GapSlot.tsx", "GapPattern.tsx"] as const;
    for (const file of files) {
      const source = readFileSync(join(import.meta.dirname, file), "utf8");
      expect(source, file).not.toMatch(
        /\b(?:from|import)\s*\(?\s*["'][^"']*(?:figureParts|PublishedTrace|ReportContent)/,
      );
    }
  });
});
