// Answer key M9 of the 2026-12-19 a11y Mediums (spec v2): an unread item carries sr-only text
// "Unread" and an aria-hidden dot; no element carries aria-label="Unread"; read items have neither.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { NotificationsBell } from "./NotificationsDrawer";

const note = (id: number, issuer: string, read: boolean) => ({
  id,
  screenId: "s1",
  screenName: "Leverage watch",
  kind: "left",
  issuer,
  issuerName: `${issuer} Holdco`,
  message: `${issuer} Holdco left Leverage watch`,
  at: "2026-11-28T09:55:00Z",
  read,
});

const NOTES = [note(7, "north", false), note(8, "south", false), note(9, "east", true)];

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

const RUN = {
  id: "20261128-094500-1",
  issuer_name: "Westbridge Holdco",
  pathway: "credit_snapshot",
  status: "running",
  started_at: "2026-11-28T09:45:00Z",
  modules: [],
};

async function openDrawer() {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      if (path === "/connected/activity")
        return Promise.resolve(
          Response.json({ updated: "", held: "", ended_total: 0, runs: [RUN], ended: [] }),
        );
      if (path === "/connected/notifications")
        return Promise.resolve(Response.json({ notifications: NOTES, unread: 2 }));
      return Promise.resolve(new Response(null, { status: 404 }));
    }),
  );
  render(<NotificationsBell readOnly={false} signal={false} watch />);
  await waitFor(() => {
    expect(screen.getByRole("button", { name: /^Notifications/ })).toHaveAccessibleName(
      "Notifications, 3 unread",
    );
  });
  fireEvent.click(screen.getByRole("button", { name: /^Notifications/ }));
  return screen.findByRole("dialog", { name: "Notifications" });
}

async function openScreenSection(): Promise<HTMLElement> {
  const dialog = await openDrawer();
  return within(dialog).findByRole("region", { name: "Screen notifications" });
}

const itemOf = (section: HTMLElement, title: string): HTMLElement => {
  const item = within(section).getByText(title).closest("li");
  if (!item) throw new Error(`no item for ${title}`);
  return item;
};

it("M9 an unread item has sr-only text Unread and an aria-hidden dot", async () => {
  const section = await openScreenSection();
  for (const title of ["north Holdco left Leverage watch", "south Holdco left Leverage watch"]) {
    const item = itemOf(section, title);
    expect(within(item).getByText("Unread")).toHaveClass("sr-only");
    const dot = item.querySelector(".cs-ops-bell-dot");
    expect(dot).not.toBeNull();
    expect(dot).toHaveAttribute("aria-hidden", "true");
  }
  expect(within(section).getAllByText("Unread")).toHaveLength(2);
});

it("M9 an unread run (no read marker stored) has sr-only text Unread and an aria-hidden dot", async () => {
  const dialog = await openDrawer();
  const runs = within(await within(dialog).findByRole("region", { name: "In-flight runs" }));
  const item = runs.getByText("Westbridge Holdco").closest("li");
  if (!item) throw new Error("no item for the run");
  expect(within(item).getByText("Unread")).toHaveClass("sr-only");
  expect(item.querySelector(".cs-ops-bell-dot")).toHaveAttribute("aria-hidden", "true");
  expect(runs.getAllByText("Unread")).toHaveLength(1);
});

it("M9 no element carries aria-label=Unread", async () => {
  await openScreenSection();
  expect(document.querySelector('[aria-label="Unread"]')).toBeNull();
});

it("M9 a read item has neither the text nor the dot", async () => {
  const section = await openScreenSection();
  const item = itemOf(section, "east Holdco left Leverage watch");
  expect(within(item).queryByText("Unread")).toBeNull();
  expect(item.querySelector(".cs-ops-bell-dot")).toBeNull();
});
