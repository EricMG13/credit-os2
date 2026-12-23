import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { installIqTestCleanup, makeMessage } from "./iqTestHelpers";
import { MessageList } from "./MessageList";

installIqTestCleanup();

const question = makeMessage({ id: 17, role: "analyst", body: "Check net leverage" });
const answer = makeMessage({
  id: 21,
  body: "Net leverage is **4.2x**. Management targets 3.5x.\n\n```text\nCovenant: 5x\n```",
  state: "interrupted",
  cites: [{ source: "Indenture", run: "Run 21", asOf: null, fileId: null }],
});
const pills = [
  { id: "net-leverage", kind: "Cited" },
  { id: "peer-median", kind: "Derived" },
  { id: "analyst-target", kind: "Analyst" },
] as const;
const transcript = {
  messages: [question, answer],
  provenanceByMessage: { [answer.id]: pills },
  hasUncheckedProseByMessage: { [answer.id]: true },
};

it("frames the analyst prompt and gives the model response an editorial reading surface", () => {
  render(<MessageList messages={transcript.messages} viewMode="owner" />);

  const prompt = screen.getByText("You").closest("article");
  expect(prompt).toHaveClass("ms-auto", "bg-surface-subtle", "border-border-subtle", "rounded-lg");
  expect(prompt).toHaveTextContent(question.body);
  const response = screen.getByText("Credit OS").closest("article");
  expect(response).toHaveClass("bg-surface-card", "max-w-[74ch]", "tabular-nums");
  expect(response).toHaveTextContent("Net leverage is 4.2x");
  expect(screen.queryByText("Analyst prose — unchecked")).toBeNull();
  expect(screen.queryByRole("button", { name: "Add to note" })).toBeNull();
});

it("shows provenance only on assistant messages and uses spans without an action", () => {
  render(
    <MessageList
      {...transcript}
      viewMode="owner"
      provenanceByMessage={{ ...transcript.provenanceByMessage, [question.id]: pills }}
      hasUncheckedProseByMessage={{ ...transcript.hasUncheckedProseByMessage, [question.id]: true }}
    />,
  );

  const prompt = screen.getByText("You").closest("article");
  const response = screen.getByText("Credit OS").closest("article");
  if (!prompt || !response) throw new Error("Missing transcript articles");

  for (const { kind } of pills) {
    expect(within(prompt).queryByText(kind)).toBeNull();
    expect(within(response).getByText(kind).tagName).toBe("SPAN");
    expect(within(response).queryByRole("button", { name: kind })).toBeNull();
  }
  expect(within(prompt).queryByText("Analyst prose — unchecked")).toBeNull();
  expect(within(response).getByText("Analyst prose — unchecked")).toBeVisible();
});

it.each(["unexpected", "constructor"])("skips the unsupported provenance kind %s", (kind) => {
  // Simulate a wire value that bypasses the TypeScript union.
  const unsupported = { id: "unsupported", kind: kind as (typeof pills)[number]["kind"] };
  render(
    <MessageList
      messages={transcript.messages}
      viewMode="owner"
      provenanceByMessage={{ [answer.id]: [unsupported, ...pills] }}
      onPillClick={vi.fn()}
    />,
  );

  const cited = screen.getByRole("button", { name: "Cited" });
  expect(cited.parentElement?.children).toHaveLength(pills.length);
});

it("opens each supplied claim and sends the original message to footer actions", () => {
  const onPillClick = vi.fn();
  const onCopyMessage = vi.fn();
  const onPromoteToNote = vi.fn();
  const { container } = render(
    <MessageList
      {...transcript}
      viewMode="owner"
      onPillClick={onPillClick}
      onCopyMessage={onCopyMessage}
      onPromoteToNote={onPromoteToNote}
    />,
  );

  for (const pill of pills) {
    const control = screen.getByRole("button", { name: pill.kind });
    expect(control).toHaveAttribute("type", "button");
    expect(control).toHaveClass("min-h-8", "min-w-8");
    fireEvent.click(control);
    expect(onPillClick).toHaveBeenLastCalledWith(pill);
  }
  expect(onPillClick).toHaveBeenCalledTimes(pills.length);
  expect(screen.getByText("Analyst prose — unchecked")).toBeVisible();
  expect(container).not.toHaveTextContent(/\bcomputed\b/i);

  const footer = container.querySelector("footer");
  if (!footer) throw new Error("Missing response actions");
  const actions = within(footer);
  fireEvent.click(actions.getByRole("button", { name: "Copy" }));
  expect(onCopyMessage).toHaveBeenCalledExactlyOnceWith("21", answer.body);
  fireEvent.click(actions.getByRole("button", { name: "Add to note" }));
  expect(onPromoteToNote).toHaveBeenCalledExactlyOnceWith("21", answer.body);
});

it("shows audit provenance as badges even when all action callbacks are supplied", () => {
  const action = vi.fn();
  const { container } = render(
    <MessageList
      {...transcript}
      viewMode="admin-audit"
      capabilities={{ fork: true, memory: false, queue: false }}
      branchEventIdsByMessageId={new Map([[answer.id, "event-ref"]])}
      onPillClick={action}
      onCopyMessage={action}
      onPromoteToNote={action}
      onRetry={action}
      onFork={action}
      onNavigate={action}
    />,
  );

  for (const { kind } of pills) expect(screen.getByText(kind).tagName).toBe("SPAN");
  expect(screen.getByText("Analyst prose — unchecked")).toBeVisible();
  const source = screen.getByText("Indenture");
  expect(source.tagName).toBe("SPAN");
  expect(source.closest("li")).toHaveClass("text-caption", "text-text-small-strong");
  expect(screen.getByText("Covenant: 5x")).toBeVisible();
  expect(container.querySelector("button, a")).toBeNull();
  expect(container).not.toHaveTextContent(/\bcomputed\b/i);
  expect(action).not.toHaveBeenCalled();
});
