import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { QueueTray } from "./QueueTray";
import type { QueuedItem } from "./workbenchTypes";

afterEach(cleanup);

it("shows follow-ups in position order and supports cancel and resume", () => {
  const first: QueuedItem = {
    id: 31,
    position: 1,
    body: "Check maturities next",
    topicIds: [],
    acceptPrivate: false,
    createdAt: "2026-12-22T12:00:00Z",
  };
  const second = { ...first, id: 30, position: 2, body: "Compare the loans" };
  const actions = { onCancel: vi.fn(), onResume: vi.fn() };
  const queue = { items: [second, first], paused: true, pauseCause: "stopped" };
  const { container, rerender } = render(<QueueTray {...actions} queue={queue} />);
  expect(screen.getByRole("status")).toHaveTextContent("The answer was stopped.");
  const rows = screen.getAllByRole("listitem");
  expect(rows).toHaveLength(2);
  expect(rows[0]).toHaveTextContent("Check maturities next");
  expect(rows[1]).toHaveTextContent("Compare the loans");
  const row = rows[0];
  if (!row) throw new Error("Expected a queued follow-up");
  fireEvent.click(within(row).getByRole("button", { name: "Cancel follow-up 1" }));
  fireEvent.click(screen.getByRole("button", { name: "Resume queue" }));
  expect(actions.onCancel).toHaveBeenCalledExactlyOnceWith(31);
  expect(actions.onResume).toHaveBeenCalledOnce();
  rerender(<QueueTray {...actions} queue={{ ...queue, pauseCause: "will_not_fit" }} />);
  expect(screen.getByRole("status")).toHaveTextContent("A follow-up could not be sent.");
  rerender(<QueueTray {...actions} queue={{ items: [], paused: false, pauseCause: null }} />);
  expect(container).toBeEmptyDOMElement();
});
