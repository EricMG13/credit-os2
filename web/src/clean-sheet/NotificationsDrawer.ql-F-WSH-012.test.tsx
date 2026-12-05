// D-WSH-003 (T-WSH-012-E05). Run activity answers empty and the saved-screen notifications read
// fails. The activity reply has the shape NotificationsBell.unread.test.tsx serves.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NotificationsBell } from "./NotificationsDrawer";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("screen alerts", () => {
  it("does not say All caught up while screen alerts failed to load", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
        if (path === "/connected/activity")
          return Promise.resolve(
            Response.json({
              updated: "2026-11-28T10:00:00Z",
              held: "",
              ended_total: 0,
              runs: [],
              ended: [],
            }),
          );
        if (path === "/connected/notifications")
          return Promise.resolve(
            Response.json({ error: "the screen store could not be read" }, { status: 500 }),
          );
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );
    render(<NotificationsBell readOnly={false} signal={false} watch />);
    fireEvent.click(screen.getByRole("button", { name: /^Notifications/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/screen/i);
    await screen.findByText(/as of/);
    expect(screen.queryByText("All caught up")).toBeNull();
  });
});
