import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ToolEventReply } from "./api";
import { installIqTestCleanup, makeMessage } from "./iqTestHelpers";
import { MessageList } from "./MessageList";

installIqTestCleanup();

it("hides activity in audit and collapses live, paired and tail-only tool calls", () => {
  const messages = [makeMessage({ id: 4, body: "Answer" })];
  const start: ToolEventReply = {
    id: 2,
    messageId: 4,
    seqKey: "opaque-2",
    toolName: "run_findings",
    phase: "start",
    outcome: null,
    at: "2026-12-22T09:00:00Z",
  };
  const tail: ToolEventReply = {
    ...start,
    id: 1,
    seqKey: "opaque-1",
    toolName: "run_figures",
    phase: "end",
    outcome: "capped",
  };
  const toolEventsByMessageId = new Map([[4, [tail, start]]]);
  const { container, rerender } = render(
    <MessageList messages={messages} toolEventsByMessageId={toolEventsByMessageId} />,
  );
  expect(screen.queryByText("Read findings")).toBeNull();
  const props = { messages, toolEventsByMessageId, viewMode: "owner" } as const;
  rerender(<MessageList {...props} />);
  const live = screen.getByRole("button", { name: "Tools running" });
  expect(live).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByText("Running")).toBeVisible();
  expect(screen.getByText("Limit reached")).toBeVisible();
  expect(container).not.toHaveTextContent(/opaque-/);

  const end = { ...start, id: 3, phase: "end", outcome: "ok" } as const;
  rerender(<MessageList {...props} toolEventsByMessageId={new Map([[4, [tail, start, end]]])} />);
  const toggle = screen.getByRole("button", { name: "Used 2 tools" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByText("Read findings")).not.toBeVisible();
  fireEvent.click(toggle);
  expect(screen.getByText("Check figures")).toBeVisible();
  expect(screen.getByText("Complete")).toBeVisible();
});
