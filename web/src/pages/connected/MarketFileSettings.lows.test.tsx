/**
 * Review Lows for L-S4b2 on the market file admin page (L1 race, L2 re-seed, L3 poll error,
 * L4 poll cap notice, L6 cleared line, L7 confirm text). Statuses are written by hand from the
 * backend shape; the page is read through mocked fetch. `MarketFileSettings.test.tsx` (K7) is the
 * answer key and is not edited.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarketFileSettings } from "./MarketFileSettings";

import {
  type Call,
  KESTREL,
  type Reply,
  flush,
  press,
  status,
  stubFetch,
} from "./MarketFileSettings.support";

const gets = (calls: Call[]) => calls.filter((call) => call.method === "GET");

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("L1 an action reply is not overwritten by an older poll reply", () => {
  it("keeps the cleared binding when the poll that was in flight lands after the clear", async () => {
    vi.useFakeTimers();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const before = status({ bindings: [KESTREL] }, "running");
    const after = status({ bindings: [] }, "running");
    let release: (reply: Reply) => void = () => undefined;
    const calls = stubFetch((call, index) => {
      if (call.method === "POST") return { body: after };
      if (index === 0) return { body: before };
      return new Promise<Reply>((resolve) => {
        release = resolve;
      });
    });
    render(<MarketFileSettings />);
    await flush();
    await flush(5000); // the poll GET is now in flight and held
    expect(gets(calls)).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: /clear binding for kestrel/i }));
    await flush(); // the POST reply has landed
    expect(screen.queryByRole("button", { name: /clear binding/i })).toBeNull();
    release({ body: before }); // the stale GET lands last
    await flush();
    expect(screen.queryByRole("button", { name: /clear binding/i })).toBeNull();
    expect(screen.queryByText("Kestrel Telecom")).toBeNull();
  });
});

describe("L2 refresh and poll re-seed the mapping table unless there are unsaved edits", () => {
  const mapping = (l2: string) => [{ tab: "Telecoms", l1: "Communications", l2 }];
  const l2Button = () => screen.getByRole("button", { name: /Telecoms.*L2/ });

  it("shows the mapping a refresh returns when nothing was edited", async () => {
    let served = status({ mapping: mapping("Telecommunications") });
    stubFetch(() => ({ body: served }));
    render(<MarketFileSettings />);
    await screen.findByRole("button", { name: /Telecoms.*L2/ });
    expect(l2Button().textContent).toContain("Telecommunications");
    served = status({ mapping: mapping("Media") });
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await waitFor(() => {
      expect(l2Button().textContent).toContain("Media");
    });
  });

  it("never overwrites an unsaved edit", async () => {
    let served = status({ mapping: mapping("Telecommunications") });
    stubFetch(() => ({ body: served }));
    render(<MarketFileSettings />);
    await screen.findByRole("button", { name: /Telecoms.*L2/ });
    press(l2Button());
    press(within(screen.getByRole("listbox")).getByRole("option", { name: "Media" }));
    await waitFor(() => {
      expect(screen.queryByRole("listbox")).toBeNull();
    });
    served = status({ mapping: mapping("Telecommunications"), last_error: "changed on server" });
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await screen.findByText(/changed on server/);
    expect(l2Button().textContent).toContain("Media");
  });
});

describe("L3 a poll error goes when the state becomes idle", () => {
  it("clears the poll error once a refresh shows the check idle", async () => {
    vi.useFakeTimers();
    let fail = false;
    stubFetch((call) => {
      if (fail && call.method === "GET") return { status: 500, body: { error: "Poll broke." } };
      return { body: status({}, fail ? "idle" : "running") };
    });
    render(<MarketFileSettings />);
    await flush();
    fail = true;
    await flush(5000);
    expect(screen.getByText("Poll broke.")).toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await flush();
    expect(screen.queryByText("Poll broke.")).toBeNull();
  });
});

describe("L4 after the poll cap the page says it stopped", () => {
  it("shows a notice and re-reads again after Refresh status", async () => {
    vi.useFakeTimers();
    const calls = stubFetch(() => ({ body: status({}, "running") }));
    render(<MarketFileSettings />);
    await flush();
    expect(screen.queryByText(/stopped re-reading/i)).toBeNull();
    for (let tick = 0; tick < 1100; tick += 1) await flush(5000);
    expect(screen.getByText(/stopped re-reading/i)).toBeInTheDocument();
    const reached = gets(calls).length;
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    await flush();
    expect(gets(calls)).toHaveLength(reached + 1);
    expect(screen.queryByText(/stopped re-reading/i)).toBeNull();
  }, 120_000);
});

describe("L6 and L7 clearing the last binding", () => {
  it("asks with the ruled words", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    stubFetch(() => ({ body: status({ bindings: [KESTREL] }) }));
    render(<MarketFileSettings />);
    fireEvent.click(await screen.findByRole("button", { name: /clear binding for kestrel/i }));
    expect(confirm).toHaveBeenCalledWith(
      "Clear the binding for Kestrel Telecom? Its stored FIGIs are forgotten; the issuer is matched again by name the next time this page loads.",
    );
  });

  it("still says Binding cleared. when the Bindings section is now empty", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    stubFetch((call) => ({
      body: status({ bindings: call.method === "POST" ? [] : [KESTREL] }),
    }));
    render(<MarketFileSettings />);
    fireEvent.click(await screen.findByRole("button", { name: /clear binding for kestrel/i }));
    expect(await screen.findByText("Binding cleared.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Bindings" })).toBeNull();
  });
});

describe("T23 summaries are 32 px targets", () => {
  it("gives every summary the min-h-8 class", async () => {
    stubFetch(() => ({ body: status({ bindings: [KESTREL] }) }));
    const { container } = render(<MarketFileSettings />);
    await screen.findByRole("button", { name: /clear binding for kestrel/i });
    const summaries = within(container).getAllByRole("button", {
      name: /^(Credit temperature bands|Read history|Issuers with no RV book row|Borrower names matching no issuer|Sector notes|Rows skipped)\b/u,
      expanded: false,
    });
    expect(summaries.length).toBeGreaterThan(0);
    for (const summary of summaries) expect(summary).toHaveClass("min-h-8");
  });
});
