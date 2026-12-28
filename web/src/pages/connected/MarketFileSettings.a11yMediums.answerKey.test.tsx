// Answer key M3 and M4 of the 2026-12-19 a11y Mediums (spec v2): a section's Feedback status node is
// mounted before any action, so a screen reader hears the text written into it afterwards.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MarketFileSettings } from "./MarketFileSettings";
import {
  KESTREL,
  confirmClearBinding,
  press,
  status,
  stubFetch,
} from "./MarketFileSettings.support";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const RANGE = { earliest_date: "2026-12-04", latest_date: "2026-12-05" };
const held = { ...RANGE, retain: true, revision: 0, snapshot_count: 2 };

async function historySection() {
  return within(await screen.findByRole("region", { name: "RV history" }));
}

describe("M3 RV history Feedback status", () => {
  it("M3 the section's status element is in the DOM, empty, before any action; purge writes into that same element", async () => {
    const purged = { ...held, earliest_date: null, latest_date: null, snapshot_count: 0 };
    const replies = [status({ rv_history: held }), status({ rv_history: purged })];
    stubFetch((_, i) => ({ body: replies[i] }));
    render(<MarketFileSettings />);
    const section = await historySection();
    const feedback = section.getByRole("status");
    expect(feedback).toBeEmptyDOMElement();

    press(await section.findByRole("button", { name: "Purge stored RV history" }));
    const dialog = await screen.findByRole("alertdialog");
    press(within(dialog).getByRole("button", { name: "Confirm purge" }));
    await screen.findByText("RV history purged.");
    expect(section.getByRole("status")).toBe(feedback);
    expect(feedback).toHaveTextContent("RV history purged.");
  });

  it("M3 toggling retention writes RV history policy saved. into that same status element", async () => {
    const replies = [status(), status({ rv_history: held })];
    stubFetch((_, i) => ({ body: replies[i] }));
    render(<MarketFileSettings />);
    const section = await historySection();
    const feedback = section.getByRole("status");
    expect(feedback).toBeEmptyDOMElement();

    press(section.getByRole("checkbox", { name: "Retain RV history" }));
    await screen.findByText("RV history policy saved.");
    expect(section.getByRole("status")).toBe(feedback);
    expect(feedback).toHaveTextContent("RV history policy saved.");
  });
});

describe("M4 bindings Feedback status", () => {
  async function statusNodes(bindings: unknown[]) {
    stubFetch(() => ({ body: status({ bindings }) }));
    render(<MarketFileSettings />);
    await screen.findByRole("region", { name: "RV history" });
    const count = screen.getAllByRole("status").length;
    cleanup();
    return count;
  }

  it("M4 the bindings status element is mounted whether or not bindings exist", async () => {
    const without = await statusNodes([]);
    const withOne = await statusNodes([KESTREL]);
    expect(without).toBe(withOne);
  });

  it("M4 after removing the last binding the confirmation text appears in the status element that was already there", async () => {
    stubFetch((call) => ({
      body: status({ bindings: call.method === "POST" ? [] : [KESTREL] }),
    }));
    render(<MarketFileSettings />);
    const clear = await screen.findByRole("button", { name: /clear binding for kestrel/i });
    // Read before the confirm modal opens: react-aria hides everything outside it.
    const before = new Set(screen.getAllByRole("status"));
    press(clear);
    confirmClearBinding();
    const text = await screen.findByText("Binding cleared.");
    expect(text).toHaveAttribute("role", "status");
    expect(before.has(text)).toBe(true);
  });
});
