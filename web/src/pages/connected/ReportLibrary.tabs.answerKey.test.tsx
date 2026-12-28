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

async function nav() {
  window.history.replaceState(null, "", "/#modules");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(snapshot)));
  render(<ReportReader id="acme" mode="synthetic" />);
  const bar = await screen.findByRole("navigation", { name: "Report sections" });
  return within(bar);
}

it("names the sections without numbers", async () => {
  const bar = await nav();
  for (const name of ["Overview", "Changes", "News", "Modules", "Forecast", "Evidence", "Calendar"])
    expect(bar.getByRole("link", { name })).toBeInTheDocument();
  for (const link of bar.getAllByRole("link")) {
    expect(link.textContent).not.toMatch(/\d/);
    expect(link.getAttribute("aria-label") ?? "").not.toMatch(/\d/);
  }
});

it("marks the current tab with an underline only", async () => {
  const bar = await nav();
  const current = bar.getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page");
  expect(current).toHaveLength(1);
  expect(current[0]).toHaveTextContent("Modules");
  expect(current[0]?.classList.contains("border-b-2")).toBe(true);
  for (const link of bar.getAllByRole("link")) {
    expect([...link.classList].some((c) => c.startsWith("shadow"))).toBe(false);
    expect(link.classList.contains("bg-surface-selected")).toBe(false);
    expect(link.querySelector("span[aria-hidden='true']:empty")).toBeNull();
  }
});
