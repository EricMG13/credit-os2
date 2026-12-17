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
  it("exposes horizontal scroll affordance when table overflows right (e.g. 1968px in 1320px)", async () => {
    let scrollLeft = 0;
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1320);
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.getAttribute("aria-label") === "Library" ? 1968 : 1320;
    });
    vi.spyOn(HTMLElement.prototype, "scrollLeft", "get").mockImplementation(() => scrollLeft);
    vi.spyOn(HTMLElement.prototype, "scrollLeft", "set").mockImplementation((v: number) => {
      scrollLeft = v;
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(reply()))),
    );

    render(<ReportLibrary />);
    const region = await screen.findByRole("region", { name: "Library" });
    expect(region.closest("[data-scroll-right]")).toHaveAttribute("data-scroll-right", "true");
    const scrollBtn = screen.getByText(/^More columns/).closest("button");
    if (!scrollBtn) throw new Error("Missing horizontal scroll button");
    expect(scrollBtn).toHaveAccessibleName("More columns");
    expect(scrollBtn).toBeVisible();

    fireEvent.click(scrollBtn);
    expect(scrollLeft).toBeGreaterThan(0);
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

    // Click non-interactive cell text ("Automotive & Components")
    fireEvent.click(within(row).getByText("Automotive & Components"));
    expect(screen.getByRole("button", { name: /Hide runs of Allison Transmission/ })).toBeVisible();

    // Clicking the link inside the row must NOT collapse the expanded runs
    const link = within(row).getByRole("link", { name: "Allison Transmission Holdings, Inc." });
    fireEvent.click(link);
    expect(screen.getByRole("button", { name: /Hide runs of Allison Transmission/ })).toBeVisible();

    // Clicking non-interactive cell again collapses it
    fireEvent.click(within(row).getByText("Automotive & Components"));
    expect(screen.getByRole("button", { name: /Show runs of Allison Transmission/ })).toBeVisible();
  });

  it("renders accessible inline legend and tooltips explaining [R][F][C][M][S] badges", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(reply()))),
    );

    render(<ReportLibrary />);
    await screen.findByRole("rowheader", { name: /Allison Transmission/ });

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
