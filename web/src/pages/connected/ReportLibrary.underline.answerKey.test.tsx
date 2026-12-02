import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";
import type { PublishedRun, Snapshot } from "./publishedReport";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const run = {
  folder: "acme",
  issuer: "Acme",
  asOf: "2026-11-16",
  period: "FY2026",
  pathway: "credit_snapshot",
  modules: {},
  evidence: { sources: [], unused: [], unrecorded: [], handoffs: [], downloads: [], zip: null },
} as unknown as PublishedRun;
const snapshot = {
  catalogue: {
    real: [
      {
        id: "acme",
        name: "Acme",
        issuer: "Acme",
        title: "",
        date: "",
        period: "FY2026",
        sector: "",
        metrics: {},
      },
    ],
  },
  workspace: { runs: { acmeKey: run }, outputs: {}, handoffs: {}, models: [] },
  chips: {},
} as unknown as Snapshot;

// S2 answer key T14 (O-25, REVISED G-27): the current tab's underline is pastel-blue-ink, not
// saturated action blue and not text-primary.
async function nav() {
  window.history.replaceState(null, "", "/#modules");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(snapshot)));
  render(<ReportReader id="acme" mode="synthetic" />);
  const bar = await screen.findByRole("navigation", { name: "Report sections" });
  return within(bar);
}

it("underlines the current tab in pastel-blue-ink", async () => {
  const bar = await nav();
  const current = bar.getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page");
  expect(current).toHaveLength(1);
  expect(current[0]?.classList.contains("border-pastel-blue-ink")).toBe(true);
  expect(current[0]?.classList.contains("border-action")).toBe(false);
  expect(current[0]?.classList.contains("border-text-primary")).toBe(false);
});
