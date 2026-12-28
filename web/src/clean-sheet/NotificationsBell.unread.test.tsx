// R17-32: the top-bar bell shows the unread count of the account's screen notifications plus run
// activity without opening: read on mount, on window focus and visibility, and every 60 s. The
// counts below are written by hand from the replies the tests serve.
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationsBell } from "./NotificationsDrawer";

const ACTIVITY = {
  updated: "2026-11-28T10:00:00Z",
  held: "",
  ended_total: 0,
  runs: [],
  ended: [],
};

const note = (id: number, read: boolean) => ({
  id,
  screenId: "s1",
  screenName: "Leverage watch",
  kind: "left",
  issuer: "northbridge",
  issuerName: "Northbridge Holdco",
  message: "Northbridge Holdco left Leverage watch",
  at: "2026-11-28T09:55:00Z",
  read,
});

function serve(state: { notes: ReturnType<typeof note>[]; status?: number }) {
  const paths: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      paths.push(path);
      if (path === "/connected/activity") return Promise.resolve(Response.json(ACTIVITY));
      if (path === "/connected/notifications") {
        if (state.status !== undefined)
          return Promise.resolve(Response.json({ error: "no" }, { status: state.status }));
        const unread = state.notes.filter((one) => !one.read).length;
        return Promise.resolve(Response.json({ notifications: state.notes, unread }));
      }
      return Promise.resolve(new Response(null, { status: 404 }));
    }),
  );
  return paths;
}

const bell = () => screen.getByRole("button", { name: /^Notifications/ });
const settle = () => act(() => vi.advanceTimersByTimeAsync(0));

beforeAll(async () => {
  await import("./NotificationsPanel");
});

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("the bell's unread count without opening (R17-32)", () => {
  it("reads on mount, and names the count in its accessible name and a badge", async () => {
    const state = { notes: [note(1, false), note(2, false), note(3, true)] };
    const paths = serve(state);
    render(<NotificationsBell readOnly={false} signal={false} watch />);
    await settle();
    expect(paths).toContain("/connected/notifications");
    expect(bell()).toHaveAccessibleName("Notifications, 2 unread");
    expect(bell()).toHaveTextContent("2");
  });

  it("counts a run that started after the read marker with the screen notifications", async () => {
    window.localStorage.setItem("credit-os:notifications-read-at", "2026-11-28T09:00:00Z");
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
        if (path === "/connected/activity")
          return Promise.resolve(
            Response.json({
              ...ACTIVITY,
              runs: [
                {
                  id: "r1",
                  issuer_name: "Northbridge Holdco",
                  pathway: "credit_snapshot",
                  status: "running",
                  started_at: "2026-11-28T09:50:00Z",
                  modules: [],
                },
              ],
            }),
          );
        return Promise.resolve(Response.json({ notifications: [note(1, false)], unread: 1 }));
      }),
    );
    render(<NotificationsBell readOnly={false} signal={false} watch />);
    await settle();
    expect(bell()).toHaveAccessibleName("Notifications, 2 unread");
    window.localStorage.clear();
  });

  it("reads again on window focus and when the page becomes visible", async () => {
    const state = { notes: [note(1, false)] };
    serve(state);
    render(<NotificationsBell readOnly={false} signal={false} watch />);
    await settle();
    expect(bell()).toHaveAccessibleName("Notifications, 1 unread");

    state.notes = [note(1, false), note(2, false)];
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    await settle();
    expect(bell()).toHaveAccessibleName("Notifications, 2 unread");

    state.notes = [note(1, false), note(2, false), note(3, false)];
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await settle();
    expect(bell()).toHaveAccessibleName("Notifications, 3 unread");
  });

  it("reads every 60 seconds and not before", async () => {
    const state = { notes: [note(1, false)] };
    serve(state);
    render(<NotificationsBell readOnly={false} signal={false} watch />);
    await settle();
    state.notes = [note(1, false), note(2, false)];
    await act(() => vi.advanceTimersByTimeAsync(59_000));
    expect(bell()).toHaveAccessibleName("Notifications, 1 unread");
    await act(() => vi.advanceTimersByTimeAsync(1_000));
    expect(bell()).toHaveAccessibleName("Notifications, 2 unread");
  });

  it("makes no request while closed where it is not told to watch (synthetic mode, no sign-in)", async () => {
    const paths = serve({ notes: [note(1, false)] });
    render(<NotificationsBell readOnly={false} signal={false} />);
    await settle();
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    await act(() => vi.advanceTimersByTimeAsync(120_000));
    expect(paths).toEqual([]);
    expect(bell()).toHaveAccessibleName("Notifications");
  });

  it("stops reading when it leaves the page", async () => {
    const paths = serve({ notes: [] });
    const { unmount } = render(<NotificationsBell readOnly={false} signal={false} watch />);
    await settle();
    unmount();
    const before = paths.length;
    await act(() => vi.advanceTimersByTimeAsync(180_000));
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    expect(paths.length).toBe(before);
  });

  it("shows no count and names the bell plainly when there is nothing unread", async () => {
    serve({ notes: [note(1, true)] });
    render(<NotificationsBell readOnly={false} signal={false} watch />);
    await settle();
    expect(bell()).toHaveAccessibleName("Notifications");
  });

  it("still says All caught up when both reads answer with nothing (D-WSH-003)", async () => {
    serve({ notes: [] });
    render(<NotificationsBell readOnly={false} signal={false} watch />);
    act(() => {
      bell().click();
    });
    await settle();
    expect(screen.getByText("All caught up")).toBeInTheDocument();
  });

  it("keeps the last count and says why in the console when a read fails", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const state: { notes: ReturnType<typeof note>[]; status?: number } = {
      notes: [note(1, false)],
    };
    serve(state);
    render(<NotificationsBell readOnly={false} signal={false} watch />);
    await settle();
    state.status = 500;
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    await settle();
    expect(bell()).toHaveAccessibleName("Notifications, 1 unread");
    expect(warn).toHaveBeenCalled();
  });
});
