// WEBAPP-X-REPORTS-Q-025: a Resources rail link records the deliverable to focus on the Overview
// entry, then the browser opens a new Deliverables entry whose state does not carry it.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ReportReader } from "./ReportLibrary";
import type { Snapshot } from "./publishedReport";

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
  reportFolder: "acme",
  workspace: {
    runs: {
      acmeKey: {
        folder: "acme",
        issuer: "Acme",
        issuerKey: "acme",
        asOf: "2026-11-16",
        period: "FY2026",
        pathway: "credit_snapshot",
        modules: {},
        publicationVerified: true,
        evidence: {
          sources: [],
          unused: [],
          unrecorded: [],
          handoffs: [],
          downloads: [],
          zip: null,
        },
      },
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

it("focuses the deliverable tile after a Resources rail link opens Deliverables", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url === "/connected/snapshot?run=acme"
          ? Response.json(snapshot)
          : Response.json({ error: "not found" }, { status: 404 }),
      ),
    ),
  );
  window.history.replaceState(null, "", "/report/acme#overview");
  // jsdom does not follow hash links; do what the browser does after the click handlers ran:
  // a new history entry with its own state, then hashchange.
  const follow = (event: MouseEvent) => {
    const link = (event.target as Element).closest("a[href='#deliverables']");
    if (!link) return;
    event.preventDefault();
    window.history.pushState(null, "", "/report/acme#deliverables");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  };
  try {
    render(<ReportReader id="acme" mode="live" />);
    const rail = await screen.findByRole("navigation", { name: "Resources & downloads" });
    // Added after the page's own listeners, as the default action runs after them all.
    document.addEventListener("click", follow);
    within(rail)
      .getByRole("link", { name: /Credit Snapshot/ })
      .click();
    await waitFor(() => {
      expect(document.activeElement).toBe(document.querySelector("[data-deliverable-id]"));
    });
    expect(document.activeElement?.getAttribute("data-deliverable-id")).toBe("credit-snapshot");
  } finally {
    document.removeEventListener("click", follow);
  }
});
