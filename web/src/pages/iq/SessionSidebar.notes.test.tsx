import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { installIqTestCleanup, jsonReply } from "./iqTestHelpers";
import { SessionSidebar } from "./SessionSidebar";

installIqTestCleanup();

function loadChats() {
  return vi.spyOn(globalThis, "fetch").mockImplementation((url) =>
    url === "/connected/iq/sessions"
      ? jsonReply({
          sessions: [
            {
              id: "chat-1",
              title: "Leverage discussion",
              label: "public",
              state: "open",
              rev: 0,
              createdAt: "2020-01-01T00:00:00Z",
            },
          ],
        })
      : jsonReply({ error: "not_found" }, 404),
  );
}

const sidebarProps = () => ({
  open: true,
  session: null,
  onClose: vi.fn(),
  onNavigate: vi.fn(),
  onRenamed: vi.fn(),
});

it("keeps the plain chat sidebar when notes are omitted or empty", async () => {
  const requests = loadChats();
  const props = sidebarProps();
  const { rerender } = render(<SessionSidebar {...props} />);

  expect(await screen.findByRole("link", { name: "Leverage discussion" })).toBeVisible();
  expect(screen.getByRole("heading", { name: "Older" })).toBeVisible();
  for (const label of ["+ New chat", "Memory", "IQ Admin"]) {
    expect(screen.getByRole("link", { name: label })).toBeVisible();
  }
  expect(screen.queryByText("My Drafts")).toBeNull();
  expect(screen.queryByText("Published")).toBeNull();

  const sidebar = screen.getByRole("navigation", { name: "Chat sessions" });
  const plain = sidebar.innerHTML;
  rerender(<SessionSidebar {...props} notes={[]} />);
  expect(sidebar.innerHTML).toBe(plain);
  expect(requests).toHaveBeenCalledExactlyOnceWith("/connected/iq/sessions", { cache: "no-store" });
});

it("filters notes by lifecycle, shows staleness and selects a note", async () => {
  const requests = loadChats();
  const onSelectNote = vi.fn();
  const notes = [
    { id: 1, title: "Refinancing draft", status: "draft" },
    { id: 2, title: "Liquidity draft", status: "draft", stale: true },
    {
      id: 3,
      title: "Watchlist update",
      status: "in_review",
      stale: true,
      staleSummary: "Spread widened by 45 bps",
    },
    { id: 4, title: "Desk view", status: "published" },
    { id: 5, title: "Old edition", status: "superseded" },
    { id: 6, title: "Withdrawn edition", status: "withdrawn" },
  ] as const;
  const props = sidebarProps();
  const { rerender } = render(
    <SessionSidebar {...props} notes={notes} onSelectNote={onSelectNote} />,
  );
  await screen.findByRole("link", { name: "Leverage discussion" });
  const filters = within(screen.getByRole("group", { name: "Research note filters" }));
  const drafts = filters.getByRole("button", { name: "My Drafts 2", pressed: true });
  const review = filters.getByRole("button", { name: "Review Due 1", pressed: false });
  const published = filters.getByRole("button", { name: "Published 1", pressed: false });
  const notesInView = () => within(screen.getByRole("list", { name: "Research notes" }));
  expect(notesInView().getAllByRole("listitem")).toHaveLength(2);
  expect(notesInView().getByRole("button", { name: "Refinancing draft" })).toBeVisible();
  expect(
    notesInView().getByRole("button", { name: "Liquidity draft Review suggested" }),
  ).toBeVisible();

  review.focus();
  fireEvent.click(review);
  expect(review).toHaveFocus();
  expect(review).toHaveAttribute("aria-pressed", "true");
  expect(drafts).toHaveAttribute("aria-pressed", "false");
  expect(notesInView().getAllByRole("listitem")).toHaveLength(1);
  const watchlist = notesInView().getByRole("button", {
    name: "Watchlist update Review suggested Spread widened by 45 bps",
  });
  const badge = within(watchlist).getByTitle("Spread widened by 45 bps");
  expect(badge).toHaveClass("bg-pastel-amber-fill", "text-pastel-amber-ink");
  expect(badge).toHaveTextContent("Review suggested");
  fireEvent.click(watchlist);
  expect(onSelectNote).toHaveBeenCalledExactlyOnceWith(3);

  fireEvent.click(published);
  expect(published).toHaveAttribute("aria-pressed", "true");
  expect(notesInView().getAllByRole("listitem")).toHaveLength(1);
  expect(notesInView().getByRole("button", { name: "Desk view" })).toBeVisible();
  rerender(
    <SessionSidebar {...props} notes={notes} onSelectNote={onSelectNote} activeNoteId={4} />,
  );
  expect(notesInView().getByRole("button", { name: "Desk view", current: true })).toBeVisible();

  rerender(<SessionSidebar {...props} notes={notes.slice(0, 2)} onSelectNote={onSelectNote} />);
  expect(filters.getByRole("button", { name: "Published 0", pressed: true })).toBeVisible();
  expect(screen.getByText("No notes in this view")).toBeVisible();
  expect(requests).toHaveBeenCalledExactlyOnceWith("/connected/iq/sessions", { cache: "no-store" });
});
