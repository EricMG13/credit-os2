import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { installIqTestCleanup, makeMessage } from "./iqTestHelpers";
import { MessageList } from "./MessageList";
import { StructuredBody } from "./StructuredBody";

installIqTestCleanup();

const formulas =
  "Coverage = 4*2 + 5*3\n4 *2 + 5* 3\n2**3 + 4**5\n" +
  "(a+b)*(c+d) + (e+f)*(g+h)\n5%*(1+g) + 3%*(1+h)";
const body = [
  `## Bottom line\r\n<b>x</b>\r\n\r\n${formulas}`,
  "- **Leverage** rose\r\n  - *Liquidity* fell\r\n3. Read `footnote`\r\n  1. Child\r\n4. Next",
  "\r\n| Metric | Q3 |\r\n|:--|--:|\r\nNet \\| leverage | 4.2x\r\nCash |\r\n- Debt | 8",
  "\r\nFY 2025 **2x leverage**\r\n**FY2024** 4.2x\r\nQ4 *2x leverage*\r\n*FY2024* 4.2x",
  "> Figures as reported\r\n---\r\n```text\r\ncash = 42\r\n```",
].join("\r\n");

it("renders structured answers and displays literal HTML as exact text", () => {
  const { container } = render(<StructuredBody body={body} />);
  expect(screen.getByRole("heading", { level: 2, name: "Bottom line" })).toBeVisible();
  expect(screen.getByText("<b>x</b>").textContent).toBe("<b>x</b>");
  expect(screen.getByText(formulas, { normalizer: (text) => text }).textContent).toBe(formulas);
  const tags = (q: string) => [...container.querySelectorAll(q)].map((el) => el.textContent);
  expect(tags("ul strong, p strong")).toEqual(["Leverage", "2x leverage", "FY2024"]);
  expect(tags("b, ul em, p em")).toEqual(["Liquidity", "2x leverage", "FY2024"]);
  expect(screen.getByText("fell")).toHaveStyle({ marginInlineStart: "1rem" });
  expect(container.querySelector("ol")).toHaveAttribute("start", "3");
  const numbers = Array.from(container.querySelectorAll("ol li"), (li) => li.getAttribute("value"));
  expect(numbers).toEqual(["3", "1", "4"]);
  expect(screen.getByText("footnote", { selector: "ol code" })).toBeVisible();
  expect(screen.getByRole("region", { name: "Answer table" })).toHaveClass("overflow-x-auto");
  expect(screen.getByRole("table")).toHaveClass("tabular-nums");
  expect(screen.getByRole("cell", { name: "Net | leverage" })).toBeVisible();
  expect(screen.getByRole("cell", { name: "4.2x" })).toHaveStyle({ textAlign: "right" });
  expect(screen.getByRole("cell", { name: "" })).toBeEmptyDOMElement();
  expect(screen.getByText("Debt | 8", { selector: "li" })).toBeVisible();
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
  for (const copy of screen.getAllByRole("button", { name: "Copy" })) fireEvent.click(copy);
  expect(writeText.mock.calls).toEqual([["cash = 42"], [body]]);
  expect(await screen.findAllByRole("button", { name: "Copied" })).toHaveLength(2);

  const chain = { ...answer, isChainStep: true };
  rerender(<MessageList messages={[question, chain]} {...props} viewMode="owner" />);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
