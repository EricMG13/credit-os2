import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";
import type { PublishedRun, Snapshot } from "./publishedReport";

// The News tab's file fails to load until `healthy` is set, as after a redeploy with new file names.
const state = vi.hoisted(() => ({ healthy: false }));
vi.mock("./report/News", () => {
  if (!state.healthy) throw new Error("Failed to fetch dynamically imported module");
  return { ReportNews: () => <p>News loaded</p> };
});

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
  workspace: {
    runs: {
      acmeKey: {
        folder: "acme",
        issuer: "Acme",
        asOf: "2026-11-16",
        period: "FY2026",
        pathway: "credit_snapshot",
        modules: {},
        evidence: {
          sources: [],
          unused: [],
          unrecorded: [],
          handoffs: [],
          downloads: [],
          zip: null,
        },
      } as unknown as PublishedRun,
    },
    outputs: {},
    handoffs: {},
    models: [],
  },
  chips: {},
} as unknown as Snapshot;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("a failed tab file stays inside the tab, keeps the report header, and can be tried again", async () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  window.history.replaceState(null, "", "/#news");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(snapshot)));
  render(<ReportReader id="acme" mode="synthetic" />);
  expect(await screen.findByText("This section could not be loaded.")).toBeTruthy();
  expect(screen.getByRole("region", { name: "Acme" })).toBeTruthy();
  expect(screen.queryByText(/Reload to try again/)).toBeNull();
  state.healthy = true;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("News loaded")).toBeTruthy();
});
