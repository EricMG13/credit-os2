/**
 * R4 admin: a FIGI flagged on two RV book rows must draw both rows (and open one at a time), and an
 * admin action's reply must not be dropped for a re-read that started after it. Statuses are
 * written by hand from the backend shape; the page is read through mocked fetch.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarketFileSettings } from "./MarketFileSettings";

import { KESTREL, type Reply, flush, press, status, stubFetch } from "./MarketFileSettings.support";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("an action reply is not dropped for a re-read that started after it", () => {
  it("draws the action's reply when a poll started after the action lands first", async () => {
    vi.useFakeTimers();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const before = status({ bindings: [KESTREL] }, "running");
    const after = status({ bindings: [] }, "idle");
    let releasePost: (reply: Reply) => void = () => undefined;
    let posted = false;
    stubFetch((call) => {
      if (posted) return { body: after };
      if (call.method === "POST")
        return new Promise<Reply>((resolve) => {
          releasePost = resolve;
        });
      return { body: before };
    });
    render(<MarketFileSettings />);
    await flush();
    await flush(5000);
    fireEvent.click(screen.getByRole("button", { name: /clear binding for kestrel/i }));
    await flush(5000);
    posted = true;
    releasePost({ body: after });
    await flush();
    expect(screen.queryByText("Binding cleared.")).not.toBeNull();
    expect(screen.queryByRole("button", { name: /clear binding for kestrel/i })).toBeNull();
    await flush(5000);
    expect(screen.queryByRole("button", { name: /clear binding for kestrel/i })).toBeNull();
  });

  it("draws a re-read that started while an action was pending and returned after it was refused", async () => {
    vi.useFakeTimers();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const before = status({ bindings: [KESTREL] }, "running");
    const after = status({ bindings: [] }, "idle");
    let releasePost: (reply: Reply) => void = () => undefined;
    let releaseRead: (reply: Reply) => void = () => undefined;
    let posting = false;
    let holdRead = false;
    stubFetch((call) => {
      if (call.method === "POST")
        return new Promise<Reply>((resolve) => {
          releasePost = resolve;
        });
      if (posting && holdRead)
        return new Promise<Reply>((resolve) => {
          holdRead = false;
          releaseRead = resolve;
        });
      return { body: before };
    });
    render(<MarketFileSettings />);
    await flush();
    await flush(5000);
    posting = true;
    fireEvent.click(screen.getByRole("button", { name: /clear binding for kestrel/i }));
    holdRead = true;
    await flush(5000);
    releasePost({ status: 409, body: { detail: "Refused." } });
    await flush();
    releaseRead({ body: after });
    await flush();
    expect(screen.queryByRole("button", { name: /clear binding for kestrel/i })).toBeNull();
  });
});

describe("one FIGI written on two RV book rows (the two-issuers flag)", () => {
  const flag = (tab: string, line: number, borrower: string, issuer: string) => ({
    figi: "BBG000SHARED1",
    tab,
    line,
    borrower_name: borrower,
    issuer,
    flags: ["two issuers"],
    failure: null,
    returned_name: "SHARED CO",
    market_sector: "Corp",
    security_type: "Term",
  });
  async function draw() {
    const body = status({});
    (body.openfigi as { flags: unknown[] }).flags = [
      flag("Telecoms", 12, "Kestrel Telecom", "id:kestrel"),
      flag("Media", 40, "Osprey Media", "id:osprey"),
    ];
    vi.useFakeTimers();
    stubFetch(() => ({ body }));
    render(<MarketFileSettings />);
    await flush(50);
    return screen.getByRole("grid", { name: "Flagged FIGIs" });
  }

  it("draws one flagged row per RV book row", async () => {
    const table = await draw();
    expect(within(table).queryByText(/Telecoms, line 12/)).not.toBeNull();
    expect(within(table).queryByText(/Media, line 40/)).not.toBeNull();
  });

  it("opens only the row whose detail button was pressed", async () => {
    const table = await draw();
    const buttons = within(table).getAllByRole("button", { name: /detail for BBG000SHARED1/ });
    expect(buttons).toHaveLength(2);
    press(buttons[0] as Element);
    await flush();
    const after = within(screen.getByRole("grid", { name: "Flagged FIGIs" }));
    expect(after.getAllByRole("button", { name: /Hide detail for BBG000SHARED1/ })).toHaveLength(1);
    expect(after.getAllByRole("button", { name: /Show detail for BBG000SHARED1/ })).toHaveLength(1);
  });
});
