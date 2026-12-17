/**
 * Audit S1.4 (E-LB-04, D146), answer key SPEC-targets.md `### LB-024`.
 * Expected texts are literals written from the SPEC, not from the code.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";

const entry = (id: string, name: string) => ({
  id,
  name,
  issuer: name,
  title: "Full credit assessment",
  date: "2025-03-31",
  period: "FY24",
  metrics: {},
});

const run = (folder: string, extra: object) => ({
  folder,
  issuerKey: folder,
  pathway: "full_credit_assessment",
  publishedAt: "2025-04-01T00:00:00Z",
  ...extra,
});

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        Response.json({
          catalogue: {
            real: [
              entry("a", "Alpha Verified"),
              entry("b", "Foxtrot Unver"),
              entry("c", "Hotel Scope"),
              entry("d", "India Part"),
            ],
          },
          workspace: {
            runs: {
              a: run("a", {
                pathway: "credit_snapshot",
                publicationVerified: true,
                assessmentScope: "standard",
                lead: {
                  module: "CP-2",
                  output: "a/CP-2.md",
                  sha256: "a".repeat(64),
                  line: 1,
                  text: "Stable.",
                },
              }),
              b: run("b", { publicationVerified: false }),
              c: run("c", { publicationVerified: true, assessmentScope: "unverified" }),
              d: run("d", { publicationVerified: true, assessmentScope: "partial" }),
            },
          },
          rv: { desk: "not configured", issuers: {} },
        }),
      ),
    ),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const chipOf = (row: HTMLElement, word: string) => within(row).getByText(word);

it("E-LB-04: Unverified uses amber partial style and Delivered omits its pill", async () => {
  render(<ReportLibrary />);
  fireEvent.click(await screen.findByRole("button", { name: "Status & schedule" }));
  const box = screen.getByRole("region", { name: "Library" });
  const rowOf = (name: string) => within(box).getByText(name).closest("tr") as HTMLElement;
  const partial = chipOf(rowOf("India Part"), "Partial");
  for (const name of ["Foxtrot Unver", "Hotel Scope"]) {
    const row = rowOf(name);
    expect(within(row).queryByText("Delivered")).toBeNull();
    const chip = chipOf(row, "Unverified");
    expect(chip.className).toBe(partial.className);
  }
  expect(within(rowOf("Alpha Verified")).queryByText("Delivered")).toBeNull();
});

it("uses the amber run-state tone for Partial and omits Delivered pills", async () => {
  render(<ReportLibrary />);
  fireEvent.click(await screen.findByRole("button", { name: "Status & schedule" }));
  const box = screen.getByRole("region", { name: "Library" });
  const alpha = within(box).getByText("Alpha Verified").closest("tr") as HTMLElement;
  expect(within(alpha).queryByText("Delivered")).toBeNull();
  const india = within(box).getByText("India Part").closest("tr") as HTMLElement;
  expect(chipOf(india, "Partial").closest("[data-role]")).toHaveAttribute("data-role", "amber");
});
