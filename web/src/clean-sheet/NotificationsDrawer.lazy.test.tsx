import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, expect, it, vi } from "vitest";
import { NotificationsBell } from "./NotificationsDrawer";
import type * as NotificationsPanelModule from "./NotificationsPanel";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const gate = vi.hoisted(() => ({ fail: false }));
vi.mock("./NotificationsPanel", async (importOriginal) => {
  if (gate.fail) throw new Error("chunk failed");
  return importOriginal<typeof NotificationsPanelModule>();
});

function mountBell() {
  const a = { id: 1, screenId: "s1", screenName: "Watch", kind: "entered", read: false };
  const b = { issuer: "acme", issuerName: "Acme Corp", message: "Acme Corp entered Watch" };
  const n = { unread: 1, notifications: [{ ...a, ...b, at: "2026-11-28T09:55:00Z" }] };
  const map: Record<string, unknown> = {
    "/connected/activity": { updated: "", held: "", ended_total: 0, runs: [], ended: [] },
    "/connected/reports": { reports: [] },
    "/connected/notifications": n,
  };
  vi.stubGlobal("fetch", (u: RequestInfo | URL) => {
    const k = u instanceof URL ? u.pathname : typeof u === "string" ? u : "";
    return Promise.resolve(Response.json(map[k] ?? {}));
  });
  render(<NotificationsBell readOnly={false} signal={false} watch />);
  return screen.findByRole("button", { name: "Notifications, 1 unread" });
}

afterEach(() => {
  window.localStorage.clear();
  gate.fail = false;
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("keeps drawer UI out of NotificationsDrawer and avoids back-imports", () => {
  const drawer = readFileSync(path.join(import.meta.dirname, "NotificationsDrawer.tsx"), "utf8");
  const panel = readFileSync(path.join(import.meta.dirname, "NotificationsPanel.tsx"), "utf8");
  expect(drawer).toContain('import("./NotificationsPanel")');
  const imps = drawer.match(/^import\b[\s\S]*?from\s+["'][^"']+["'];/gm)?.join("\n") ?? "";
  expect(imps).not.toMatch(/SlideoutMenu|CleanEmptyState|CleanErrorState/);
  expect(drawer.match(/^export\b/gm)).toHaveLength(1);
  expect(drawer).toMatch(/^export function NotificationsBell\b/m);
  expect(panel).not.toContain("NotificationsDrawer");
});

it("recovers via NotificationsPanelBoundary and retries on next open", async () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  vi.spyOn(console, "error").mockImplementation(() => {});
  gate.fail = true;
  const trigger = await mountBell();
  fireEvent.click(trigger);
  await waitFor(() => {
    expect(warn).toHaveBeenCalledWith("NotificationsPanel failed to load", expect.any(Error));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });
  gate.fail = false;
  fireEvent.click(trigger);
  expect(await screen.findByRole("dialog", { name: "Notifications" })).toBeVisible();
});

it("lazy-loads the panel on open, closes, and reopens from sticky mount", async () => {
  const trigger = await mountBell();
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(trigger);
  const dialog = await screen.findByRole("dialog", { name: "Notifications" });
  expect(await within(dialog).findByText("Acme Corp entered Watch")).toBeVisible();
  const [closeButton] = within(dialog).getAllByRole("button", { name: "Close" });
  if (!closeButton) throw new Error("Missing Close button");
  fireEvent.click(closeButton);
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  fireEvent.click(trigger);
  expect(await screen.findByRole("dialog", { name: "Notifications" })).toBeVisible();
});
