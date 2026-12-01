// R17-41: following a screen-notification link marks that notification read on the server (a
// keepalive POST of its own id, so it survives the navigation), marks it read in the list, and the
// bell count drops by one. Counts and ids are written by hand from the replies the test serves.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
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

// jsdom cannot navigate: the click on a link is stopped after the handlers have run.
const stopNavigation = (event: Event) => {
  if (event.target instanceof Element && event.target.closest("a")) event.preventDefault();
};
beforeEach(() => {
  document.addEventListener("click", stopNavigation);
});

afterEach(() => {
  document.removeEventListener("click", stopNavigation);
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function serve(failRead = false) {
  const posts: { body: unknown; keepalive: boolean | undefined }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = typeof input === "string" ? input : input instanceof URL ? input.pathname : "";
      if (path === "/connected/activity")
        return Promise.resolve(
          Response.json({ updated: "", held: "", ended_total: 0, runs: [], ended: [] }),
        );
      if (path === "/connected/notifications")
        return Promise.resolve(Response.json({ notifications: NOTES, unread: 2 }));
      if (path === "/connected/notifications/read") {
        posts.push({
          body: JSON.parse(typeof init?.body === "string" ? init.body : "null"),
          keepalive: init?.keepalive,
        });
        return Promise.resolve(
          failRead ? Response.json({ error: "no" }, { status: 500 }) : Response.json({ marked: 1 }),
        );
      }
      return Promise.resolve(new Response(null, { status: 404 }));
    }),
  );
  return posts;
}

async function openDrawer() {
  render(<NotificationsBell readOnly={false} signal={false} watch />);
  await waitFor(() => {
    expect(screen.getByRole("button", { name: /^Notifications/ })).toHaveAccessibleName(
      "Notifications, 2 unread",
    );
  });
  fireEvent.click(screen.getByRole("button", { name: /^Notifications/ }));
  const dialog = await screen.findByRole("dialog", { name: "Notifications" });
  return within(await within(dialog).findByRole("region", { name: "Screen notifications" }));
}

describe("following a screen notification (R17-41)", () => {
  it("posts only that notification's id with keepalive, marks it read, and the bell drops by one", async () => {
    const posts = serve();
    const section = await openDrawer();
    expect(section.getAllByLabelText("Unread")).toHaveLength(2);
    fireEvent.click(section.getByRole("link", { name: "north Holdco left Leverage watch" }));
    expect(posts).toEqual([{ body: { ids: [7] }, keepalive: true }]);
    await waitFor(() => {
      expect(section.getAllByLabelText("Unread")).toHaveLength(1);
    });
    expect(
      screen.getByRole("button", { name: /^Notifications/, hidden: true }),
    ).toHaveAccessibleName("Notifications, 1 unread");
  });

  it("posts nothing for a notification already read", async () => {
    const posts = serve();
    const section = await openDrawer();
    fireEvent.click(section.getByRole("link", { name: "east Holdco left Leverage watch" }));
    expect(posts).toEqual([]);
  });

  it("says in the console and shows it unread again when the server could not mark it", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const posts = serve(true);
    const section = await openDrawer();
    fireEvent.click(section.getByRole("link", { name: "north Holdco left Leverage watch" }));
    await waitFor(() => {
      expect(warn).toHaveBeenCalled();
    });
    expect(posts).toHaveLength(1);
    expect(section.getAllByLabelText("Unread")).toHaveLength(2);
  });
});
