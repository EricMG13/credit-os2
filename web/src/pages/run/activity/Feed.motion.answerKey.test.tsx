import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ActivityLine } from "../slice-activity";
import { Feed } from "./Feed";

afterEach(cleanup);

const line = (n: string): ActivityLine => ({
  who: `Module ${n}`,
  time: `10:0${n} UTC`,
  text: `Event ${n} happened`,
  state: "Running",
});
const [A, B, C, D] = [line("1"), line("2"), line("3"), line("4")] as [
  ActivityLine,
  ActivityLine,
  ActivityLine,
  ActivityLine,
];
const rowOf = (container: HTMLElement, text: string) =>
  [...container.querySelectorAll("li")].find((li) => li.textContent.includes(text));
const fresh = (container: HTMLElement) => [...container.querySelectorAll("li.feed-entry-new")];

describe.each([false, true])("feed entry motion (compact=%s)", (compact) => {
  it("marks only rows that arrive after the first render", () => {
    const { container, rerender } = render(<Feed lines={[A, B]} compact={compact} />);
    expect(fresh(container)).toHaveLength(0);

    rerender(<Feed lines={[C, A, B]} compact={compact} />);
    expect(fresh(container)).toHaveLength(1);
    expect(fresh(container)[0]?.textContent).toContain("Event 3");
    expect(rowOf(container, "Event 1")).not.toHaveClass("feed-entry-new");
    expect(rowOf(container, "Event 2")).not.toHaveClass("feed-entry-new");

    rerender(<Feed lines={[D, C, A, B]} compact={compact} />);
    expect(rowOf(container, "Event 3")).toHaveClass("feed-entry-new");
    expect(rowOf(container, "Event 4")).toHaveClass("feed-entry-new");
    expect(rowOf(container, "Event 1")).not.toHaveClass("feed-entry-new");
    expect(rowOf(container, "Event 2")).not.toHaveClass("feed-entry-new");
  });
});

it("never marks rows inside the compact feed's earlier-events disclosure", () => {
  const many = Array.from({ length: 8 }, (_, i) => line(String(i + 10)));
  const { container, rerender } = render(<Feed lines={many} compact />);
  rerender(<Feed lines={[D, C, ...many]} compact />);
  expect(fresh(container)).toHaveLength(2);
  const first = container.querySelector("ul");
  for (const li of fresh(container)) expect(first?.contains(li)).toBe(true);
  expect(container.querySelector("details li.feed-entry-new")).toBeNull();
  expect(container.querySelector("details")).not.toBeNull();
});

it("does not mark rows pushed into the disclosure by later arrivals", () => {
  const at = (n: number) => ({
    ...line("1"),
    who: `Module ${String(n)}`,
    text: `Event ${String(n)} happened`,
  });
  const first = Array.from({ length: 8 }, (_, i) => at(100 + i));
  const { container, rerender } = render(<Feed lines={first} compact />);
  const two = [at(1), at(2)];
  rerender(<Feed lines={[...two, ...first]} compact />);
  const eight = Array.from({ length: 8 }, (_, i) => at(200 + i));
  rerender(<Feed lines={[...eight, ...two, ...first]} compact />);
  expect(container.querySelector("details")).not.toBeNull();
  expect(container.querySelector("details li.feed-entry-new")).toBeNull();
  expect(container.querySelector("ul")?.querySelectorAll("li.feed-entry-new")).toHaveLength(8);
});
