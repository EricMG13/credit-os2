// S6-C1b key K-SM: `StaleMark`, the one stale mark of S4, S5 and S6. Written by hand from
// phase-c-plan.md section 3.8 rules 1-4 and section 6.1's row (rulings PC-Q5 and H4). The implementer
// does not edit, rename, skip or weaken it. The module does not exist yet: this key is red until C2s.
// Rule 5 (inline, no wrap, a figure and the mark stay one line in a 32 px row) is not asserted here:
// jsdom has no layout. It is proven in a browser in Part 2 (K1-6, K1-B item 2).
import { cleanup, render } from "@testing-library/react";
import { StaleMark } from "@/components/gap/StaleMark";

afterEach(cleanup);

// Rule 2 (3.8): exactly this title.
const TITLE = "Last good read of the RV book";
// Rule 3 (3.8): the hidden text that follows the word, and the full text it makes.
const HIDDEN = ", last good read of the RV book";
const FULL = "stale, last good read of the RV book";

function drawn() {
  const { container } = render(<StaleMark />);
  const root = container.firstElementChild;
  if (!(root instanceof HTMLElement) || container.children.length !== 1) {
    throw new Error("the mark is not one element");
  }
  return { container, root };
}

describe("K-SM: StaleMark (phase-c-plan.md 3.8 rules 1-4)", () => {
  it("rule 1: renders with no props and draws the one visible word `stale`", () => {
    const { root } = drawn();
    const visible = root.cloneNode(true) as HTMLElement;
    visible.querySelectorAll(".sr-only").forEach((node) => {
      node.remove();
    });
    expect(visible.textContent).toBe("stale");
  });

  it("rule 2: its title is exactly `Last good read of the RV book`", () => {
    const { container, root } = drawn();
    expect(root.getAttribute("title")).toBe(TITLE);
    // No other element carries a different title.
    const titled = [...container.querySelectorAll("[title]")];
    expect(titled.map((node) => node.getAttribute("title"))).toEqual([TITLE]);
  });

  it("rule 2: nothing in its markup says why: no `failed`, `error` or `latest read`", () => {
    const { container } = drawn();
    const markup = container.innerHTML.toLowerCase();
    for (const word of ["failed", "error", "latest read"]) {
      expect(markup).not.toContain(word);
    }
  });

  it("rule 3: a visually hidden text follows the word, so its full text is `stale, last good read of the RV book`", () => {
    const { container, root } = drawn();
    expect(container.textContent).toBe(FULL);
    const hidden = [...root.querySelectorAll(".sr-only")];
    expect(hidden).toHaveLength(1);
    expect(hidden[0]?.textContent).toBe(HIDDEN);
    // It follows the word: the last thing in the mark.
    expect(root.lastElementChild).toBe(hidden[0]);
  });

  it("rule 4: it is not a control: no button, link or focusable element inside or as the mark", () => {
    const { container, root } = drawn();
    expect(container.querySelector("button, a, input, select, textarea, [tabindex]")).toBeNull();
    expect(container.querySelector("[role='button'], [role='link']")).toBeNull();
    expect(root.matches("button, a, [tabindex], [role='button'], [role='link']")).toBe(false);
  });
});
