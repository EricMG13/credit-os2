import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";

const reply = (withCompleteness = true) => ({
  catalogue: {
    real: [
      {
        id: "run-alsn",
        name: "Allison Transmission Holdings, Inc.",
        issuer: "ALSN",
        title: "Full credit assessment",
        date: "2026-11-13",
        sector: "Industrials",
        period: "LTM Q3-26",
        metrics: {
          leverage: { value: "3.31", unit: "x", period: "LTM Q3-26" },
          net_leverage: { value: "2.90", unit: "x", period: "LTM Q3-26" },
          coverage: { value: "6.55", unit: "x", period: "LTM Q3-26" },
        },
      },
    ],
  },
  workspace: {
    runs: {
      alsn: {
        folder: "run-alsn",
        issuerKey: "alsn",
        pathway: "credit_snapshot",
        publicationVerified: true,
        publishedAt: "2026-11-13T00:00:00Z",
      },
    },
  },
  rv: {
    desk: "configured",
    issuers: {
      alsn: { sectorL1: "Industrials", sectorL2: "Automotive & Components", indexRating: "BB" },
    },
  },
  ...(withCompleteness
    ? {
        completeness: {
          alsn: {
            R: { available: true, state: "Delivered", pathway: "credit_snapshot" },
            F: { available: true, state: "available" },
            C: { available: true, state: "available" },
            M: { available: true, state: "available" },
            S: { available: true, state: "available", count7d: 2 },
          },
        },
        signalState: "ok",
      }
    : {}),
});

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Library Table W-03 fixes", () => {
  it("switches views with Segmented and zero legacy horizontal scroll buttons", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(reply()))),
    );

    render(<ReportLibrary />);
    const region = await screen.findByRole("region", { name: "Library" });
    expect(region.closest("[data-scroll-right]")).toBeNull();
    expect(screen.queryByRole("button", { name: /Scroll columns/i })).toBeNull();

    const switcher = screen.getByRole("group", { name: "Library table view" });
    fireEvent.click(within(switcher).getByRole("button", { name: "Status & schedule" }));
    expect(screen.getByRole("columnheader", { name: /Latest run/ })).toBeVisible();
  });

  it("expands and collapses an issuer row on inline row click without hijacking interactive links/buttons", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(reply()))),
    );

    render(<ReportLibrary />);
    const row = (await screen.findByRole("rowheader", { name: /Allison Transmission/ })).closest(
      "tr",
    );
    if (!row) throw new Error("Missing issuer row");

    // Click non-interactive Rating cell text ("BB")
    fireEvent.click(within(row).getByText("BB"));
    expect(screen.getByRole("button", { name: /Hide runs of Allison Transmission/ })).toBeVisible();

    // Clicking the link inside the row must NOT collapse the expanded runs
    const link = within(row).getByRole("link", { name: "Allison Transmission Holdings, Inc." });
    fireEvent.click(link);
    expect(screen.getByRole("button", { name: /Hide runs of Allison Transmission/ })).toBeVisible();

    // Clicking non-interactive cell again collapses it
    fireEvent.click(within(row).getByText("BB"));
    expect(screen.getByRole("button", { name: /Show runs of Allison Transmission/ })).toBeVisible();
  });

  it("renders inline legend and tooltips for [R][F][C][M][S] in Status & schedule", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(reply()))),
    );

    render(<ReportLibrary />);
    await screen.findByRole("rowheader", { name: /Allison Transmission/ });
    fireEvent.click(screen.getByRole("button", { name: "Status & schedule" }));

    const legend = screen.getByRole("group", { name: /Stage badge legend/i });
    for (const label of ["R Report", "F Forecast", "C Covenants", "M Market", "S Signal"]) {
      expect(within(legend).getByRole("button", { name: label })).toBeVisible();
    }
    const report = within(legend).getByRole("button", { name: "R Report" });
    expect(report).toHaveAccessibleDescription("Published credit report readiness");
    const rChip = screen.getByRole("button", { name: /Report: Delivered/ });
    expect(within(rChip).getByText("R")).toHaveAttribute(
      "title",
      expect.stringContaining("Report: Delivered"),
    );
  });
});
