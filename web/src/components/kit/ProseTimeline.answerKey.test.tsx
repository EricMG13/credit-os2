// S2 answer key T13: the prose timeline.
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ProseTimeline } from "./ProseTimeline";

afterEach(cleanup);

it("draws nothing for no items", () => {
  const { container } = render(<ProseTimeline label="Key findings, full text" items={[]} />);
  expect(container.firstChild).toBeNull();
});

it("draws an ordered timeline with a dot per item", () => {
  const { container } = render(
    <ProseTimeline
      label="Key findings, full text"
      items={[
        { key: "a", content: <p>First.</p> },
        { key: "b", content: <p>Second.</p> },
      ]}
    />,
  );
  const ol = container.querySelector("ol[data-timeline]");
  expect(ol).not.toBeNull();
  expect(ol?.getAttribute("aria-label")).toBe("Key findings, full text");
  const lis = ol?.querySelectorAll("li") ?? [];
  expect(lis).toHaveLength(2);
  for (const li of Array.from(lis))
    expect(li.querySelector("[data-timeline-dot]")?.getAttribute("aria-hidden")).toBe("true");
  const text = ol?.textContent ?? "";
  expect(text.indexOf("First.")).toBeLessThan(text.indexOf("Second."));
});
