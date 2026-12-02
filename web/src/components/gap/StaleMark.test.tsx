import { cleanup, render } from "@testing-library/react";
import { StaleMark } from "@/components/gap/StaleMark";

afterEach(cleanup);

function mark(): HTMLElement {
  const { container } = render(<StaleMark />);
  const root = container.firstElementChild;
  if (!(root instanceof HTMLElement)) {
    throw new Error("the mark is not an element");
  }
  return root;
}

describe("StaleMark", () => {
  it("rule 1: outlined by a border, no fill, caption-size text", () => {
    const root = mark();
    expect(root).toHaveClass("border", "border-border-control", "text-caption");
    expect([...root.classList].some((name) => name.startsWith("bg-"))).toBe(false);
  });

  it("rule 4: nothing in it is a control", () => {
    const root = mark();
    expect(root.tagName).toBe("SPAN");
    expect(root.querySelector("button, a, [tabindex], [role]")).toBeNull();
  });

  it("rule 5: inline and does not wrap", () => {
    const root = mark();
    expect(root).toHaveClass("inline-block", "whitespace-nowrap");
    expect(root.classList.contains("block")).toBe(false);
  });

  it("rule 6: takes no props, so two draws are the same markup", () => {
    const first = mark().outerHTML;
    cleanup();
    expect(mark().outerHTML).toBe(first);
  });
});
