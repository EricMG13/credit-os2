import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { installIqTestCleanup, makeMessage } from "./iqTestHelpers";
import { MessageList } from "./MessageList";
import { StructuredBody } from "./StructuredBody";

installIqTestCleanup();

const body = [
  "## Bottom line\r\n<b>x</b>\r\n\r\nCoverage = 4*2 + 5*3",
  "- **Leverage** rose\r\n  - *Liquidity* fell\r\n3. Read `footnote`",
  "\r\n| Metric | Q3 |\r\n|:--|--:|\r\nNet \\| leverage | 4.2x\r\nCash |\r\n",
  "> Figures as reported\r\n---\r\n```text\r\ncash = 42\r\n```",
].join("\r\n");

it("renders structured answers and displays literal HTML as exact text", () => {
  const { container } = render(<StructuredBody body={body} />);
  expect(screen.getByRole("heading", { level: 2, name: "Bottom line" })).toBeVisible();
  expect(screen.getByText("<b>x</b>").textContent).toBe("<b>x</b>");
  expect(screen.getByText("Coverage = 4*2 + 5*3").textContent).toBe("Coverage = 4*2 + 5*3");
  expect(container.querySelector("b")).toBeNull();
  expect(screen.getByText("Leverage", { selector: "ul strong" })).toBeVisible();
  expect(screen.getByText("Liquidity", { selector: "ul em" })).toBeVisible();
  expect(screen.getByText("fell")).toHaveStyle({ marginInlineStart: "1rem" });
  expect(container.querySelector("ol")).toHaveAttribute("start", "3");
  expect(screen.getByText("footnote", { selector: "ol code" })).toBeVisible();
  expect(screen.getByRole("region", { name: "Answer table" })).toHaveClass("overflow-x-auto");
  expect(screen.getByRole("table")).toHaveClass("tabular-nums");
  expect(screen.getByRole("cell", { name: "Net | leverage" })).toBeVisible();
  expect(screen.getByRole("cell", { name: "4.2x" })).toHaveStyle({ textAlign: "right" });
  expect(screen.getByRole("cell", { name: "" })).toBeEmptyDOMElement();
  expect(screen.getByText("Figures as reported", { selector: "blockquote" })).toBeVisible();
  expect(screen.getByRole("separator")).toBeVisible();
  expect(screen.getByText("cash = 42", { selector: "pre code" })).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});

it("defaults to audit and gates copy, citations, retries and forks on the owner view", async () => {
  const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { clipboard: { writeText }, userAgent: navigator.userAgent });
  const answer = makeMessage({
    body,
    state: "interrupted",
    pins: [{ key: "id:topic", run: "prior", digest: "digest", label: "public" }],
    skillIds: ["frame-question"],
    skillTopicId: "id:topic",
    cites: [{ source: "Indenture", run: "Run 1", asOf: null, fileId: null }],
  });
  const question = makeMessage({ id: 1, role: "analyst", body: "Check leverage" });
  const props = {
    capabilities: { fork: true, memory: false, queue: false },
    branchEventIdsByMessageId: new Map([[answer.id, "event-ref"]]),
    onFork: vi.fn(),
    onRetry: vi.fn(),
    onNavigate: vi.fn(),
  };
  const { rerender } = render(<MessageList messages={[question, answer]} {...props} />);
  expect(screen.getByText("Indenture").tagName).toBe("SPAN");
  expect(screen.queryByRole("link")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
  expect(writeText).not.toHaveBeenCalled();

  rerender(<MessageList messages={[question, answer]} {...props} viewMode="owner" />);
  const source = screen.getByRole("link", { name: "Indenture" });
  expect(source).toHaveAttribute("href", "/report/Run%201");
  const position = screen.getByText("cash = 42").compareDocumentPosition(source);
  expect(position & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  fireEvent.click(source);
  expect(props.onNavigate).toHaveBeenCalledWith("/report/Run%201");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(props.onRetry).toHaveBeenCalledWith("Check leverage", {
    topicIds: ["id:topic"],
    skillIds: ["frame-question"],
    skillTopicId: "id:topic",
  });
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect(props.onFork).toHaveBeenCalledWith({ kind: "edit", sourceMessageId: 1 });
  fireEvent.click(screen.getByRole("button", { name: "Branch" }));
  expect(props.onFork).toHaveBeenCalledWith({ kind: "branch", afterEventId: "event-ref" });
  const copies = screen.getAllByRole("button", { name: "Copy" });
  for (const copy of copies) fireEvent.click(copy);
  expect(writeText.mock.calls).toEqual([["cash = 42"], [body]]);
  expect(await screen.findAllByRole("button", { name: "Copied" })).toHaveLength(2);

  const chain = { ...answer, isChainStep: true };
  rerender(<MessageList messages={[question, chain]} {...props} viewMode="owner" />);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
