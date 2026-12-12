import { cleanup, render, screen } from "@testing-library/react";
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

it("gives the report section nav the report-nav class the sliding underline keys on", async () => {
  window.history.replaceState(null, "", "/#modules");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(snapshot)));
  render(<ReportReader id="acme" mode="synthetic" />);
  const bar = await screen.findByRole("navigation", { name: "Report sections" });
  expect(bar.classList.contains("report-nav")).toBe(true);
});
