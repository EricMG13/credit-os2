// T0.5 L2 (from the T0 pre-merge probe P2, fac0f727f). NotificationsDrawer.tsx: a good quiet poll must not erase the
// screen read, quiet polls included, runs setScreensError(null). The same state holds the
// "Could not mark screen notifications read." line of a failed write, so the next focus or 60 s
// poll erases it. At base 2cb67cb4f a quiet poll left that line alone.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { NotificationsBell } from "./NotificationsDrawer";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("P2: a failed mark-read line survives the next quiet poll", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  let polls = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      if (path === "/connected/notifications/read" || init?.method === "POST")
        return Promise.resolve(new Response("{}", { status: 500 }));
      if (path === "/connected/notifications") {
        polls += 1;
        return Promise.resolve(
          Response.json({
            notifications: [
              {
                id: 1,
                screenId: "s3",
                screenName: "Wide movers",
                kind: "entered",
                issuer: "northbridge",
                issuerName: "Northbridge",
                message: "now matches",
                at: "2026-12-04T08:00:00Z",
                read: false,
              },
            ],
            unread: 1,
          }),
        );
      }
      return Promise.resolve(
        Response.json({ updated: "2026-12-04T08:00:00Z", runs: [], ended: [] }),
      );
    }),
  );
  render(<NotificationsBell readOnly={false} signal={false} watch />);
  fireEvent.click(screen.getByRole("button", { name: /^Notifications/ }));
  const dialog = await screen.findByRole("dialog", { name: "Notifications" });
  fireEvent.click(await within(dialog).findByRole("button", { name: "Mark all read" }));
  await within(dialog).findByText("Could not mark screen notifications read.");
  const before = polls;
  fireEvent.focus(window);
  await waitFor(() => {
    expect(polls).toBeGreaterThan(before);
  });
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(within(dialog).queryByText("Could not mark screen notifications read.")).not.toBeNull();
});
