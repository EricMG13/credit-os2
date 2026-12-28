import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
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

describe("Stage badge legend roving tab stop", () => {
  it("keeps one tabbable trigger and moves it with arrows, Home and End", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(reply()))),
    );
    render(<ReportLibrary />);
    await screen.findByRole("rowheader", { name: /Allison Transmission/ });
    fireEvent.click(screen.getByRole("button", { name: "Status & schedule" }));
    const legend = screen.getByRole("group", { name: "Stage badge legend" });
    expect(legend).toHaveAccessibleDescription(/arrow keys/);
    const names = ["R Report", "F Forecast", "C Covenants", "M Market", "S Signal"];
    const triggers = () => names.map((name) => within(legend).getByRole("button", { name }));
    const tabbable = () => triggers().flatMap((el, i) => (el.tabIndex === 0 ? [i] : []));
    const press = (key: string) => {
      fireEvent.keyDown(document.activeElement as HTMLElement, { key });
    };
    expect(tabbable()).toEqual([0]);
    act(() => {
      triggers()[0]?.focus();
    });
    press("ArrowLeft");
    expect(triggers()[0]).toHaveFocus();
    press("ArrowRight");
    expect(triggers()[1]).toHaveFocus();
    expect(tabbable()).toEqual([1]);
    press("End");
    expect(triggers()[4]).toHaveFocus();
    expect(tabbable()).toEqual([4]);
    press("ArrowRight");
    expect(triggers()[4]).toHaveFocus();
    press("ArrowLeft");
    expect(triggers()[3]).toHaveFocus();
    press("Home");
    expect(triggers()[0]).toHaveFocus();
    expect(tabbable()).toEqual([0]);
  });
});
