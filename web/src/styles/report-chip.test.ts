import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const here = import.meta.dirname;
const css = readFileSync(path.join(here, "clean-sheet-report.css"), "utf8");
const library = readFileSync(
  path.join(here, "..", "pages", "connected", "ReportLibrary.tsx"),
  "utf8",
);

// S3-L3c-3: the report chip is 12 px (text-caption), so it takes the small-strong ink, not secondary.
it("sets the report chip's ink from the small-strong token", () => {
  const rule = /\.cs-report-chip\s*\{([^}]*)\}/.exec(css)?.[1] ?? "";
  expect(rule).toMatch(/color:\s*var\(--color-text-small-strong\)\s*;/);
  expect(rule).not.toMatch(/--cs-ink-secondary/);
  expect(rule).not.toMatch(/color:\s*#/);
});

it("draws the library's quiet chip with the small-strong ink and a caption size", () => {
  const chip = /const CHIP =\s*"([^"]*)"/.exec(library)?.[1] ?? "";
  const quiet = /const QUIET = "([^"]*)"/.exec(library)?.[1] ?? "";
  expect(chip).toContain("text-caption");
  expect(quiet).toContain("cs-report-chip");
  expect(quiet).toContain("text-text-small-strong");
  expect(quiet).not.toContain("text-text-secondary");
});
