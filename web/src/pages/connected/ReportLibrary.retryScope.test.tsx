import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";
import type { PublishedRun, Snapshot } from "./publishedReport";

// News fails to load until `healthy` is set. Changes always loads. Modules renders, but throws for
// the module named "bad" (a render failure, not a chunk failure).
const state = vi.hoisted(() => ({ healthy: false }));
vi.mock("./report/News", () => {
  if (!state.healthy) throw new Error("Failed to fetch dynamically imported module");
  return { ReportNews: () => <p>News loaded</p> };
});
vi.mock("./report/Changes", () => ({ ReportChanges: () => <p>Changes loaded</p> }));
vi.mock("./report/Modules", () => ({
  Modules: ({ module }: { module?: string }) => {
    if (module === "bad") throw new Error("module render failed");
    return <p>Module {module} loaded</p>;
  },
}));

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

const go = (hash: string) => {
  act(() => {
    window.history.pushState(null, "", `/${hash}`);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
};

afterEach(() => {
  cleanup();
  state.healthy = false;
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("Try again resets only the failed tab, so an already-loaded tab does not suspend again", async () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  window.history.replaceState(null, "", "/#changes");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(snapshot)));
  render(<ReportReader id="acme" mode="synthetic" />);
  expect(await screen.findByText("Changes loaded")).toBeTruthy();
  go("#news");
  expect(await screen.findByText("This section could not be loaded.")).toBeTruthy();
  state.healthy = true;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("News loaded")).toBeTruthy();
  go("#changes");
  // Synchronous: a reset Changes chunk would show its loading fallback first.
  expect(screen.getByText("Changes loaded")).toBeTruthy();
});

it("a failed module section does not hold its failed state for another module in the same tab", async () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  window.history.replaceState(null, "", "/#modules/bad");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(snapshot)));
  render(<ReportReader id="acme" mode="synthetic" />);
  expect(await screen.findByText("This section could not be loaded.")).toBeTruthy();
  go("#modules/good");
  expect(await screen.findByText("Module good loaded")).toBeTruthy();
});
